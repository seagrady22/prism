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
    r"[A-Za-z_][A-Za-z0-9_]*"
    r"|\n[ \t]*"
    r"|\d+(?:\.\d+)?"
    r"|\\[A-Za-z]{2,}\*?"
    r"|==|!=|<=|>=|->|:=|\*\*|//"
    r"|[^\sA-Za-z0-9_]"
)
_SEMANTIC_TOK_RX = re.compile(r"^(?:\\[A-Za-z]{2,}\*?|[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?)$")
_PART_SPLIT_RX = re.compile(r"[_-]+")
_POLES_12: tuple[str, ...] = (
    "ENT", "SET", "BND", "GEN", "TRN", "END", "LNK", "SEP", "ORD", "MAG", "TRU", "ERR",
)
_FRONTEND_SUFFIXES: tuple[str, ...] = (".ts", ".tsx", ".js", ".jsx", ".css", ".html")

#: Pure LaTeX layout/formatting commands treated as structural carrier (not semantic payload).
_LATEX_LAYOUT_CMDS = frozenset({
    "\\begin", "\\end", "\\documentclass", "\\usepackage", "\\section", "\\section*",
    "\\subsection", "\\subsection*", "\\subsubsection", "\\subsubsection*", "\\part",
    "\\chapter", "\\title", "\\author", "\\date", "\\maketitle", "\\textbf", "\\textit",
    "\\texttt", "\\emph", "\\text", "\\mathrm", "\\mathbf", "\\mathit", "\\mathsf",
    "\\left", "\\right", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\quad", "\\qquad",
    "\\item", "\\label", "\\ref", "\\eqref", "\\cite", "\\newline", "\\hline",
    "\\centering", "\\caption", "\\noindent", "\\vspace", "\\hspace", "\\par",
})

#: Semantic LaTeX math, logic, set-theory & lambda-calculus commands mapped onto Prism's 12 poles.
_LATEX_POLE_MAP: dict[str, str] = {
    "\\forall": "BND", "\\exists": "BND", "\\in": "BND", "\\subseteq": "BND",
    "\\subset": "BND", "\\supseteq": "BND", "\\supset": "BND", "\\le": "BND",
    "\\leq": "BND", "\\ge": "BND", "\\geq": "BND", "\\max": "BND", "\\min": "BND",
    "\\sup": "BND", "\\inf": "BND", "\\lim": "BND", "\\domain": "BND", "\\quant": "BND",
    "\\spec": "BND", "\\bound": "BND", "\\type": "BND", "\\Pi": "BND", "\\Sigma": "BND",
    "\\emptyset": "SET", "\\varnothing": "SET", "\\cup": "SET", "\\cap": "SET",
    "\\bigcup": "SET", "\\bigcap": "SET", "\\times": "SET", "\\mathbb": "SET",
    "\\mathcal": "SET", "\\vec": "SET", "\\matrix": "SET", "\\pmatrix": "SET",
    "\\neg": "SEP", "\\lnot": "SEP", "\\neq": "SEP", "\\ne": "SEP", "\\notin": "SEP",
    "\\notsubseteq": "SEP", "\\setminus": "SEP", "\\lor": "SEP", "\\vee": "SEP",
    "\\oplus": "SEP", "\\mid": "SEP",
    "\\land": "LNK", "\\wedge": "LNK", "\\circ": "LNK", "\\cdot": "LNK",
    "\\otimes": "LNK", "\\iff": "LNK", "\\leftrightarrow": "LNK", "\\Leftrightarrow": "LNK",
    "\\sim": "LNK", "\\target": "LNK",
    "\\lambda": "TRN", "\\to": "TRN", "\\rightarrow": "TRN", "\\longrightarrow": "TRN",
    "\\mapsto": "TRN", "\\longmapsto": "TRN", "\\implies": "TRN", "\\Rightarrow": "TRN",
    "\\frac": "TRN", "\\partial": "TRN", "\\nabla": "TRN", "\\int": "TRN",
    "\\top": "TRU", "\\equiv": "TRU", "\\vdash": "TRU", "\\models": "TRU",
    "\\qed": "TRU", "\\therefore": "TRU", "\\because": "TRU", "\\cong": "TRU",
    "\\approx": "TRU", "\\propto": "TRU", "\\verdict": "TRU", "\\probe": "TRU",
    "\\bot": "ERR", "\\infty": "ERR", "\\nvdash": "ERR", "\\fault": "ERR",
    "\\contradiction": "ERR",
    "\\sum": "MAG", "\\prod": "MAG", "\\norm": "MAG", "\\abs": "MAG",
    "\\log": "MAG", "\\ln": "MAG", "\\exp": "MAG", "\\sqrt": "MAG",
    "\\pm": "MAG", "\\mp": "MAG",
    "\\round": "ORD", "\\seq": "ORD", "\\prec": "ORD", "\\succ": "ORD",
    "\\preceq": "ORD", "\\succeq": "ORD", "\\cdots": "ORD", "\\ldots": "ORD", "\\dots": "ORD",
    "\\halt": "END", "\\stop": "END", "\\cancel": "END", "\\zero": "END",
    "\\def": "GEN", "\\newcommand": "GEN", "\\DeclareMathOperator": "GEN",
}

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


_STDLIB_WORD_RANK_POLE: dict[str, tuple[int, str]] = {}
for _rank, (_pole, _vocab) in enumerate(_STDLIB_POLE_LEXICONS):
    for _w in _vocab:
        if _w not in _STDLIB_WORD_RANK_POLE:
            _STDLIB_WORD_RANK_POLE[_w] = (_rank, _pole)

_STDLIB_PUNCT_POLE: dict[str, str] = {
    "{": "SET", "}": "SET", "[": "SET", "]": "SET",
    "(": "BND", ")": "BND", ":": "BND", "'": "BND", '"': "BND", "`": "BND", "\\": "BND",
    ",": "SEP", ";": "SEP", "!=": "SEP", "<": "SEP", ">": "SEP", "<=": "SEP", ">=": "SEP",
    ".": "LNK", "==": "LNK", "@": "LNK",
    "+": "GEN", "+=": "GEN",
    "-": "END", "-=": "END",
    "=": "TRN", "->": "TRN", ":=": "TRN", "*": "TRN", "/": "TRN", "//": "TRN",
    "**": "TRN", "%": "TRN", "|": "TRN", "&": "TRN", "^": "TRN", "~": "TRN",
    "!": "ERR",
}


def _shannon_entropy(items: Sequence[str]) -> float:
    """Exact Shannon entropy in bits per symbol (0.0 for empty input)."""
    if not items:
        return 0.0
    return round(shannon_entropy_counts(Counter(items)), 3)


def _stdlib_classify_pole(tok: str) -> str:
    c0 = tok[0]
    if c0 == "\\":
        if len(tok) == 1:
            return "BND"
        mapped = _LATEX_POLE_MAP.get(tok) or _LATEX_POLE_MAP.get(tok.rstrip("*").lower())
        if mapped:
            return mapped
        if tok in _LATEX_LAYOUT_CMDS or tok.rstrip("*") in _LATEX_LAYOUT_CMDS:
            return "BND"
        stem = tok.lstrip("\\").rstrip("*").lower()
        if stem in _STDLIB_ANOMALY_WORDS:
            return "ERR"
        return "BND"
    if c0 == "\n":
        return "BND"
    if c0.isdigit():
        return "MAG"
    punct = _STDLIB_PUNCT_POLE.get(tok)
    if punct is not None:
        return punct

    low = tok.lower()
    hit = _STDLIB_WORD_RANK_POLE.get(low)
    if hit is not None:
        return hit[1]
    if "_" in low or "-" in low:
        best_rank = 99
        best_pole = ""
        for p in _PART_SPLIT_RX.split(low):
            if p:
                phit = _STDLIB_WORD_RANK_POLE.get(p)
                if phit is not None and phit[0] < best_rank:
                    best_rank, best_pole = phit
        if best_pole:
            return best_pole
    if len(tok) >= 2 and c0.isupper() and any(c.islower() for c in tok[1:]):
        return "BND"
    return "ENT"


def _stdlib_assess_spectrum(text: str, path: str) -> dict[str, Any]:
    """Pure-stdlib 12-pole spectroscopy with exact parity to ``lab.spectrum.assess_rework_risk``."""
    toks = _TOK_RX.findall(text)
    tok_counts = Counter(toks)
    h_bits = round(shannon_entropy_counts(tok_counts), 3) if tok_counts else 0.0

    bc: dict[str, int] = {}
    n = 0
    sem_match = _SEMANTIC_TOK_RX.match
    layout_cmds = _LATEX_LAYOUT_CMDS
    classify = _stdlib_classify_pole
    for tok, cnt in tok_counts.items():
        if sem_match(tok):
            if tok[0] == "\\" and (tok in layout_cmds or tok.rstrip("*") in layout_cmds):
                continue
            n += cnt
            pole = classify(tok)
            bc[pole] = bc.get(pole, 0) + cnt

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
        "pressure_pct": round(round(pressure, 4) * 100.0, 1),
        "tru_mag_pct": round(mag_tru * 100.0, 1),
        "rework_risk_r": ratio,
        "risk_score": risk_score,
        "risk_tier": risk_tier,
        "est_rework_prob": est_prob,
        "recommended_preset": preset,
        "pole_shares": shares,
    }


def _compute_text_spectrum(text: str, path: str) -> dict[str, Any]:
    """Run the canonical single-pass pure-stdlib 12-pole spectrum engine (exact parity with ``lab.spectrum``)."""
    return _stdlib_assess_spectrum(text, path)
