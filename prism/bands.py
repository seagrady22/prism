"""The twelve engineering bands and the per-band compressor the skeleton uses.

`prism.skeleton.infer_se_band` sorts each file into one band by its path. Each band then
gets its own token budget: tokens up to `threshold_tokens` pass untouched, the excess is
divided by `ratio`, and the band is capped at `ceiling_tokens`.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import importlib
import math
import re
from typing import Any, Mapping, Sequence

from prism._numeric import shannon_entropy_counts

__all__ = [
    "SE_MAJOR_MINOR_PAIRS",
    "SE_TWELVE_BINS",
    "SE_BIN_KEYS",
    "BandCompressorSpec",
    "MultibandResult",
    "DEFAULT_MULTIBAND_RACK",
    "multiband_compress_bands",
    "_POLES_12",
    "_shannon_entropy",
    "_stdlib_classify_pole",
    "_stdlib_assess_spectrum",
    "_compute_text_spectrum",
]


#: 6 Major (implementation) <-> 6 Minor (interface/boundary) chromatic SE bins.
SE_MAJOR_MINOR_PAIRS: tuple[tuple[str, str, str, str], ...] = (
    ("MODEL",       "Core Logic / Model",        "TYPES",       "Data Schema / Pure Types"),
    ("CONTROLLER",  "API / Controller",          "CONTRACT",    "Wire Contract / Routes"),
    ("VIEW",        "UI / View",                 "INTERACTION", "Design System / UI State"),
    ("INTEGRATION", "Integration & E2E Tests",   "UNIT",        "Unit Tests & Metests (seam interface)"),
    ("DOMAIN",      "Problem Domain",            "ARCH",        "Domain Architecture & Seams"),
    ("PROCESS",     "Team Process & Workflow",   "DEVOPS",      "DevOps, Hooks & Mechanical Walls"),
)

SE_TWELVE_BINS: dict[str, tuple[str, str]] = {}
for _maj, _maj_desc, _min, _min_desc in SE_MAJOR_MINOR_PAIRS:
    SE_TWELVE_BINS[_maj] = ("major", _maj_desc)
    SE_TWELVE_BINS[_min] = ("minor", _min_desc)

SE_BIN_KEYS: tuple[str, ...] = tuple(SE_TWELVE_BINS.keys())


# ------------------------------------------------ Multiband Compression


@dataclass(frozen=True)
class BandCompressorSpec:
    """Per-band threshold (tokens), compression ratio above threshold, and hard ceiling."""

    threshold_tokens: int
    ratio: float         # 1.0 = uncompressed, 4.0 = 4:1 bus compression, 10.0+ = hard limiter
    ceiling_tokens: int


@dataclass(frozen=True)
class MultibandResult:
    """Per-band compressed token allocations vs. raw input tokens."""

    raw_total: int
    compressed_total: int
    overall_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    per_band_gain: Mapping[str, float]


#: Default 12-band multiband compressor rack:
#: - High/Air (TYPES, CONTRACT, UNIT): light 1.15-1.5:1 compression — preserve exact seams & specs!
#: - Mid (MODEL, CONTROLLER, VIEW, DOMAIN, ARCH): moderate 3:1-4:1 compression — edit full, stub rest!
#: - Low/Sub (PROCESS, DEVOPS, INTEGRATION, INTERACTION): hard 8:1-12:1 limiter — stop doc monoliths!
DEFAULT_MULTIBAND_RACK: dict[str, BandCompressorSpec] = {
    "TYPES":       BandCompressorSpec(threshold_tokens=3_000, ratio=1.2,  ceiling_tokens=8_000),
    "CONTRACT":    BandCompressorSpec(threshold_tokens=3_000, ratio=1.15, ceiling_tokens=8_000),
    "UNIT":        BandCompressorSpec(threshold_tokens=4_000, ratio=1.5,  ceiling_tokens=10_000),
    "MODEL":       BandCompressorSpec(threshold_tokens=6_000, ratio=3.0,  ceiling_tokens=16_000),
    "CONTROLLER":  BandCompressorSpec(threshold_tokens=6_000, ratio=3.5,  ceiling_tokens=16_000),
    "VIEW":        BandCompressorSpec(threshold_tokens=5_000, ratio=3.5,  ceiling_tokens=14_000),
    "DOMAIN":      BandCompressorSpec(threshold_tokens=4_000, ratio=3.0,  ceiling_tokens=10_000),
    "ARCH":        BandCompressorSpec(threshold_tokens=3_000, ratio=4.0,  ceiling_tokens=8_000),
    "INTERACTION": BandCompressorSpec(threshold_tokens=2_500, ratio=8.0,  ceiling_tokens=6_000),
    "INTEGRATION": BandCompressorSpec(threshold_tokens=2_500, ratio=8.0,  ceiling_tokens=6_000),
    "PROCESS":     BandCompressorSpec(threshold_tokens=1_000, ratio=12.0, ceiling_tokens=2_500),
    "DEVOPS":      BandCompressorSpec(threshold_tokens=1_500, ratio=12.0, ceiling_tokens=3_500),
}


def multiband_compress_bands(
    raw_band_tokens: Mapping[str, int],
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
) -> MultibandResult:
    """Apply independent per-band threshold, ratio, and ceiling compression across bands.

    Unlike single-band truncation (which crushes high-value contracts equally with verbose docs),
    multiband compression hard-limits bloated low-end bands while keeping seam contracts crisp.
    """
    per_raw: dict[str, int] = {}
    per_comp: dict[str, int] = {}
    per_gain: dict[str, float] = {}

    for band, raw in raw_band_tokens.items():
        r = max(0, int(raw))
        per_raw[band] = r
        spec = rack.get(band, BandCompressorSpec(4_000, 3.0, 12_000))
        if r <= spec.threshold_tokens:
            comp = r
        else:
            excess = r - spec.threshold_tokens
            comp = round(spec.threshold_tokens + excess / max(1.0, spec.ratio))
        comp = min(comp, spec.ceiling_tokens)
        per_comp[band] = comp
        per_gain[band] = round(comp / r, 4) if r > 0 else 1.0

    raw_total = sum(per_raw.values())
    comp_total = sum(per_comp.values())
    return MultibandResult(
        raw_total=raw_total,
        compressed_total=comp_total,
        overall_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=per_raw,
        per_band_compressed=per_comp,
        per_band_gain=per_gain,
    )


# ---------------------------------------------------------------------------
# Pure-Stdlib 12-Pole Spectrum & Entropy Engine (parity with lab.spectrum)
# ---------------------------------------------------------------------------

_TOK_RX = re.compile(
    r"\n[ \t]*"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[A-Za-z_][A-Za-z0-9_]*"
    r"|\d+(?:\.\d+)?"
    r"|[^\sA-Za-z0-9_]"
)
_SEMANTIC_TOK_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$|^\d+(?:\.\d+)?$")
_POLES_12: tuple[str, ...] = (
    "ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
)
_FRONTEND_SUFFIXES: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".css", ".html")

_STDLIB_ANOMALY_WORDS = frozenset({
    "error", "err", "fatal", "panic", "fail", "failed", "failure", "oom",
    "deadlock", "corrupt", "corruption", "crash", "exception", "raise",
    "warn", "warning", "timeout", "expired", "retry", "drift", "noise",
    "bug", "defect", "invalid", "missing", "overflow", "blocked", "stuck",
})

_STDLIB_POLE_LEXICONS: tuple[tuple[str, frozenset[str]], ...] = (
    ("ERR", _STDLIB_ANOMALY_WORDS | frozenset({"false", "clutter", "mud", "loss", "gap", "mismatch"})),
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


def _shannon_entropy(items: Sequence[str]) -> float:
    """Exact Shannon entropy in bits per symbol (0.0 for empty input)."""
    if not items:
        return 0.0
    return round(shannon_entropy_counts(Counter(items)), 3)


def _stdlib_classify_pole(tok: str) -> str:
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
    for pole, vocab in _STDLIB_POLE_LEXICONS:
        if low in vocab:
            return pole
    for pole, vocab in _STDLIB_POLE_LEXICONS:
        if any(p in vocab for p in parts):
            return pole
    if len(tok) >= 2 and tok[0].isupper() and any(c.islower() for c in tok[1:]):
        return "BND"
    return "ENT"


def _stdlib_assess_spectrum(text: str, path: str) -> dict[str, Any]:
    """Pure-stdlib 12-pole spectroscopy with exact parity to ``lab.spectrum.assess_rework_risk``."""
    toks = _TOK_RX.findall(text)
    # Each word once, with how often it comes: most of them come up again and again.
    words = {t: times for t, times in Counter(toks).items() if _SEMANTIC_TOK_RX.match(t)}
    n = sum(words.values())
    h_bits = _shannon_entropy(toks)
    if n == 0:
        return {
            "engine": "prism.stdlib",
            "lex_tokens": len(toks),
            "semantic_tokens": 0,
            "shannon_entropy_h": h_bits,
            "bnd_pct": 0.0,
            "pressure_pct": 0.0,
            "tru_mag_pct": 0.0,
            "rework_risk_r": 0.0,
            "risk_score": 0.0,
            "risk_tier": "low",
            "est_rework_prob": 0.15,
            "recommended_preset": "lean_pocket",
            "pole_shares": {p: 0.0 for p in _POLES_12},
        }

    bc: Counter[str] = Counter()
    for word, times in words.items():
        bc[_stdlib_classify_pole(word)] += times
    shares = {p: round(bc.get(p, 0) / n, 4) for p in _POLES_12}
    bnd = shares["BND"]
    pressure = shares["SEP"] + shares["ORD"] + shares["END"]
    ratio = round(pressure / (bnd + 0.01), 3)
    mag_tru = round(shares["MAG"] + shares["TRU"], 4)
    mag_tru_deficit = n >= 40 and mag_tru < 0.055

    low_path = path.lower()
    elev_th, high_th = (0.30, 0.60) if any(low_path.endswith(ext) for ext in _FRONTEND_SUFFIXES) else (0.75, 1.35)
    raw_score = ratio / max(0.1, high_th * 1.35)
    if mag_tru_deficit:
        raw_score += 0.14
    risk_score = round(max(0.0, min(1.0, raw_score)), 3)

    if ratio >= high_th or risk_score >= 0.72:
        risk_tier = "high"
    elif ratio >= elev_th or mag_tru_deficit or risk_score >= 0.42:
        risk_tier = "elevated"
    else:
        risk_tier = "low"

    est_prob = round(min(0.75, max(0.14, 0.16 + 0.56 * risk_score)), 3)
    if risk_tier == "high":
        preset = "decompressed_focus" if n >= 600 else "seam_shield"
    elif risk_tier == "elevated":
        preset = "seam_shield"
    else:
        preset = "lean_pocket"

    return {
        "engine": "prism.stdlib",
        "lex_tokens": len(toks),
        "semantic_tokens": n,
        "shannon_entropy_h": h_bits,
        "bnd_pct": round(bnd * 100.0, 1),
        "pressure_pct": round(pressure * 100.0, 1),
        "tru_mag_pct": round(mag_tru * 100.0, 1),
        "rework_risk_r": ratio,
        "risk_score": risk_score,
        "risk_tier": risk_tier,
        "est_rework_prob": est_prob,
        "recommended_preset": preset,
        "pole_shares": shares,
    }


def _compute_text_spectrum(text: str, path: str) -> dict[str, Any]:
    """Delegate cleanly to ``lab.spectrum`` when importable; otherwise run the pure-stdlib engine."""
    try:
        lab_spec = importlib.import_module("lab.spectrum")
    except Exception:
        return _stdlib_assess_spectrum(text, path)

    toks = lab_spec.tokenize(text)
    rr = lab_spec.assess_rework_risk(text, path=path)
    return {
        "engine": "lab.spectrum",
        "lex_tokens": len(toks),
        "semantic_tokens": rr.semantic_tokens,
        "shannon_entropy_h": _shannon_entropy(toks),
        "bnd_pct": round(rr.bnd_share * 100.0, 1),
        "pressure_pct": round(rr.pressure_share * 100.0, 1),
        "tru_mag_pct": round(rr.mag_tru_share * 100.0, 1),
        "rework_risk_r": rr.rework_ratio,
        "risk_score": rr.risk_score,
        "risk_tier": rr.risk_tier,
        "est_rework_prob": rr.est_rework_prob,
        "recommended_preset": rr.recommended_preset,
        "pole_shares": dict(rr.pole_shares),
    }
