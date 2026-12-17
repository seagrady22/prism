"""Prism Statistical Thermodynamics & Information Theory Engine (Zero-Dependency Stdlib Core).

Unifies Statistical Mechanics (Physics), Chemical Thermodynamics (Chemistry),
Shannon Rate-Distortion / Mutual Information (Mathematics), and Perceptual
Wiener-Entropy Bit Allocation (Music/DSP) over source code and compression states:

  1. **Information & Perceptual Spectral Profile (`compute_information_profile`)**:
     Computes exact Shannon entropy ``H(X)`` (bits/token), normalized entropy
     ``H / log2(|V|)``, log-space Wiener spectral flatness (geometric / arithmetic
     mean of token frequency spectrum, immune to underflow), and zlib Kolmogorov proxy.
  2. **Bounded Jensen-Shannon Divergence (`compute_js_divergence`)**:
     Exact symmetric ``D_JS(P || Q)`` in ``[0, 1]`` bits and true metric distance
     ``sqrt(D_JS)``, plus top information-carrying delta tokens between two snapshots.
  3. **Cross-Language Mutual Information (`compute_cross_language_mi`)**:
     Discovers invisible implicit wire/FFI/protocol contracts across files (including
     pairs with ZERO static import edges, such as Python <-> Rust <-> C <-> TS) using
     exact corpus IDF-weighted shared information bits and Normalized Mutual Information.
  4. **Rate-Distortion Water-Filling & Gibbs Budget Optimizer (`optimize_rate_distortion_budget`)**:
     Convex-hull marginal-utility-per-token (``dI / dTokens``) water-filling over
     ``(elided | addr | stub | full)`` modes under a strict token budget, returning
     optimal mode assignments, inverse temperature ``beta``, temperature ``T``, Shannon
     entropy ``S``, distortion energy ``U``, Helmholtz free energy ``F = U - T*S``, and
     rate-distortion efficiency ``eta_RD``.
  5. **Gibbs Free Energy for Refactoring & Sharding (`evaluate_gibbs_refactor`)**:
     Evaluates ``Delta_G = Delta_H - T * Delta_S`` using Shi-Malik normalized-cut
     boundary enthalpy ``Delta_H`` against Shannon shard-entropy relief ``Delta_S``,
     classifying candidate splits as ``EXERGONIC`` (spontaneous), ``EQUILIBRIUM``, or
     ``ENDERGONIC`` (uphill / breaks cohesion) with activation barrier ``E_a``.
  6. **Landauer Information-Erasure Audit (`measure_landauer_erasure`)**:
     Measures structural information bits retained vs. erased across compressed packet
     events, flagging high-surprise erased symbols where on-demand hydration matters most.

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence
import zlib

__all__ = [
    "InformationProfile",
    "DivergenceReport",
    "CrossLanguageCoupling",
    "RateDistortionItem",
    "RateDistortionPlan",
    "GibbsRefactorReport",
    "LandauerErasureReport",
    "compute_information_profile",
    "compute_js_divergence",
    "compute_cross_language_mi",
    "optimize_rate_distortion_budget",
    "evaluate_gibbs_refactor",
    "measure_landauer_erasure",
    "analyze_paths_thermo",
    "format_thermo_report",
]

_TOKEN_RX = re.compile(r"[^\W\d_]\w*|0[xX][0-9a-fA-F]+|\d+", re.UNICODE)
_COMMA_NUM_RX = re.compile(r"\b\d{1,3}(?:,\d{3})+\b")

_EXT_FAMILY: dict[str, str] = {
    ".py": "python", ".pyi": "python", ".pyw": "python",
    ".c": "c_cpp", ".h": "c_cpp", ".cc": "c_cpp", ".cpp": "c_cpp", ".cxx": "c_cpp", ".hh": "c_cpp", ".hpp": "c_cpp", ".hxx": "c_cpp",
    ".js": "js_ts", ".jsx": "js_ts", ".mjs": "js_ts", ".cjs": "js_ts", ".ts": "js_ts", ".tsx": "js_ts", ".mts": "js_ts", ".cts": "js_ts",
    ".rs": "rust", ".go": "go", ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift",
    ".rb": "ruby", ".php": "php", ".cs": "csharp", ".sh": "shell", ".bash": "shell", ".zsh": "shell",
    ".sql": "sql", ".s": "asm", ".asm": "asm", ".ld": "linker", ".lds": "linker",
    ".toml": "config", ".json": "config", ".yaml": "config", ".yml": "config", ".ini": "config", ".cfg": "config", ".lock": "config",
    ".md": "doc", ".rst": "doc", ".txt": "doc",
}
_DOC_OR_CONFIG_NAMES: frozenset[str] = frozenset(
    {"readme", "license", "copying", "changelog", "notice", "authors"}
)

# Universal multi-language syntax noise excluded from cross-language contract MI
_UNIVERSAL_STOP: frozenset[str] = frozenset(
    {
        "and", "any", "args", "as", "async", "auto", "await", "bool", "break",
        "byte", "bytes", "case", "catch", "char", "class", "const", "continue",
        "crate", "data", "def", "default", "dict", "do", "double", "elif", "else",
        "end", "enum", "err", "error", "except", "export", "extern", "false",
        "file", "finally", "float", "fn", "for", "from", "func", "function",
        "get", "global", "i16", "i32", "i64", "i8", "if", "impl", "import", "in",
        "index", "info", "init", "inline", "int", "is", "item", "key", "kwargs",
        "len", "let", "line", "list", "local", "long", "main", "map", "match",
        "mod", "module", "mut", "name", "new", "nil", "none", "not", "null",
        "ok", "open", "or", "out", "pass", "path", "print", "private", "pub",
        "public", "raise", "range", "read", "ref", "res", "result", "return",
        "self", "set", "short", "size", "static", "std", "str", "string", "struct",
        "super", "switch", "test", "text", "the", "this", "throw", "tmp", "todo",
        "true", "try", "tuple", "type", "u16", "u32", "u64", "u8", "uint",
        "unsigned", "use", "usize", "val", "value", "var", "vec", "void", "while",
        "with", "write", "yield",
    }
)

_THERMO_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)


def _finite_nonneg(x: Any) -> bool:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    try:
        v = float(x)
    except OverflowError:
        return False
    return math.isfinite(v) and v >= 0.0


def _finite_pos(x: Any) -> bool:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    try:
        v = float(x)
    except OverflowError:
        return False
    return math.isfinite(v) and v > 0.0


def _lang_family(path_str: str) -> str:
    p = Path(path_str)
    ext = p.suffix.lower()
    if ext:
        return _EXT_FAMILY.get(ext, ext)
    name_low = p.name.lower()
    if name_low in _DOC_OR_CONFIG_NAMES:
        return "doc"
    return name_low


def _tokenize(text: str) -> list[str]:
    if not isinstance(text, str):
        raise ValueError(f"text must be str, got {type(text).__name__}")
    return _TOKEN_RX.findall(text)


def _is_contract_identifier(tok: str) -> bool:
    """True for domain/wire-shaped identifiers (snake_case, UPPER_CONST, camelCase, or >=6 chars)."""
    if "_" in tok:
        return len(tok) >= 4
    if any(ch.isupper() for ch in tok[1:]) or (tok.isupper() and len(tok) >= 3):
        return True
    return len(tok) >= 6


def _contract_tokens(text: str) -> Counter[str]:
    """Extract informative domain/protocol tokens (contract-shaped identifiers & protocol literals)."""
    # Strip comma-grouped prose numerals (e.g. "5,900") so "900" never masquerades as a protocol constant
    cleaned = _COMMA_NUM_RX.sub(" ", text)
    counts: Counter[str] = Counter()
    for tok in _TOKEN_RX.findall(cleaned):
        low = tok.lower()
        if low in _UNIVERSAL_STOP:
            continue
        if tok[0].isdigit():
            if tok.startswith(("0x", "0X")):
                if len(tok) >= 4:
                    counts[low] += 1
            else:
                try:
                    n_val = int(tok)
                except ValueError:
                    continue
                if n_val >= 64:
                    counts[tok] += 1
        elif _is_contract_identifier(tok):
            counts[tok] += 1
    return counts


def _normalize_edges(edges: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for src, dsts in edges.items():
        if not isinstance(src, str):
            raise ValueError(f"edge key must be str, got {type(src).__name__}")
        if dsts is None:
            out[src] = ()
            continue
        if isinstance(dsts, (str, bytes, bytearray)):
            raise ValueError(f"neighbors for {src!r} must be an iterable of str, not {type(dsts).__name__}")
        mat: list[str] = []
        for d in dsts:
            if not isinstance(d, str):
                raise ValueError(f"neighbor of {src!r} must be str, got {type(d).__name__}")
            mat.append(d)
        out[src] = tuple(mat)
    return out


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InformationProfile:
    token_count: int
    vocab_size: int
    shannon_entropy_bits: float
    normalized_entropy: float
    wiener_spectral_flatness: float
    kolmogorov_ratio: float
    total_information_bits: float
    surprise_density: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_count": self.token_count,
            "vocab_size": self.vocab_size,
            "shannon_entropy_bits": self.shannon_entropy_bits,
            "normalized_entropy": self.normalized_entropy,
            "wiener_spectral_flatness": self.wiener_spectral_flatness,
            "kolmogorov_ratio": self.kolmogorov_ratio,
            "total_information_bits": self.total_information_bits,
            "surprise_density": self.surprise_density,
        }


@dataclass(frozen=True)
class DivergenceReport:
    js_divergence_bits: float
    js_distance: float
    entropy_a_bits: float
    entropy_b_bits: float
    shared_vocab: int
    union_vocab: int
    top_delta_tokens: tuple[tuple[str, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "js_divergence_bits": self.js_divergence_bits,
            "js_distance": self.js_distance,
            "entropy_a_bits": self.entropy_a_bits,
            "entropy_b_bits": self.entropy_b_bits,
            "shared_vocab": self.shared_vocab,
            "union_vocab": self.union_vocab,
            "top_delta_tokens": [[t, d] for t, d in self.top_delta_tokens],
        }


@dataclass(frozen=True)
class CrossLanguageCoupling:
    file_a: str
    file_b: str
    ext_a: str
    ext_b: str
    cross_language: bool
    nmi: float
    shared_info_bits: float
    shared_tokens: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_a": self.file_a,
            "file_b": self.file_b,
            "ext_a": self.ext_a,
            "ext_b": self.ext_b,
            "cross_language": self.cross_language,
            "nmi": self.nmi,
            "shared_info_bits": self.shared_info_bits,
            "shared_tokens": list(self.shared_tokens),
        }


@dataclass(frozen=True)
class RateDistortionItem:
    item_id: str
    addr_tokens: int
    stub_tokens: int
    full_tokens: int
    info_bits: float
    addr_fraction: float = 0.15
    stub_fraction: float = 0.55


@dataclass(frozen=True)
class RateDistortionPlan:
    budget_tokens: int
    used_tokens: int
    retained_bits: float
    total_bits: float
    efficiency_rd: float
    inverse_temperature_beta: float
    temperature: float
    allocation_entropy_bits: float
    distortion_energy_u: float
    helmholtz_free_energy_f: float
    modes: tuple[tuple[str, str], ...]

    def mode_map(self) -> dict[str, str]:
        return dict(self.modes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget_tokens": self.budget_tokens,
            "used_tokens": self.used_tokens,
            "retained_bits": self.retained_bits,
            "total_bits": self.total_bits,
            "efficiency_rd": self.efficiency_rd,
            "inverse_temperature_beta": self.inverse_temperature_beta,
            "temperature": self.temperature,
            "allocation_entropy_bits": self.allocation_entropy_bits,
            "distortion_energy_u": self.distortion_energy_u,
            "helmholtz_free_energy_f": self.helmholtz_free_energy_f,
            "modes": dict(self.modes),
        }


@dataclass(frozen=True)
class GibbsRefactorReport:
    group_count: int
    vertex_count: int
    edge_count: int
    cut_edges: int
    normalized_cut: float
    delta_h_enthalpy: float
    delta_s_entropy: float
    temperature: float
    delta_g_free_energy: float
    activation_barrier_ea: float
    spontaneous: bool
    regime: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_count": self.group_count,
            "vertex_count": self.vertex_count,
            "edge_count": self.edge_count,
            "cut_edges": self.cut_edges,
            "normalized_cut": self.normalized_cut,
            "delta_h_enthalpy": self.delta_h_enthalpy,
            "delta_s_entropy": self.delta_s_entropy,
            "temperature": self.temperature,
            "delta_g_free_energy": self.delta_g_free_energy,
            "activation_barrier_ea": self.activation_barrier_ea,
            "spontaneous": self.spontaneous,
            "regime": self.regime,
        }


@dataclass(frozen=True)
class LandauerErasureReport:
    total_events: int
    retained_bits: float
    erased_bits: float
    total_bits: float
    retained_bits_pct: float
    erasure_ratio: float
    mean_entropy_bits: float
    reversible_with_hydration: bool
    high_surprise_erased: tuple[tuple[str, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_events": self.total_events,
            "retained_bits": self.retained_bits,
            "erased_bits": self.erased_bits,
            "total_bits": self.total_bits,
            "retained_bits_pct": self.retained_bits_pct,
            "erasure_ratio": self.erasure_ratio,
            "mean_entropy_bits": self.mean_entropy_bits,
            "reversible_with_hydration": self.reversible_with_hydration,
            "high_surprise_erased": [[eid, bits] for eid, bits in self.high_surprise_erased],
        }


# ---------------------------------------------------------------------------
# 1. Shannon Entropy, Perceptual Wiener Flatness & Kolmogorov Proxy
# ---------------------------------------------------------------------------


def _entropy_only(text: str) -> tuple[int, float, float]:
    """Fast O(N) Shannon entropy helper without zlib compression (for hot Landauer packet path)."""
    toks = _tokenize(text)
    n = len(toks)
    if n == 0:
        return 0, 0.0, 0.0
    counts = Counter(toks)
    inv_n = 1.0 / n
    h_bits = max(0.0, -math.fsum((c * inv_n) * math.log2(c * inv_n) for c in counts.values() if c > 0))
    return n, h_bits, h_bits * n


def compute_information_profile(text: str) -> InformationProfile:
    """Compute exact Shannon entropy, log-space Wiener spectral flatness, and raw-deflate Kolmogorov proxy."""
    toks = _tokenize(text)
    n = len(toks)
    if n == 0:
        return InformationProfile(0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    counts = Counter(toks)
    v = len(counts)
    inv_n = 1.0 / n
    probs = [c * inv_n for c in counts.values()]

    # Exact Shannon entropy in bits via math.fsum
    h_bits = -math.fsum(p * math.log2(p) for p in probs if p > 0.0)
    h_bits = max(0.0, h_bits)
    norm_h = (h_bits / math.log2(v)) if v > 1 else 0.0
    norm_h = max(0.0, min(1.0, norm_h))

    # Log-space Wiener spectral flatness = geometric_mean(p) / arithmetic_mean(p)
    # Since mean(p) = 1/v, flatness = v * exp(mean(log(p))) in (0, 1]; ZERO underflow!
    mean_log_p = math.fsum(math.log(p) for p in probs if p > 0.0) / v
    flatness = min(1.0, max(0.0, v * math.exp(mean_log_p)))

    raw_bytes = text.encode("utf-8", errors="replace")
    if raw_bytes:
        # Raw DEFLATE (wbits=-15) avoids the 6-byte zlib header+adler32 penalty on short inputs
        comp = zlib.compressobj(6, zlib.DEFLATED, -15)
        comp_len = len(comp.compress(raw_bytes) + comp.flush())
        raw_ratio = min(1.0, comp_len / len(raw_bytes))
        # Dampen tiny-snippet framing inflation (< 48 bytes) smoothly via length ramp
        length_weight = min(1.0, len(raw_bytes) / 48.0)
        kolm_ratio = raw_ratio * length_weight
    else:
        kolm_ratio = 0.0

    total_bits = h_bits * n
    # Surprise density blends Kolmogorov incompressibility with normalized Shannon entropy
    surprise_density = min(1.0, max(0.0, 0.5 * norm_h + 0.5 * kolm_ratio))
    return InformationProfile(
        token_count=n,
        vocab_size=v,
        shannon_entropy_bits=round(h_bits, 4),
        normalized_entropy=round(norm_h, 4),
        wiener_spectral_flatness=round(flatness, 4),
        kolmogorov_ratio=round(kolm_ratio, 4),
        total_information_bits=round(total_bits, 2),
        surprise_density=round(surprise_density, 4),
    )


# ---------------------------------------------------------------------------
# 2. Symmetric Bounded Jensen-Shannon Divergence
# ---------------------------------------------------------------------------


def compute_js_divergence(
    text_a: str,
    text_b: str,
    *,
    top_k: int = 8,
) -> DivergenceReport:
    """Compute exact symmetric Jensen-Shannon divergence ``D_JS(P || Q)`` in ``[0, 1]`` bits
    and metric distance ``sqrt(D_JS)`` between two texts/snapshots."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    toks_a = _tokenize(text_a)
    toks_b = _tokenize(text_b)
    ca = Counter(toks_a)
    cb = Counter(toks_b)
    na = len(toks_a)
    nb = len(toks_b)

    if na == 0 and nb == 0:
        return DivergenceReport(0.0, 0.0, 0.0, 0.0, 0, 0, ())
    if na == 0 or nb == 0:
        # Completely disjoint support vs empty stream
        ha = -math.fsum((c / na) * math.log2(c / na) for c in ca.values()) if na else 0.0
        hb = -math.fsum((c / nb) * math.log2(c / nb) for c in cb.values()) if nb else 0.0
        non_empty = ca if na else cb
        tot_ne = na if na else nb
        top_d = sorted(
            ((tok, round(0.5 * (cnt / tot_ne), 6)) for tok, cnt in non_empty.items()),
            key=lambda kv: (-kv[1], kv[0]),
        )[:top_k]
        return DivergenceReport(
            js_divergence_bits=1.0,
            js_distance=1.0,
            entropy_a_bits=round(max(0.0, ha), 4),
            entropy_b_bits=round(max(0.0, hb), 4),
            shared_vocab=0,
            union_vocab=len(non_empty),
            top_delta_tokens=tuple(top_d),
        )

    vocab = set(ca.keys()) | set(cb.keys())
    shared = len(set(ca.keys()) & set(cb.keys()))
    ha = -math.fsum((c / na) * math.log2(c / na) for c in ca.values())
    hb = -math.fsum((c / nb) * math.log2(c / nb) for c in cb.values())

    contribs: list[tuple[str, float]] = []
    js_terms: list[float] = []
    for tok in vocab:
        p = ca.get(tok, 0) / na
        q = cb.get(tok, 0) / nb
        m = 0.5 * (p + q)
        term = 0.0
        if p > 0.0:
            term += 0.5 * p * math.log2(p / m)
        if q > 0.0:
            term += 0.5 * q * math.log2(q / m)
        js_terms.append(term)
        if term > 0.0:
            contribs.append((tok, term))

    js_div = max(0.0, min(1.0, math.fsum(js_terms)))
    js_dist = math.sqrt(js_div)
    contribs.sort(key=lambda kv: (-kv[1], kv[0]))
    top_deltas = tuple((t, round(v, 6)) for t, v in contribs[:top_k])
    return DivergenceReport(
        js_divergence_bits=js_div,
        js_distance=js_dist,
        entropy_a_bits=round(max(0.0, ha), 4),
        entropy_b_bits=round(max(0.0, hb), 4),
        shared_vocab=shared,
        union_vocab=len(vocab),
        top_delta_tokens=top_deltas,
    )


# ---------------------------------------------------------------------------
# 3. Cross-Language Mutual Information (Invisible Wire/FFI Contracts)
# ---------------------------------------------------------------------------


def compute_cross_language_mi(
    sources_by_path: Mapping[str, str],
    *,
    cross_language_only: bool = False,
    min_shared_tokens: int = 2,
    top_k: int = 10,
) -> tuple[CrossLanguageCoupling, ...]:
    """Discover implicit shared-contract coupling across files via exact Jensen-Shannon
    information overlap ``1 - D_JS(P_A || P_B)`` and Shannon self-information / IDF bits
    (detects Python<->Rust<->C wire protocols with zero static import edges, even on 2 files)."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    if isinstance(min_shared_tokens, bool) or not isinstance(min_shared_tokens, int) or min_shared_tokens < 1:
        raise ValueError("min_shared_tokens must be an integer >= 1")

    # Validate ALL keys and sources before any cardinality shortcut
    for k, src in sources_by_path.items():
        if not isinstance(k, str):
            raise ValueError(f"path key must be str, got {type(k).__name__}")
        if not isinstance(src, str):
            raise ValueError(f"source for {k!r} must be str, got {type(src).__name__}")

    paths = sorted(sources_by_path.keys())
    n_files = len(paths)
    if n_files < 2:
        return ()

    tok_counts: dict[str, Counter[str]] = {}
    tok_totals: dict[str, int] = {}
    df: Counter[str] = Counter()
    corpus_tf: Counter[str] = Counter()
    for p in paths:
        cnt = _contract_tokens(sources_by_path[p])
        tok_counts[p] = cnt
        tok_totals[p] = sum(cnt.values())
        for t, c in cnt.items():
            df[t] += 1
            corpus_tf[t] += c

    total_corpus_toks = sum(corpus_tf.values())
    if total_corpus_toks < 2 or len(df) < 1:
        return ()

    # Exact Shannon self-information weighted by normalized corpus IDF (immune to N=2 Berkson paradox)
    log2_np1 = math.log2(n_files + 1.0)
    tok_bits: dict[str, float] = {}
    for t, tf in corpus_tf.items():
        self_info = max(0.1, -math.log2(tf / total_corpus_toks))
        idf_norm = math.log2((n_files + 1.0) / df[t]) / log2_np1
        tok_bits[t] = self_info * idf_norm

    exts = {p: Path(p).suffix.lower() or Path(p).name.lower() for p in paths}
    fams = {p: _lang_family(p) for p in paths}

    # Build inverted index to avoid O(N^2 * V) scanning on large repos
    inv: dict[str, list[int]] = {}
    for idx, p in enumerate(paths):
        for t in tok_counts[p]:
            # Ignore ubiquitous boilerplate present in >80% of files when N >= 5
            if n_files >= 5 and df[t] > int(0.8 * n_files):
                continue
            inv.setdefault(t, []).append(idx)

    pair_shared: dict[tuple[int, int], list[str]] = {}
    for tok, idxs in inv.items():
        if len(idxs) < 2 or len(idxs) > 64:
            continue
        for i_pos in range(len(idxs)):
            i = idxs[i_pos]
            for j_pos in range(i_pos + 1, len(idxs)):
                j = idxs[j_pos]
                if cross_language_only and fams[paths[i]] == fams[paths[j]]:
                    continue
                pair_shared.setdefault((i, j), []).append(tok)

    couplings: list[CrossLanguageCoupling] = []
    for (i, j), shared_list in pair_shared.items():
        if len(shared_list) < min_shared_tokens:
            continue
        pa, pb = paths[i], paths[j]
        ca, cb = tok_counts[pa], tok_counts[pb]
        na, nb = tok_totals[pa], tok_totals[pb]
        if na <= 0 or nb <= 0:
            continue

        # Exact normalized shared information = 1 - D_JS(P_A || P_B) in [0, 1] in O(|shared|)
        overlap_terms: list[float] = []
        for t in ca.keys() & cb.keys():
            p = ca[t] / na
            q = cb[t] / nb
            pq = p + q
            overlap_terms.append(0.5 * (p * math.log2(pq / p) + q * math.log2(pq / q)))
        js_overlap = max(0.0, min(1.0, math.fsum(overlap_terms)))

        shared_list.sort(key=lambda t: (-tok_bits[t], t))
        shared_bits = math.fsum(tok_bits[t] for t in shared_list)
        couplings.append(
            CrossLanguageCoupling(
                file_a=pa,
                file_b=pb,
                ext_a=exts[pa],
                ext_b=exts[pb],
                cross_language=(fams[pa] != fams[pb]),
                nmi=round(js_overlap, 4),
                shared_info_bits=round(shared_bits, 2),
                shared_tokens=tuple(shared_list[:8]),
            )
        )

    couplings.sort(key=lambda c: (-c.shared_info_bits, -c.nmi, c.file_a, c.file_b))
    return tuple(couplings[:top_k])


# ---------------------------------------------------------------------------
# 4. Rate-Distortion Water-Filling & Gibbs-Boltzmann Budget Optimizer
# ---------------------------------------------------------------------------


def optimize_rate_distortion_budget(
    items: Sequence[RateDistortionItem],
    budget_tokens: int,
) -> RateDistortionPlan:
    """Pareto-pruned Multiple-Choice Knapsack optimizer across ``elided -> addr -> stub -> full``.

    Solves the exact discrete maximum-information allocation under ``budget_tokens`` (with
    deterministic greedy + single-best-fit fallback only if Pareto states exceed 4,096), then
    computes marginal inverse temperature ``beta``, temperature ``T = 1 / beta``, allocation
    Shannon entropy ``S``, distortion energy ``U``, and Helmholtz Free Energy ``F = U - T * S``.
    """
    if isinstance(budget_tokens, bool) or not isinstance(budget_tokens, int) or budget_tokens < 0:
        raise ValueError("budget_tokens must be an integer >= 0")
    if not items:
        return RateDistortionPlan(budget_tokens, 0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, ())

    # Validate items & preserve ALL strictly improving discrete modes per item
    seen_ids: set[str] = set()
    discrete_modes: list[list[tuple[str, int, float]]] = []
    item_ids: list[str] = []
    total_bits_list: list[float] = []

    for it in items:
        if not isinstance(it.item_id, str) or not it.item_id:
            raise ValueError("RateDistortionItem.item_id must be a non-empty str")
        if it.item_id in seen_ids:
            raise ValueError(f"duplicate item_id: {it.item_id!r}")
        seen_ids.add(it.item_id)
        for fld_name, fld_val in (
            ("addr_tokens", it.addr_tokens),
            ("stub_tokens", it.stub_tokens),
            ("full_tokens", it.full_tokens),
        ):
            if isinstance(fld_val, bool) or not isinstance(fld_val, int) or fld_val < 0:
                raise ValueError(f"{fld_name} for {it.item_id!r} must be an integer >= 0")
        if not _finite_nonneg(it.info_bits):
            raise ValueError(f"info_bits for {it.item_id!r} must be finite and >= 0")
        if not _finite_nonneg(it.addr_fraction) or float(it.addr_fraction) > 1.0:
            raise ValueError(f"addr_fraction for {it.item_id!r} must be in [0, 1]")
        if not _finite_nonneg(it.stub_fraction) or float(it.stub_fraction) > 1.0:
            raise ValueError(f"stub_fraction for {it.item_id!r} must be in [0, 1]")

        c_addr = min(it.addr_tokens, it.stub_tokens, it.full_tokens)
        c_stub = max(c_addr, min(it.stub_tokens, it.full_tokens))
        c_full = max(c_stub, it.full_tokens)
        info = float(it.info_bits)
        af = float(it.addr_fraction)
        sf = max(af, float(it.stub_fraction))
        u_addr = info * af
        u_stub = info * sf
        u_full = info

        raw_pts: list[tuple[str, int, float]] = [
            ("elided", 0, 0.0),
            ("addr", c_addr, u_addr),
            ("stub", c_stub, u_stub),
            ("full", c_full, u_full),
        ]
        # Collapse equal-cost tiers keeping highest utility, preserving ALL distinct affordable tiers
        by_cost: dict[int, tuple[str, int, float]] = {}
        for mode, cost, util in raw_pts:
            prev = by_cost.get(cost)
            if prev is None or util >= prev[2]:
                by_cost[cost] = (mode, cost, util)
        pts: list[tuple[str, int, float]] = []
        best_u_so_far = -1.0
        for c in sorted(by_cost.keys()):
            pt = by_cost[c]
            if not pts or pt[2] > best_u_so_far:
                pts.append(pt)
                best_u_so_far = pt[2]
        discrete_modes.append(pts)
        item_ids.append(it.item_id)
        total_bits_list.append(info)

    try:
        total_bits = math.fsum(total_bits_list)
    except OverflowError as exc:
        raise ValueError("aggregate info_bits overflows IEEE-754 float range") from exc
    if not math.isfinite(total_bits):
        raise ValueError("aggregate info_bits overflows IEEE-754 float range")

    # Exact Pareto-pruned Multiple-Choice Knapsack DP (switches to bounded fallback only if >4096 states)
    _MAX_FRONTIER = 4096
    frontier: list[tuple[int, float, tuple[int, ...]]] = [(0, 0.0, ())]
    dp_exact = True
    for pts in discrete_modes:
        next_by_cost: dict[int, tuple[float, tuple[int, ...]]] = {}
        for c_prev, u_prev, picks in frontier:
            for m_idx, (_, mc, mu) in enumerate(pts):
                nc = c_prev + mc
                if nc > budget_tokens:
                    continue
                nu = u_prev + mu
                existing = next_by_cost.get(nc)
                if existing is None or nu > existing[0]:
                    next_by_cost[nc] = (nu, picks + (m_idx,))
        # Prune strictly dominated states: increasing cost must strictly improve utility
        pruned: list[tuple[int, float, tuple[int, ...]]] = []
        best_u = -1.0
        for nc in sorted(next_by_cost.keys()):
            nu, npicks = next_by_cost[nc]
            if not pruned or nu > best_u:
                pruned.append((nc, nu, npicks))
                best_u = nu
        frontier = pruned
        if len(frontier) > _MAX_FRONTIER:
            dp_exact = False
            break

    if dp_exact and frontier:
        used, _, chosen_tuple = frontier[-1]
        chosen_step = list(chosen_tuple)
    else:
        # Large-state fallback: greedy concave increments vs single best discrete item (1/2-approx)
        chosen_step = [0] * len(items)
        used = 0
        increments: list[tuple[float, int, int, int]] = []
        for idx, pts in enumerate(discrete_modes):
            for s in range(len(pts) - 1):
                dc = pts[s + 1][1] - pts[s][1]
                du = pts[s + 1][2] - pts[s][2]
                slope = (du / dc) if dc > 0 else float("inf")
                increments.append((slope, dc, idx, s + 1))
        increments.sort(key=lambda t: (-t[0], t[1], item_ids[t[2]], t[3]))
        for _, dc, idx, next_s in increments:
            if chosen_step[idx] == next_s - 1 and used + dc <= budget_tokens:
                chosen_step[idx] = next_s
                used += dc
        greedy_u = math.fsum(discrete_modes[i][chosen_step[i]][2] for i in range(len(items)))
        best_single: tuple[float, int, int, int] = (greedy_u, -1, 0, used)
        for idx, pts in enumerate(discrete_modes):
            for s, (_, mc, mu) in enumerate(pts):
                if mc <= budget_tokens and mu > best_single[0]:
                    best_single = (mu, idx, s, mc)
        if best_single[1] >= 0:
            chosen_step = [0] * len(items)
            chosen_step[best_single[1]] = best_single[2]
            used = best_single[3]

    modes_out: list[tuple[str, str]] = []
    alloc_costs: list[int] = []
    retained_list: list[float] = []
    for idx, pts in enumerate(discrete_modes):
        mode, cost, util = pts[chosen_step[idx]]
        modes_out.append((item_ids[idx], mode))
        alloc_costs.append(cost)
        retained_list.append(util)

    retained = math.fsum(retained_list)
    eff = (retained / total_bits) if total_bits > 0.0 else 1.0
    eff = max(0.0, min(1.0, eff))

    # Shannon entropy S of token allocation across items (bits)
    if used > 0:
        alloc_probs = [c / used for c in alloc_costs if c > 0]
        alloc_s = max(0.0, -math.fsum(p * math.log2(p) for p in alloc_probs))
    else:
        alloc_s = 0.0

    # Marginal inverse temperature beta (bits/token at budget waterline); T = 1 / beta (0 if unconstrained)
    all_full = all(discrete_modes[i][chosen_step[i]][0] == "full" for i in range(len(items)))
    if all_full:
        beta = 0.0
    elif dp_exact and len(frontier) >= 2:
        c_prev, u_prev, _ = frontier[-2]
        c_last, u_last, _ = frontier[-1]
        beta = max(0.0, (u_last - u_prev) / max(1, c_last - c_prev))
    else:
        # Compute smallest marginal slope among accepted or blocked positive upgrades
        accepted_slopes = [
            (discrete_modes[i][chosen_step[i]][2] - discrete_modes[i][chosen_step[i] - 1][2])
            / max(1, discrete_modes[i][chosen_step[i]][1] - discrete_modes[i][chosen_step[i] - 1][1])
            for i in range(len(items))
            if chosen_step[i] > 0
        ]
        blocked_slopes = [
            (discrete_modes[i][chosen_step[i] + 1][2] - discrete_modes[i][chosen_step[i]][2])
            / max(1, discrete_modes[i][chosen_step[i] + 1][1] - discrete_modes[i][chosen_step[i]][1])
            for i in range(len(items))
            if chosen_step[i] + 1 < len(discrete_modes[i])
        ]
        if accepted_slopes:
            beta = max(0.0, min(accepted_slopes))
        elif blocked_slopes:
            beta = max(0.0, max(blocked_slopes))
        else:
            beta = 0.0

    if beta > 0.0:
        try:
            temp = 1.0 / beta
            if not math.isfinite(temp):
                temp = 0.0
        except OverflowError:
            temp = 0.0
    else:
        temp = 0.0

    distortion_u = max(0.0, total_bits - retained)
    ts_term = temp * alloc_s
    helmholtz_f = (distortion_u - ts_term) if math.isfinite(ts_term) else -1e300

    def _fmt_bits(val: float) -> float:
        return round(val, 2) if (val == 0.0 or abs(val) >= 1e-2) else val

    return RateDistortionPlan(
        budget_tokens=budget_tokens,
        used_tokens=used,
        retained_bits=_fmt_bits(retained),
        total_bits=_fmt_bits(total_bits),
        efficiency_rd=round(eff, 4),
        inverse_temperature_beta=round(beta, 6) if (beta == 0.0 or beta >= 1e-4) else beta,
        temperature=round(temp, 4) if (temp == 0.0 or abs(temp) < 1e9) else temp,
        allocation_entropy_bits=round(alloc_s, 4),
        distortion_energy_u=_fmt_bits(distortion_u),
        helmholtz_free_energy_f=_fmt_bits(helmholtz_f),
        modes=tuple(modes_out),
    )


# ---------------------------------------------------------------------------
# 5. Gibbs Free Energy for Refactoring & Sharding (Delta G = Delta H - T Delta S)
# ---------------------------------------------------------------------------


def evaluate_gibbs_refactor(
    edges: Mapping[str, Iterable[str]],
    proposed_groups: Mapping[str, Sequence[str]],
    *,
    node_weights: Mapping[str, float] | None = None,
    temperature: float = 1.0,
) -> GibbsRefactorReport:
    """Evaluate chemical-thermodynamic spontaneity ``Delta_G = Delta_H - T * Delta_S`` of
    partitioning a dependency graph into ``proposed_groups``.

    - ``Delta_H`` (boundary enthalpy): ``2 * mean_NCut * log2(max(2, K))`` where ``NCut``
      is Shi-Malik normalized cut across the proposed partition.
    - ``Delta_S`` (modularity entropy relief): Shannon entropy (bits) of group mass shares.
    - ``Delta_G < 0`` -> ``EXERGONIC`` (spontaneous, clean seam);
      ``Delta_G > 0`` -> ``ENDERGONIC`` (uphill, cuts across cohesive cluster).
    """
    if not _finite_pos(temperature):
        raise ValueError("temperature must be finite and > 0")
    norm_edges = _normalize_edges(edges)

    # Validate proposed_groups: must be disjoint non-empty node sets covering graph nodes
    group_of: dict[str, str] = {}
    non_empty_groups: dict[str, list[str]] = {}
    for gname, members in proposed_groups.items():
        if not isinstance(gname, str) or not gname:
            raise ValueError("group name must be a non-empty str")
        if isinstance(members, (str, bytes, bytearray)):
            raise ValueError(f"members for group {gname!r} must be a sequence of node names, not {type(members).__name__}")
        clean: list[str] = []
        for m in members:
            if not isinstance(m, str):
                raise ValueError(f"member of group {gname!r} must be str")
            if m in group_of:
                raise ValueError(f"node {m!r} assigned to multiple groups ({group_of[m]!r} and {gname!r})")
            group_of[m] = gname
            clean.append(m)
        if clean:
            non_empty_groups[gname] = clean

    # Collect all undirected simple edges & vertex set
    all_nodes: set[str] = set(group_of.keys())
    undir_edges: set[tuple[str, str]] = set()
    for src, dsts in norm_edges.items():
        all_nodes.add(src)
        for d in dsts:
            all_nodes.add(d)
            if src != d:
                a, b = (src, d) if src < d else (d, src)
                undir_edges.add((a, b))

    # Any graph node omitted from proposed_groups is placed into an implicit residual group
    unassigned = sorted(n for n in all_nodes if n not in group_of)
    if unassigned:
        res_name = "__unassigned__"
        while res_name in non_empty_groups:
            res_name += "_"
        non_empty_groups[res_name] = unassigned
        for u in unassigned:
            group_of[u] = res_name

    # Validate ALL node_weights BEFORE any early return
    if node_weights is not None:
        for wk, wv in node_weights.items():
            if not _finite_pos(wv):
                raise ValueError(f"node weight for {wk!r} must be finite and > 0")

    k_groups = len(non_empty_groups)
    n_verts = len(all_nodes)
    n_edges = len(undir_edges)
    if k_groups <= 1 or n_verts <= 1:
        return GibbsRefactorReport(k_groups, n_verts, n_edges, 0, 0.0, 0.0, 0.0, float(temperature), 0.0, 0.0, False, "EQUILIBRIUM")

    # Normalize weights by max_w to eliminate IEEE-754 overflow on 1e308 sums and underflow on 1e-308
    weights: dict[str, float] = {
        nd: float(node_weights[nd]) if (node_weights is not None and nd in node_weights) else 1.0
        for nd in all_nodes
    }
    max_w = max(weights.values(), default=1.0) or 1.0
    scaled_w = {nd: w / max_w for nd, w in weights.items()}

    # Entropy relief Delta_S = Shannon entropy (bits) of group mass distribution
    group_mass = {g: math.fsum(scaled_w[u] for u in mems) for g, mems in non_empty_groups.items()}
    total_mass = math.fsum(group_mass.values()) or 1.0
    delta_s_terms: list[float] = []
    for m in group_mass.values():
        p = m / total_mass
        if p > 0.0:
            delta_s_terms.append(p * math.log2(p))
    delta_s = max(0.0, -math.fsum(delta_s_terms))

    # Shi-Malik Normalized Cut enthalpy Delta_H
    deg: dict[str, int] = {nd: 0 for nd in all_nodes}
    vol_g: dict[str, int] = {g: 0 for g in non_empty_groups}
    cut_g: dict[str, int] = {g: 0 for g in non_empty_groups}
    total_cut_edges = 0
    cut_degree_sum = 0

    for a, b in undir_edges:
        deg[a] += 1
        deg[b] += 1
        ga, gb = group_of[a], group_of[b]
        vol_g[ga] += 1
        vol_g[gb] += 1
        if ga != gb:
            total_cut_edges += 1
            cut_g[ga] += 1
            cut_g[gb] += 1

    for a, b in undir_edges:
        if group_of[a] != group_of[b]:
            cut_degree_sum += deg[a] + deg[b]

    if n_edges == 0:
        mean_ncut = 0.0
        ea = 0.0
    else:
        ncut_terms = [cut_g[g] / vol_g[g] for g in non_empty_groups if vol_g[g] > 0]
        mean_ncut = (math.fsum(ncut_terms) / len(ncut_terms)) if ncut_terms else 0.0
        # Activation barrier E_a: normalized hub-degree pressure on severed seams
        max_deg = max(deg.values(), default=1) or 1
        ea = min(1.0, (cut_degree_sum / (2.0 * max_deg * n_edges))) if total_cut_edges > 0 else 0.0

    delta_h = 2.0 * mean_ncut * math.log2(max(2, k_groups))
    temp = float(temperature)
    ts_prod = temp * delta_s
    if not math.isfinite(ts_prod):
        raise ValueError("temperature * delta_s overflows IEEE-754 float range")
    delta_g = delta_h - ts_prod
    if delta_g < -1e-6:
        regime = "EXERGONIC"
        spont = True
    elif delta_g > 1e-6:
        regime = "ENDERGONIC"
        spont = False
    else:
        regime = "EQUILIBRIUM"
        spont = False

    return GibbsRefactorReport(
        group_count=k_groups,
        vertex_count=n_verts,
        edge_count=n_edges,
        cut_edges=total_cut_edges,
        normalized_cut=round(mean_ncut, 4),
        delta_h_enthalpy=round(delta_h, 4),
        delta_s_entropy=round(delta_s, 4),
        temperature=round(temp, 4),
        delta_g_free_energy=round(delta_g, 4),
        activation_barrier_ea=round(ea, 4),
        spontaneous=spont,
        regime=regime,
    )


# ---------------------------------------------------------------------------
# 6. Landauer Erasure Audit over Compressed Skeletons
# ---------------------------------------------------------------------------


def measure_landauer_erasure(
    raw_events: Sequence[Any],
    compressed_events: Sequence[Any],
    sources_by_path: Mapping[str, str],
    *,
    top_k: int = 6,
) -> LandauerErasureReport:
    """Measure structural information bits retained vs. erased across compressed skeleton events.

    Every event has exact line-range pointers (making erasure thermodynamically reversible
    when hydrated on demand), while ``high_surprise_erased`` flags the highest-entropy
    elided/addr-only symbols where blind assumptions are riskiest.
    """
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    if not raw_events:
        return LandauerErasureReport(0, 0.0, 0.0, 0.0, 100.0, 0.0, 0.0, True, ())

    mode_by_id: dict[str, str] = {}
    for ce in compressed_events:
        ev = getattr(ce, "event", None)
        eid = getattr(ev, "event_id", None)
        mode = getattr(ce, "mode", None)
        if isinstance(eid, str) and isinstance(mode, str):
            mode_by_id[eid] = mode

    lines_by_path: dict[str, list[str]] = {
        p: src.splitlines() for p, src in sources_by_path.items() if isinstance(src, str)
    }

    retained_list: list[float] = []
    erased_list: list[float] = []
    entropies: list[float] = []
    erased_ranked: list[tuple[str, float]] = []
    seen_eids: set[str] = set()
    all_reversible = True

    for ev in raw_events:
        eid = getattr(ev, "event_id", "")
        if not isinstance(eid, str) or not eid:
            continue
        if eid in seen_eids:
            continue
        seen_eids.add(eid)
        path = getattr(ev, "path", "")
        raw_s = getattr(ev, "start_line", 1)
        raw_e = getattr(ev, "end_line", raw_s)
        s_ln = int(raw_s) if isinstance(raw_s, int) and not isinstance(raw_s, bool) else 1
        e_ln = int(raw_e) if isinstance(raw_e, int) and not isinstance(raw_e, bool) else s_ln
        file_lines = lines_by_path.get(path)
        sig_fallback = str(getattr(ev, "signature", "") or "")
        if file_lines is not None:
            if s_ln < 1 or e_ln < s_ln or s_ln > len(file_lines):
                all_reversible = False
                snippet = sig_fallback
            else:
                snippet = "\n".join(file_lines[s_ln - 1 : min(e_ln, len(file_lines))])
                if not snippet.strip():
                    snippet = sig_fallback
        else:
            all_reversible = False
            snippet = sig_fallback

        _, h_bits, bits = _entropy_only(snippet)
        entropies.append(h_bits)

        mode = mode_by_id.get(eid, "elided").lower()
        if mode == "full":
            ret_frac = 1.0
        elif mode == "stub":
            _, _, sig_bits = _entropy_only(sig_fallback)
            ret_frac = min(0.85, max(0.30, sig_bits / max(1.0, bits))) if bits > 0 else 1.0
        elif mode == "addr":
            ret_frac = 0.12
        else:
            ret_frac = 0.0

        r_bits = bits * ret_frac
        e_bits = max(0.0, bits - r_bits)
        retained_list.append(r_bits)
        erased_list.append(e_bits)
        if mode not in ("full", "stub") and e_bits > 0.0:
            # Rank by surprise density erased (bits/tok * erased fraction) so dense logic outranks huge boilerplate
            erased_surprise = round(h_bits * (1.0 - ret_frac), 4)
            erased_ranked.append((eid, erased_surprise))

    tot_ret = math.fsum(retained_list)
    tot_erased = math.fsum(erased_list)
    tot_bits = tot_ret + tot_erased
    ret_pct = (100.0 * tot_ret / tot_bits) if tot_bits > 0.0 else 100.0
    erasure_ratio = (tot_erased / tot_bits) if tot_bits > 0.0 else 0.0
    mean_h = (math.fsum(entropies) / len(entropies)) if entropies else 0.0

    erased_ranked.sort(key=lambda kv: (-kv[1], kv[0]))
    return LandauerErasureReport(
        total_events=len(seen_eids),
        retained_bits=round(tot_ret, 2),
        erased_bits=round(tot_erased, 2),
        total_bits=round(tot_bits, 2),
        retained_bits_pct=round(ret_pct, 2),
        erasure_ratio=round(erasure_ratio, 4),
        mean_entropy_bits=round(mean_h, 4),
        reversible_with_hydration=all_reversible,
        high_surprise_erased=tuple(erased_ranked[:top_k]),
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_thermo(
    paths: Sequence[str | Path],
    *,
    top_k: int = 10,
) -> dict[str, Any]:
    """End-to-end Statistical Thermodynamics & Information Theory audit over source files or directories."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    from prism.skeleton import (
        SUPPORTED_SKELETON_FILENAMES,
        SUPPORTED_SKELETON_SUFFIXES,
        compress_skeleton,
        extract_skeleton,
    )

    sources: dict[str, str] = {}
    all_events = []
    seen_files: set[Path] = set()
    unreadable_paths: list[str] = []

    def _walk_err(err: OSError) -> None:
        bad_p = getattr(err, "filename", None)
        unreadable_paths.append(str(bad_p) if bad_p else str(err))

    for raw_p in paths:
        p = Path(raw_p)
        targets: list[Path] = []
        if p.is_file():
            targets.append(p)
        elif p.is_dir():
            for root_dir, dirnames, filenames in os.walk(p, followlinks=False, onerror=_walk_err):
                dirnames[:] = sorted(
                    d for d in dirnames if d not in _THERMO_SKIP_DIRS and not d.startswith(".")
                )
                for fn in sorted(filenames):
                    fp = Path(root_dir) / fn
                    if not fp.is_symlink() and (
                        fp.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES
                        or fn in SUPPORTED_SKELETON_FILENAMES
                    ):
                        targets.append(fp)
        else:
            unreadable_paths.append(str(raw_p))

        for fp in targets:
            try:
                resolved = fp.resolve()
            except OSError:
                unreadable_paths.append(str(fp))
                continue
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            rel = str(fp)
            try:
                src = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                unreadable_paths.append(rel)
                continue
            sources[rel] = src
            all_events.extend(extract_skeleton(src, rel))

    per_file_profiles: list[dict[str, Any]] = []
    for rel in sorted(sources.keys()):
        prof = compute_information_profile(sources[rel])
        per_file_profiles.append({"file": rel, **prof.to_dict()})
    per_file_profiles.sort(key=lambda r: (-r["surprise_density"], -r["shannon_entropy_bits"], r["file"]))

    corpus_text = "\n".join(sources[k] for k in sorted(sources.keys()))
    corpus_profile = compute_information_profile(corpus_text)
    couplings = compute_cross_language_mi(sources, cross_language_only=False, top_k=top_k)

    comp = compress_skeleton(all_events) if all_events else None
    landauer = (
        measure_landauer_erasure(all_events, comp.events, sources, top_k=top_k)
        if comp is not None
        else LandauerErasureReport(0, 0.0, 0.0, 0.0, 100.0, 0.0, 0.0, True, ())
    )

    return {
        "ok": True,
        "files_analyzed": len(sources),
        "symbols_analyzed": len(all_events),
        "unreadable_paths": unreadable_paths,
        "corpus_profile": corpus_profile.to_dict(),
        "top_information_files": per_file_profiles[:top_k],
        "implicit_couplings": [c.to_dict() for c in couplings],
        "landauer_erasure": landauer.to_dict(),
    }


def format_thermo_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Statistical Thermodynamics & Information Theory report."""
    cp = report["corpus_profile"]
    le = report["landauer_erasure"]
    lines = [
        f"# PRISM THERMODYNAMICS & INFORMATION | files={report['files_analyzed']} | symbols={report['symbols_analyzed']}",
        f"  Shannon / Wiener : H={cp['shannon_entropy_bits']:.3f} bits/tok (norm={cp['normalized_entropy']:.3f}) | flatness={cp['wiener_spectral_flatness']:.3f} | zlib={cp['kolmogorov_ratio']:.3f} | surprise={cp['surprise_density']:.3f}",
        f"  Landauer Audit   : retained={le['retained_bits_pct']:.1f}% ({le['retained_bits']:.0f}/{le['total_bits']:.0f} bits) | erasure={le['erasure_ratio']:.3f} | reversible={le['reversible_with_hydration']}",
    ]
    top_f = report.get("top_information_files", [])
    if top_f:
        lines.append("\n## Highest Information-Density Files")
        for row in top_f[:8]:
            lines.append(
                f"  {row['file']} | H={row['shannon_entropy_bits']:.2f}b | flatness={row['wiener_spectral_flatness']:.3f} | zlib={row['kolmogorov_ratio']:.3f} | surprise={row['surprise_density']:.3f}"
            )
    coups = report.get("implicit_couplings", [])
    if coups:
        lines.append("\n## Implicit Shared-Information Couplings (Mutual Information)")
        for c in coups[:8]:
            tag = " [CROSS-LANG]" if c["cross_language"] else ""
            toks = ", ".join(c["shared_tokens"][:5])
            lines.append(
                f"  {c['file_a']} <-> {c['file_b']} | NMI={c['nmi']:.3f} | {c['shared_info_bits']:.1f} bits{tag} | [{toks}]"
            )
    return "\n".join(lines)
