"""Conceptual Physics & Chemistry of Functions (Zero-Dependency 2D Periodic Table).

Unifies two orthogonal axes across source code (Space 1) and compiled silicon (Space 3):

  - **Axis A — Compute / Transport Atoms** (10 prime-indexed dataflow elements):
    `Cs` (CmpSwap), `Tl` (Tally), `Ps` (PrefixScan), `Sc` (Scatter), `Mg` (Merge),
    `Hp` (HashProbe), `Bx` (BitExtract), `Pj` (PrefixJump), `Wv` (WaveTransform), `Lp` (LinearSweep).
  - **Axis B — Systems / Boundary Invariants** (10 prime-indexed conservation laws aligned
    with Prism's Periodic Table of Systems Invariants):
    `Fc` (Fail-Closed), `Za` (Zero-Alloc), `Tr` (Sparse Active Indexing), `Ev` (Cache/Eviction Sweep),
    `Mf` (Memory Fence / Concurrency), `Td` (Timer / Budget), `Sm` (State-Machine / Regime Dispatch),
    `Bp` (Backpressure / Cap), `Og` (Optimistic Probe), `Dr` (Deterministic Total Order).

Every function becomes a ``FunctionMolecule`` with:
  1. **Molecular Formula** (``[Axis A] | [Axis B]`` + Gödel prime products ``Q_A``, ``Q_B``)
     plus **Bond Order** (first-appearance causal order of atoms, distinguishing structural isomers).
  2. **Valence / Bonding Site** derived strictly from its **blind normalized signature**
     (zero English names!).
  3. **Molar Mass** = irreducible blind ``zlib -9`` structural floor (``zBld``) + English tax %.
  4. **Purity Assay** from ``prism.blind_prime.analyze_name_prime_delta`` (separating real active
     compounds from thin forwarding wrappers, declarations, and silent fallback stubs).
  5. **3D Silicon Physics** (optional, fused from ``prism.binary_xray.analyze_binary_functions``):
     Platonic transport cage + SIMD vector crystal, effective spectral dimension ``d_eff``,
     wire-energy ratio ``WireE``, and physical plumbing %.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import io
import math
from pathlib import Path
import re
import tokenize
from typing import Any, Callable, Mapping, Sequence
import zlib

from prism.binary_xray import analyze_binary_functions
from prism.blind_prime import (
    alpha_normalize_signature,
    alpha_normalize_source,
    analyze_name_prime_delta,
)
from prism.skeleton import estimate_tokens, extract_skeleton

__all__ = [
    "COMPUTE_ATOMS",
    "INVARIANT_ELEMENTS",
    "FunctionMolecule",
    "FunctionIsomer",
    "FunctionReaction",
    "classify_blind_valence",
    "analyze_function_chemistry",
    "analyze_paths_chemistry",
    "find_isomers",
    "find_reactions",
    "format_chemistry_report",
    "UnitError",
    "ComputeQuantity",
    "UNIT_SCALAR",
    "UNIT_BYTES",
    "UNIT_OPS",
    "UNIT_CYCLES",
    "UNIT_TOKENS",
    "UNIT_CACHE_LINES",
    "UNIT_THREADS",
    "ConservationIssue",
    "ConservationReport",
    "check_refactor_conservation",
    "balance_flow",
    "CrossoverResult",
    "solve_crossover_equilibrium",
]


@dataclass(frozen=True)
class ElementSpec:
    sym: str
    prime: int
    name: str
    axis: str  # "A" (compute/transport) or "B" (systems/boundary invariant)
    pattern: re.Pattern[str]


# Axis A: Compute / Data-Movement Atoms (primes 2..29)
COMPUTE_ATOMS: tuple[ElementSpec, ...] = (
    ElementSpec(
        "Cs", 2, "CmpSwap", "A",
        re.compile(
            r"\bstd::swap\s*\(\s*(?!(?:src|dst|cur_dst|alt_dst)\b)|"
            r"\b(?:vminq_|vmaxq_|neon_minmax|csel|cmov)\b|"
            r"\bwhile\s*\([^)]*[<>]=?[^)]*\)\s*\{[^}]{0,120}\[\s*[a-zA-Z_]\w*\s*\]\s*=",
            re.DOTALL,
        ),
    ),
    ElementSpec(
        "Tl", 3, "Tally", "A",
        re.compile(
            r"\+\+\s*(?:bins|cnt|count|hist|h|h0|h1|h2|ht|hbuf|offbuf|counts)\s*\[|"
            r"(?:bins|cnt|count|hist|h|h0|h1|h2|ht|counts)\s*\[[^\]]+\]\s*\+\+|"
            r"\bCounter\s*\(",
        ),
    ),
    ElementSpec(
        "Ps", 5, "PrefixScan", "A",
        re.compile(
            r"(?:pref|sum)\s*\+=\s*(?:c|cnt|count|hist|h|off)\b|"
            r"\boff\s*\[[^\]]+\]\s*=\s*(?:pref|sum)\b|"
            r"\bstart\s*\[[^\]]+\]\s*=\s*sum\b",
        ),
    ),
    ElementSpec(
        "Sc", 7, "Scatter", "A",
        re.compile(
            r"(?:dst|tmp|out|cur_dst)\s*\[\s*(?:off|hist|h\d*|cnt|hbuf|offbuf)\s*\[[^\]]+\]\s*\+\+\s*\]\s*=|"
            r"\ba\s*\[\s*next\s*\[[^\]]+\]\s*\+\+\s*\]\s*=|"
            r"\bscatter_u(?:32|64)_l1_wc\b",
        ),
    ),
    ElementSpec(
        "Mg", 11, "Merge", "A",
        re.compile(
            r"\b(?:neon_merge_runs|merge_adjacent_runs|spectral_stride_merge|powersort_node_power)\b|"
            r"\bwhile\s*\(\s*\w+\s*<\s*\w+\s*&&\s*\w+\s*<\s*\w+\s*\)",
        ),
    ),
    ElementSpec(
        "Hp", 13, "HashProbe", "A",
        re.compile(
            r"\bwhile\s*\(\s*used\s*\[[^\]]+\]\s*&&\s*keys\s*\[[^\]]+\]\s*!=\s*\w+\s*\)|"
            r"11400714819323198485",
        ),
    ),
    ElementSpec(
        "Bx", 17, "BitExtract", "A",
        re.compile(
            r">>\s*(?:shift|sh|pos\[|8|11|12|16|22|24|32|33|40|44|48|54|56)\b[^;\n]*&\s*(?:0x[0-9a-fA-F]+u?|mask)\b|"
            r"\bv\s*&\s*0x(?:FF|3FF|7FF|FFF)u?\b|"
            r"\bstd::(?:popcount|countr_zero|countl_zero)\b|"
            r"\bfusion_swar_(?:pack|rank)_4x4\b",
        ),
    ),
    ElementSpec(
        "Pj", 19, "PrefixJump", "A",
        re.compile(
            r"\bstd::countl_zero\b|\bstd::memcmp\b[^;]{0,120}\bmid\b|\bknown_lcp\b|\bveb_msd_",
            re.DOTALL,
        ),
    ),
    ElementSpec(
        "Wv", 23, "WaveTransform", "A",
        re.compile(
            r"\b(?:std::cos|std::sin|std::complex|fft_radix2|two_pi_over_u|kPi)\b",
        ),
    ),
    ElementSpec(
        "Lp", 29, "LinearSweep", "A",
        re.compile(
            r"\b(?:std::fill_n|std::memcpy|std::copy|std::reverse)\b",
        ),
    ),
)

# Axis B: Systems / Boundary Conservation Invariants (primes 31..71, aligned with PERIODIC_TABLE.md)
INVARIANT_ELEMENTS: tuple[ElementSpec, ...] = (
    ElementSpec(
        "Fc", 31, "Fail-Closed Invariant", "B",
        re.compile(
            r"\breturn\s+false\b|lossless\s+abort|fallback|"
            r"\bif\s*\([^)]*>=\s*universe_u\b|\bif\s*\(\s*span\s*>",
        ),
    ),
    ElementSpec(
        "Za", 37, "Zero-Alloc Hotpath", "B",
        re.compile(
            r"\balignas\s*\(\s*(?:64|128)\s*\)|\bstd::array\s*<|\bnoexcept\b",
        ),
    ),
    ElementSpec(
        "Tr", 41, "Sparse Active Indexing", "B",
        re.compile(
            r"\bdiff_or\b|\bsingle\s*=\s*true\b|\bactive_bits\b|\bactive_passes\b|\btop_shift\b",
        ),
    ),
    ElementSpec(
        "Ev", 43, "Cache-Line / Eviction Sweep", "B",
        re.compile(
            r"\bkLineElems\b|\balignas\s*\(\s*128\s*\)|\bscatter_u(?:32|64)_l1_wc\b|\bfinish_bucket_u",
        ),
    ),
    ElementSpec(
        "Mf", 47, "Memory Fence / Concurrency", "B",
        re.compile(
            r"\bstd::(?:atomic|thread|memory_order)\b|\bfetch_add\b|\bhardware_concurrency\b",
        ),
    ),
    ElementSpec(
        "Td", 53, "Timer / Budget / Limit", "B",
        re.compile(
            r"\bClock::now\b|\bus_since\b|\bconst\s+std::size_t\s+limit\b|\bprobe_us\b",
        ),
    ),
    ElementSpec(
        "Sm", 59, "State-Machine / Regime Dispatch", "B",
        re.compile(
            r"\bRegime::|\bswitch\s*\(|\bDispatchReport\b",
        ),
    ),
    ElementSpec(
        "Bp", 61, "Backpressure / Capacity Cap", "B",
        re.compile(
            r"\bkCap\b|\bkMinRun\b|\bu_cnt\s*>=\s*256\b|\bspan\s*<=\s*65536\b|\bspan\s*>\s*\(1ULL\s*<<",
        ),
    ),
    ElementSpec(
        "Og", 67, "Optimistic Probe / Speculation", "B",
        re.compile(
            r"\bstrided\b|\best_span\b|\blooks_laminar\b|\bfew_uniques\b|\blooks_runs\b",
        ),
    ),
    ElementSpec(
        "Dr", 71, "Deterministic Total Order", "B",
        re.compile(
            r"\bnoexcept\b|\bconstexpr\b|\bstd::stable_sort\b|\bstd::sort\b",
        ),
    ),
)

_ALL_SPEC_BY_SYM: dict[str, ElementSpec] = {
    e.sym: e for e in (*COMPUTE_ATOMS, *INVARIANT_ELEMENTS)
}


@dataclass(frozen=True)
class FunctionMolecule:
    symbol: str
    short_name: str
    path: str
    start_line: int
    end_line: int
    lines: int
    blind_address: str
    blind_signature: str
    valence: str
    compute_atoms: tuple[str, ...]
    bond_order: tuple[str, ...]
    compute_prime_product: int
    invariant_elements: tuple[str, ...]
    invariant_prime_product: int
    formula: str
    molar_mass_bytes: int
    raw_zlib_bytes: int
    english_tax_pct: float
    raw_tokens: int
    blind_tokens: int
    phase_delta: float
    purity_class: str
    conservation: dict[str, bool] = field(default_factory=dict)
    physics: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "short_name": self.short_name,
            "path": self.path,
            "lines": [self.start_line, self.end_line, self.lines],
            "blind_address": self.blind_address,
            "blind_signature": self.blind_signature,
            "valence": self.valence,
            "formula": self.formula,
            "compute_atoms": list(self.compute_atoms),
            "bond_order": list(self.bond_order),
            "compute_prime_product": self.compute_prime_product,
            "invariant_elements": list(self.invariant_elements),
            "invariant_prime_product": self.invariant_prime_product,
            "molar_mass_bytes": self.molar_mass_bytes,
            "raw_zlib_bytes": self.raw_zlib_bytes,
            "english_tax_pct": self.english_tax_pct,
            "phase_delta": self.phase_delta,
            "purity_class": self.purity_class,
            "conservation": dict(self.conservation),
            "physics": self.physics,
        }


@dataclass(frozen=True)
class FunctionIsomer:
    valence: str
    shared_formula: str
    member_a: str
    member_b: str
    bond_order_a: tuple[str, ...]
    bond_order_b: tuple[str, ...]
    mass_delta_bytes: int
    wire_energy_delta: float | None
    kind: str  # "exact_isomer" | "functional_isomer"


@dataclass(frozen=True)
class FunctionReaction:
    donor: str
    carrier: str
    valence: str
    shared_compute: tuple[str, ...]
    catalyst_delta: tuple[str, ...]
    score: float
    wire_energy_gain: float | None


def classify_blind_valence(blind_sig: str) -> str:
    """Infer algebraic bonding valence strictly from a blind alpha-normalized signature (zero English!)."""
    s = re.sub(r"\s+", " ", (blind_sig or "").strip())
    if not s:
        return "UNKNOWN"
    # Extract return portion (before `f0(`) and param list inside `(...)`
    m = re.search(r"^(.*?)\bf\d+\s*\((.*)\)", s)
    if not m:
        return "UNKNOWN"
    ret = m.group(1).strip()
    params = [p.strip() for p in m.group(2).split(",") if p.strip()]
    n_params = len(params)
    has_span = any("std::span<" in p for p in params)
    has_vec = any("std::vector<" in p for p in params)
    has_ptr = any("*" in p for p in params)
    has_simd = any("uint32x4_t" in p or "__m" in p for p in params)

    if has_simd or (has_ptr and not has_span and n_params <= 4):
        return "LEAF_PRIMITIVE"
    if re.search(r"\bbool\b", ret):
        return "GUARDED_REACTIVE"
    if re.search(r"\b(?:std::)?u?int(?:32|64)_t\b|\bsize_t\b|\bdouble\b", ret):
        return "SCALAR_REDUCTION"
    if not re.search(r"\bvoid\b", ret) and (has_span or has_vec) and n_params == 1:
        return "CATALYTIC_DISPATCH"
    if re.search(r"\bvoid\b", ret) and (has_span or has_vec):
        if n_params == 1:
            return "TOTAL_ENDOMORPHISM"
        if n_params == 2:
            p2 = params[1]
            if "size_t" in p2:
                return "PARALLEL_ENGINE"
            if "uint32_t" in p2 or "uint64_t" in p2 or "int" in p2:
                return "BOUNDED_UNIVERSE"
    return "GENERAL_TRANSFORM"


_C_LIKE_COMMENT_OR_STR_RX = re.compile(
    r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'",
    re.DOTALL,
)


def _strip_comments_and_strings(body: str, path: str) -> str:
    """Remove comments and string literals before matching Axis-A/Axis-B patterns."""
    ext = Path(path).suffix.lower()
    if ext in (".py", ".pyi"):
        try:
            out: list[str] = []
            prev_end = (1, 0)
            lines = body.splitlines(keepends=True)
            for tok in tokenize.generate_tokens(io.StringIO(body).readline):
                if tok.type in (tokenize.COMMENT, tokenize.STRING):
                    # Preserve line count / spacing without keeping literal text
                    srow, scol = tok.start
                    erow, ecol = tok.end
                    if srow > prev_end[0]:
                        out.append("\n" * (srow - prev_end[0]))
                    out.append(" " * max(1, (ecol - scol) if erow == srow else 1))
                    if erow > srow:
                        out.append("\n" * (erow - srow))
                    prev_end = tok.end
                elif tok.type != tokenize.ENDMARKER:
                    srow, scol = tok.start
                    if srow > prev_end[0]:
                        out.append("\n" * (srow - prev_end[0]))
                        out.append(" " * scol)
                    elif scol > prev_end[1]:
                        out.append(" " * (scol - prev_end[1]))
                    out.append(tok.string)
                    prev_end = tok.end
            return "".join(out)
        except (tokenize.TokenError, IndentationError):
            # Fallback for partial/indented Python snippet
            cleaned = re.sub(r"#[^\n]*", "", body)
            return re.sub(r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', '""', cleaned)
    # C/C++/JS/TS/Rust/Go/Java: strip //, /*...*/, and string/char literals without stripping #pragma
    def _repl(m: re.Match[str]) -> str:
        txt = m.group(0)
        return "\n" * txt.count("\n") if txt.startswith("/") else " "
    return _C_LIKE_COMMENT_OR_STR_RX.sub(_repl, body)


def _extract_atoms_and_order(body: str, specs: Sequence[ElementSpec]) -> tuple[tuple[str, ...], tuple[str, ...], int]:
    hits: list[tuple[int, ElementSpec]] = []
    for spec in specs:
        m = spec.pattern.search(body)
        if m:
            hits.append((m.start(), spec))
    # Bond order = causal first-appearance order in the function body!
    hits.sort(key=lambda item: (item[0], item[1].prime))
    bond_order = tuple(spec.sym for _, spec in hits)
    canonical = tuple(spec.sym for _, spec in sorted(hits, key=lambda item: item[1].prime))
    prod = 1
    for _, spec in hits:
        prod *= spec.prime
    return canonical, bond_order, prod


def _classify_purity(body: str, lines: int, phase_delta: float) -> str:
    stripped = body.strip()
    if "{" not in stripped:
        return "DECLARATION"
    if lines <= 6 and phase_delta >= 0.35:
        return "THIN_WRAPPER"
    if phase_delta >= 0.45:
        return "FALLBACK_DRIFT"
    return "ACTIVE_COMPOUND"


def _check_conservation(body: str, valence: str) -> dict[str, bool]:
    allocates_heap = bool(re.search(r"\b(?:std::vector|malloc|calloc|new\s)\b", body))
    writes_back = bool(re.search(r"\bif\s*\(\s*src\s*!=\s*a\.data\(\)|std::memcpy\s*\(\s*a\.data\(\)|a\[", body))
    has_abort_guard = bool(re.search(r"\breturn\s+false\b", body))
    return {
        "zero_alloc_hot": not allocates_heap,
        "copy_back_or_inplace": writes_back or valence in ("SCALAR_REDUCTION", "CATALYTIC_DISPATCH"),
        "fail_closed_abort": has_abort_guard or bool(re.search(r"\bif\s*\([^)]*(?:>=|>)\s*(?:universe_u|\(1ULL)", body)),
    }


def _match_binary_physics(
    short_name: str,
    full_sym: str,
    binary_functions: Mapping[str, Mapping[str, Any]] | None,
) -> dict[str, Any] | None:
    if not binary_functions:
        return None
    base_short = short_name.split("@", 1)[0]
    candidates: list[tuple[int, str, Mapping[str, Any]]] = []
    for bname, info in binary_functions.items():
        clean = bname.replace("(anonymous namespace)::", "").split("(")[0]
        tail = clean.split("::")[-1]
        if tail == base_short:
            candidates.append((info.get("instructions", 0), bname, info))
    if not candidates:
        return None
    # Prefer the largest compiled instantiation when overloads share a base name
    candidates.sort(key=lambda item: -item[0])
    _, bname, info = candidates[0]
    tg = info.get("transport_graph", {})
    pg = tg.get("platonic_geometry", {})
    sc = tg.get("simd_core_geometry")
    tr = info.get("territory_residual", {})
    return {
        "binary_symbol": bname,
        "instructions": info.get("instructions", 0),
        "cage_solid": pg.get("nearest_platonic", "unknown"),
        "cage_lambda_2": pg.get("lambda_2", 0.0),
        "cage_lambda_max": pg.get("lambda_max", 0.0),
        "effective_dimension": pg.get("effective_dimension", 0.0),
        "simd_solid": sc.get("nearest_platonic") if isinstance(sc, dict) else None,
        "simd_vector_nodes": sc.get("vector_nodes", 0) if isinstance(sc, dict) else 0,
        "wire_energy_ratio": tg.get("transport_energy_ratio", 0.0),
        "mem_flux_balance": tg.get("mem_flux_balance", 0.0),
        "plumbing_pct": tr.get("plumbing_total_pct", 0.0),
        "dominant_ico_pair": tg.get("icosahedral_harmonics", {}).get("dominant_pair", ""),
        "z_layers": tg.get("z_layers", {}),
    }


def analyze_function_chemistry(
    source: str,
    path: str,
    *,
    binary_functions: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[FunctionMolecule]:
    """Analyze every callable function in ``source`` into its 2D FunctionMolecule."""
    lines = source.splitlines()
    events = extract_skeleton(source, path)
    molecules: list[FunctionMolecule] = []

    for ev in events:
        if ev.kind not in ("func", "function", "method", "def"):
            continue
        sym = ev.event_id.split("::")[-1]
        short = sym.split(".")[-1]
        raw_body = "\n".join(lines[ev.start_line - 1 : ev.end_line])
        line_count = max(1, ev.end_line - ev.start_line + 1)

        norm = alpha_normalize_source(raw_body, path=path)
        blind_body = norm.blind_source
        z_raw = len(zlib.compress(raw_body.encode("utf-8"), 9))
        z_bld = len(zlib.compress(blind_body.encode("utf-8"), 9))
        eng_tax = round(100.0 * max(0.0, (z_raw - z_bld) / max(1, z_raw)), 1)

        blind_sig = alpha_normalize_signature(ev.signature, path=path, symbol_name=sym) if ev.signature else ""
        valence = classify_blind_valence(blind_sig)

        scan_body = _strip_comments_and_strings(raw_body, path)
        c_atoms, bond_order, q_a = _extract_atoms_and_order(scan_body, COMPUTE_ATOMS)
        i_elems, _, q_b = _extract_atoms_and_order(scan_body, INVARIANT_ELEMENTS)
        # Re-check Za strictly: only claim Za if the function allocates no heap vectors/mallocs!
        cons = _check_conservation(scan_body, valence)
        if not cons["zero_alloc_hot"] and "Za" in i_elems:
            i_elems = tuple(x for x in i_elems if x != "Za")
            q_b = math.prod(_ALL_SPEC_BY_SYM[x].prime for x in i_elems) if i_elems else 1

        a_str = "·".join(c_atoms) if c_atoms else "∅"
        b_str = "·".join(i_elems) if i_elems else "∅"
        formula = f"[{a_str}] | [{b_str}]"

        pd = analyze_name_prime_delta(
            sym, raw_body, path=path, start_line=ev.start_line, end_line=ev.end_line
        )
        purity = _classify_purity(raw_body, line_count, pd.phase_delta)
        phys = _match_binary_physics(short, sym, binary_functions)

        molecules.append(
            FunctionMolecule(
                symbol=sym,
                short_name=short,
                path=path,
                start_line=ev.start_line,
                end_line=ev.end_line,
                lines=line_count,
                blind_address=f"[{ev.band}:addr] L{ev.start_line}-L{ev.end_line}",
                blind_signature=blind_sig,
                valence=valence,
                compute_atoms=c_atoms,
                bond_order=bond_order,
                compute_prime_product=q_a,
                invariant_elements=i_elems,
                invariant_prime_product=q_b,
                formula=formula,
                molar_mass_bytes=z_bld,
                raw_zlib_bytes=z_raw,
                english_tax_pct=eng_tax,
                raw_tokens=estimate_tokens(raw_body),
                blind_tokens=estimate_tokens(blind_body),
                phase_delta=round(pd.phase_delta, 3),
                purity_class=purity,
                conservation=cons,
                physics=phys,
            )
        )
    return molecules


def find_isomers(molecules: Sequence[FunctionMolecule]) -> list[FunctionIsomer]:
    """Find structural & functional isomers: same blind valence & compute core, distinct bond topology."""
    active = [m for m in molecules if m.purity_class == "ACTIVE_COMPOUND" and len(m.compute_atoms) >= 2]
    isomers: list[FunctionIsomer] = []
    for i in range(len(active)):
        a = active[i]
        set_a = set(a.compute_atoms)
        for j in range(i + 1, len(active)):
            b = active[j]
            if a.valence != b.valence:
                continue
            set_b = set(b.compute_atoms)
            exact = a.compute_prime_product == b.compute_prime_product
            jaccard = len(set_a & set_b) / max(1, len(set_a | set_b))
            if not exact and jaccard < 0.75:
                continue
            # Require genuine structural distinction (different bond order, mass > 30B, or different SIMD solid/WireE)
            diff_order = a.bond_order != b.bond_order
            mass_diff = b.molar_mass_bytes - a.molar_mass_bytes
            we_delta: float | None = None
            if a.physics and b.physics:
                we_delta = round(b.physics["wire_energy_ratio"] - a.physics["wire_energy_ratio"], 3)
            if exact or diff_order or abs(mass_diff) >= 40:
                shared = "·".join(sorted(set_a & set_b, key=lambda s: _ALL_SPEC_BY_SYM[s].prime))
                isomers.append(
                    FunctionIsomer(
                        valence=a.valence,
                        shared_formula=f"[{shared}]",
                        member_a=a.short_name,
                        member_b=b.short_name,
                        bond_order_a=a.bond_order,
                        bond_order_b=b.bond_order,
                        mass_delta_bytes=mass_diff,
                        wire_energy_delta=we_delta,
                        kind="exact_isomer" if exact else "functional_isomer",
                    )
                )
    isomers.sort(key=lambda x: (0 if x.kind == "exact_isomer" else 1, -abs(x.wire_energy_delta or 0.0), -abs(x.mass_delta_bytes)))
    return isomers


def find_reactions(molecules: Sequence[FunctionMolecule]) -> list[FunctionReaction]:
    """Discover high-leverage catalyst transfers (Donor A supplies Axis-B invariants missing in Carrier B)."""
    active = [m for m in molecules if m.purity_class == "ACTIVE_COMPOUND" and len(m.compute_atoms) >= 2]
    reactions: list[FunctionReaction] = []
    for a in active:
        set_ac = set(a.compute_atoms)
        set_ai = set(a.invariant_elements)
        for b in active:
            if a.symbol == b.symbol or a.valence != b.valence:
                continue
            set_bc = set(b.compute_atoms)
            shared_c = tuple(sorted(set_ac & set_bc, key=lambda s: _ALL_SPEC_BY_SYM[s].prime))
            if len(shared_c) < 2:
                continue
            delta_i = tuple(sorted(set_ai - set(b.invariant_elements), key=lambda s: _ALL_SPEC_BY_SYM[s].prime))
            if not delta_i:
                continue
            we_gain: float | None = None
            bonus = 0.0
            if a.physics and b.physics:
                # Positive gain means donor A spends less wire energy than carrier B
                we_gain = round(b.physics["wire_energy_ratio"] - a.physics["wire_energy_ratio"], 3)
                if we_gain > 0:
                    bonus = we_gain * 10.0
            score = round(len(shared_c) * 1.5 + len(delta_i) * 2.0 + bonus, 2)
            reactions.append(
                FunctionReaction(
                    donor=a.short_name,
                    carrier=b.short_name,
                    valence=a.valence,
                    shared_compute=shared_c,
                    catalyst_delta=delta_i,
                    score=score,
                    wire_energy_gain=we_gain,
                )
            )
    reactions.sort(key=lambda r: (-r.score, r.donor, r.carrier))
    return reactions


def analyze_paths_chemistry(
    paths: Sequence[str | Path],
    *,
    binary_path: str | Path | None = None,
) -> dict[str, Any]:
    """Run full 2D Function Chemistry + 3D Silicon Physics across one or more source files."""
    bin_funcs: dict[str, dict[str, Any]] | None = None
    bin_summary: dict[str, Any] | None = None
    if binary_path is not None:
        bp = Path(binary_path)
        if bp.is_file():
            bf = analyze_binary_functions(bp, min_insns=8)
            bin_funcs = bf.get("functions", {})
            bin_summary = {"path": bp.name, "arch": bf.get("arch", "unknown"), "functions": bf.get("function_count", 0)}

    molecules: list[FunctionMolecule] = []
    for raw_p in paths:
        p = Path(raw_p)
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in (".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".py", ".rs", ".go"):
                    molecules.extend(analyze_function_chemistry(child.read_text(encoding="utf-8", errors="replace"), str(child), binary_functions=bin_funcs))
        elif p.is_file():
            molecules.extend(analyze_function_chemistry(p.read_text(encoding="utf-8", errors="replace"), str(p), binary_functions=bin_funcs))

    isomers = find_isomers(molecules)
    reactions = find_reactions(molecules)

    # Periodic table population summary across Axis A & Axis B
    axis_a_counts = {e.sym: 0 for e in COMPUTE_ATOMS}
    axis_b_counts = {e.sym: 0 for e in INVARIANT_ELEMENTS}
    valence_groups: dict[str, list[str]] = {}
    for m in molecules:
        for sym in m.compute_atoms:
            axis_a_counts[sym] += 1
        for sym in m.invariant_elements:
            axis_b_counts[sym] += 1
        valence_groups.setdefault(m.valence, []).append(m.short_name)

    return {
        "ok": True,
        "molecule_count": len(molecules),
        "binary": bin_summary,
        "axis_a_population": {k: v for k, v in axis_a_counts.items() if v > 0},
        "axis_b_population": {k: v for k, v in axis_b_counts.items() if v > 0},
        "valence_classes": {k: len(v) for k, v in sorted(valence_groups.items(), key=lambda kv: -len(kv[1]))},
        "molecules": [m.to_dict() for m in molecules],
        "isomers": [
            {
                "kind": iso.kind,
                "valence": iso.valence,
                "shared_formula": iso.shared_formula,
                "member_a": iso.member_a,
                "member_b": iso.member_b,
                "bond_order_a": list(iso.bond_order_a),
                "bond_order_b": list(iso.bond_order_b),
                "mass_delta_bytes": iso.mass_delta_bytes,
                "wire_energy_delta": iso.wire_energy_delta,
            }
            for iso in isomers[:20]
        ],
        "reactions": [
            {
                "donor": rx.donor,
                "carrier": rx.carrier,
                "valence": rx.valence,
                "shared_compute": list(rx.shared_compute),
                "catalyst_delta": list(rx.catalyst_delta),
                "score": rx.score,
                "wire_energy_gain": rx.wire_energy_gain,
            }
            for rx in reactions[:15]
        ],
    }


def format_chemistry_report(report: Mapping[str, Any], *, max_rows: int = 40) -> str:
    """Format a compact, high-signal 2D Function Physics/Chemistry report."""
    mols = report.get("molecules", [])
    lines: list[str] = []
    bin_info = report.get("binary")
    bin_tag = f" | binary={bin_info['path']} ({bin_info['arch']}, {bin_info['functions']} funcs)" if bin_info else ""
    lines.append(f"# PRISM FUNCTION PHYSICS & CHEMISTRY | molecules={len(mols)}{bin_tag}")
    lines.append(
        "  Axis A (Compute Atoms)     : "
        + ", ".join(f"{k}:{v}" for k, v in report.get("axis_a_population", {}).items())
    )
    lines.append(
        "  Axis B (Systems Invariants): "
        + ", ".join(f"{k}:{v}" for k, v in report.get("axis_b_population", {}).items())
    )
    lines.append(
        "  Blind Valence Classes      : "
        + ", ".join(f"{k}={v}" for k, v in report.get("valence_classes", {}).items())
    )
    lines.append("")

    has_phys = any(m.get("physics") for m in mols)
    if has_phys:
        hdr = f"{'Molecule':34s} | {'Valence':18s} | {'Mass':>5s} | {'Formula [Axis A] | [Axis B]':32s} | {'Purity':15s} | {'Cage->SIMD':20s} | {'dEff':>4s} | {'WireE':>5s}"
    else:
        hdr = f"{'Molecule':34s} | {'Valence':18s} | {'Mass':>5s} | {'Formula [Axis A] | [Axis B]':32s} | {'Purity':15s} | {'Tax%':>5s}"
    lines.append(hdr)
    lines.append("-" * len(hdr))
    for m in sorted(mols, key=lambda x: x["molar_mass_bytes"])[:max_rows]:
        if has_phys:
            ph = m.get("physics") or {}
            cage = ph.get("cage_solid", "-")
            simd = ph.get("simd_solid") or "-"
            geom = f"{cage[:6]}->{simd}" if ph else "-"
            deff = f"{ph['effective_dimension']:4.1f}" if ph else "   -"
            we = f"{ph['wire_energy_ratio']:5.3f}" if ph else "    -"
            lines.append(
                f"{m['short_name'][:34]:34s} | {m['valence'][:18]:18s} | {m['molar_mass_bytes']:4d}B | "
                f"{m['formula'][:32]:32s} | {m['purity_class'][:15]:15s} | {geom[:20]:20s} | {deff} | {we}"
            )
        else:
            lines.append(
                f"{m['short_name'][:34]:34s} | {m['valence'][:18]:18s} | {m['molar_mass_bytes']:4d}B | "
                f"{m['formula'][:32]:32s} | {m['purity_class'][:15]:15s} | {m['english_tax_pct']:4.1f}%"
            )

    isos = report.get("isomers", [])
    if isos:
        lines.append("\n## Structural & Functional Isomers (Same Valence + Compute Core)")
        for iso in isos[:8]:
            we_s = f" ΔWireE={iso['wire_energy_delta']:+.3f}" if iso["wire_energy_delta"] is not None else ""
            lines.append(
                f"  [{iso['kind']:17s}] {iso['member_a']} <-> {iso['member_b']} | {iso['shared_formula']} | "
                f"order: {'->'.join(iso['bond_order_a'])} vs {'->'.join(iso['bond_order_b'])} | "
                f"Δmass={iso['mass_delta_bytes']:+d}B{we_s}"
            )

    rxs = report.get("reactions", [])
    if rxs:
        lines.append("\n## Top Catalyst Transfer Reactions (Donor -> Carrier)")
        for rx in rxs[:8]:
            we_s = f" WireE_gain={rx['wire_energy_gain']:+.3f}" if rx["wire_energy_gain"] is not None else ""
            lines.append(
                f"  {rx['donor']} -> {rx['carrier']} ({rx['valence']}) | "
                f"core=[{'·'.join(rx['shared_compute'])}] +[{'·'.join(rx['catalyst_delta'])}] | "
                f"score={rx['score']:.2f}{we_s}"
            )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# v0.6.0 primitives: dimensional analysis, conservation, flow balance, crossover
# ---------------------------------------------------------------------------

_DIM_NAMES: tuple[str, ...] = ("bytes", "ops", "cycles", "tokens", "cache_lines", "threads")
_Dims = tuple[int, int, int, int, int, int]


class UnitError(ValueError):
    """Raised when combining ComputeQuantity values with incompatible dimensions."""


@dataclass(frozen=True)
class ComputeQuantity:
    """A scalar carrying integer exponents over (bytes, ops, cycles, tokens, cache_lines, threads)."""

    value: float
    dims: _Dims = (0, 0, 0, 0, 0, 0)

    def __post_init__(self) -> None:
        if isinstance(self.value, bool) or not isinstance(self.value, (int, float, Fraction)):
            raise UnitError(f"value must be numeric, got {type(self.value).__name__}")
        object.__setattr__(self, "value", float(self.value))
        if len(self.dims) != len(_DIM_NAMES):
            raise UnitError(f"dims must have {len(_DIM_NAMES)} entries, got {len(self.dims)}")
        validated: list[int] = []
        for d in self.dims:
            if isinstance(d, bool) or not isinstance(d, int):
                raise UnitError(f"dimension exponents must be exact integers, got {d!r}")
            validated.append(d)
        object.__setattr__(self, "dims", tuple(validated))

    @classmethod
    def of(
        cls,
        value: float,
        *,
        bytes: int = 0,  # noqa: A002 - unit name mirrors the dimension
        ops: int = 0,
        cycles: int = 0,
        tokens: int = 0,
        cache_lines: int = 0,
        threads: int = 0,
    ) -> "ComputeQuantity":
        return cls(float(value), (bytes, ops, cycles, tokens, cache_lines, threads))

    @staticmethod
    def _coerce(other: Any) -> "ComputeQuantity | None":
        if isinstance(other, ComputeQuantity):
            return other
        if isinstance(other, (int, float, Fraction)) and not isinstance(other, bool):
            return ComputeQuantity(float(other), UNIT_SCALAR.dims)
        return None

    def _require_same(self, other: "ComputeQuantity", op: str) -> None:
        if self.dims != other.dims:
            raise UnitError(
                f"cannot {op} [{self.format_dims()}] and [{other.format_dims()}]"
            )

    def __add__(self, other: Any) -> "ComputeQuantity":
        # Allow numeric 0 as the additive identity so Python's built-in sum([q1, q2]) works cleanly.
        if not isinstance(other, (bool, ComputeQuantity)) and isinstance(other, (int, float, Fraction)) and other == 0:
            return self
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        self._require_same(o, "add")
        return ComputeQuantity(self.value + o.value, self.dims)

    __radd__ = __add__

    def __sub__(self, other: Any) -> "ComputeQuantity":
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        self._require_same(o, "subtract")
        return ComputeQuantity(self.value - o.value, self.dims)

    def __rsub__(self, other: Any) -> "ComputeQuantity":
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        return o - self

    def __mul__(self, other: Any) -> "ComputeQuantity":
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        dims = tuple(a + b for a, b in zip(self.dims, o.dims))
        return ComputeQuantity(self.value * o.value, dims)  # type: ignore[arg-type]

    __rmul__ = __mul__

    def __truediv__(self, other: Any) -> "ComputeQuantity":
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        if o.value == 0:
            raise ZeroDivisionError("ComputeQuantity division by zero")
        dims = tuple(a - b for a, b in zip(self.dims, o.dims))
        return ComputeQuantity(self.value / o.value, dims)  # type: ignore[arg-type]

    def __rtruediv__(self, other: Any) -> "ComputeQuantity":
        o = self._coerce(other)
        if o is None:
            return NotImplemented
        return o / self

    def __neg__(self) -> "ComputeQuantity":
        return ComputeQuantity(-self.value, self.dims)

    def is_dimensionless(self) -> bool:
        return all(d == 0 for d in self.dims)

    def format_dims(self) -> str:
        parts = [
            name if d == 1 else f"{name}^{d}"
            for name, d in zip(_DIM_NAMES, self.dims)
            if d != 0
        ]
        return "·".join(parts) if parts else "1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "dims": dict(zip(_DIM_NAMES, self.dims)),
            "units": self.format_dims(),
        }


UNIT_SCALAR = ComputeQuantity(1.0, (0, 0, 0, 0, 0, 0))
UNIT_BYTES = ComputeQuantity(1.0, (1, 0, 0, 0, 0, 0))
UNIT_OPS = ComputeQuantity(1.0, (0, 1, 0, 0, 0, 0))
UNIT_CYCLES = ComputeQuantity(1.0, (0, 0, 1, 0, 0, 0))
UNIT_TOKENS = ComputeQuantity(1.0, (0, 0, 0, 1, 0, 0))
UNIT_CACHE_LINES = ComputeQuantity(1.0, (0, 0, 0, 0, 1, 0))
UNIT_THREADS = ComputeQuantity(1.0, (0, 0, 0, 0, 0, 1))


@dataclass(frozen=True)
class ConservationIssue:
    severity: str  # "ERROR" | "WARN"
    kind: str
    symbol: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {"severity": self.severity, "kind": self.kind, "symbol": self.symbol, "message": self.message}


@dataclass(frozen=True)
class ConservationReport:
    ok: bool
    before_name: str
    after_name: str
    dropped_invariants: tuple[str, ...]
    added_invariants: tuple[str, ...]
    dropped_atoms: tuple[str, ...]
    added_atoms: tuple[str, ...]
    valence_changed: bool
    issues: tuple[ConservationIssue, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "before_name": self.before_name,
            "after_name": self.after_name,
            "dropped_invariants": list(self.dropped_invariants),
            "added_invariants": list(self.added_invariants),
            "dropped_atoms": list(self.dropped_atoms),
            "added_atoms": list(self.added_atoms),
            "valence_changed": self.valence_changed,
            "issues": [i.to_dict() for i in self.issues],
        }


def _by_prime(syms: set[str]) -> tuple[str, ...]:
    return tuple(sorted(syms, key=lambda s: (_ALL_SPEC_BY_SYM[s].prime if s in _ALL_SPEC_BY_SYM else 10**9, s)))


def check_refactor_conservation(
    before: FunctionMolecule,
    after: FunctionMolecule,
    *,
    require_charge_balance: bool = True,
) -> ConservationReport:
    """Check that a refactor conserves Axis-B invariants and blind valence (charge)."""
    b_inv, a_inv = set(before.invariant_elements), set(after.invariant_elements)
    b_atm, a_atm = set(before.compute_atoms), set(after.compute_atoms)
    dropped_inv, added_inv = _by_prime(b_inv - a_inv), _by_prime(a_inv - b_inv)
    dropped_atm, added_atm = _by_prime(b_atm - a_atm), _by_prime(a_atm - b_atm)
    sym = after.symbol or before.symbol
    issues: list[ConservationIssue] = []

    for e in dropped_inv:
        name = _ALL_SPEC_BY_SYM[e].name if e in _ALL_SPEC_BY_SYM else e
        issues.append(ConservationIssue("ERROR", "dropped_invariant", sym, f"Axis-B invariant {e} ({name}) dropped"))

    valence_changed = before.valence != after.valence
    if (
        require_charge_balance
        and valence_changed
        and before.valence != "UNKNOWN"
        and after.valence != "UNKNOWN"
    ):
        issues.append(
            ConservationIssue("ERROR", "valence_changed", sym, f"valence {before.valence} -> {after.valence}")
        )

    if dropped_atm or added_atm:
        issues.append(
            ConservationIssue(
                "WARN",
                "atom_change",
                sym,
                f"Axis-A atoms -[{'·'.join(dropped_atm)}] +[{'·'.join(added_atm)}]",
            )
        )

    if before.physics and after.physics:
        we_b = before.physics.get("wire_energy_ratio")
        we_a = after.physics.get("wire_energy_ratio")
        if isinstance(we_b, (int, float)) and isinstance(we_a, (int, float)) and we_a - we_b > 0.15:
            issues.append(
                ConservationIssue("WARN", "wire_energy_jump", sym, f"WireE {we_b:.3f} -> {we_a:.3f} (+{we_a - we_b:.3f})")
            )

    ok = not any(i.severity == "ERROR" for i in issues)
    return ConservationReport(
        ok=ok,
        before_name=before.symbol,
        after_name=after.symbol,
        dropped_invariants=dropped_inv,
        added_invariants=added_inv,
        dropped_atoms=dropped_atm,
        added_atoms=added_atm,
        valence_changed=valence_changed,
        issues=tuple(issues),
    )


def balance_flow(species_matrix: Sequence[Sequence[int | Fraction]]) -> list[tuple[int, ...]]:
    """Exact integer null-space basis of A (A·x = 0) via Fraction RREF.

    Each basis vector is primitive (gcd 1) with a positive leading nonzero entry.
    Returns [] when A has full column rank.
    """
    rows = [list(r) for r in species_matrix]
    if not rows or not rows[0]:
        raise ValueError("species_matrix must be non-empty")
    n = len(rows[0])
    if any(len(r) != n for r in rows):
        raise ValueError("species_matrix is ragged")
    m = [[Fraction(v) for v in r] for r in rows]

    pivots: list[int] = []
    r = 0
    for c in range(n):
        if r >= len(m):
            break
        pr = next((i for i in range(r, len(m)) if m[i][c] != 0), None)
        if pr is None:
            continue
        m[r], m[pr] = m[pr], m[r]
        pv = m[r][c]
        m[r] = [v / pv for v in m[r]]
        for i in range(len(m)):
            if i != r and m[i][c] != 0:
                f = m[i][c]
                m[i] = [a - f * b for a, b in zip(m[i], m[r])]
        pivots.append(c)
        r += 1

    free = [c for c in range(n) if c not in pivots]
    basis: list[tuple[int, ...]] = []
    for fc in free:
        vec = [Fraction(0)] * n
        vec[fc] = Fraction(1)
        for row_i, pc in enumerate(pivots):
            vec[pc] = -m[row_i][fc]
        lcm = 1
        for v in vec:
            lcm = lcm * v.denominator // math.gcd(lcm, v.denominator)
        ints = [int(v * lcm) for v in vec]
        g = 0
        for v in ints:
            g = math.gcd(g, v)
        ints = [v // g for v in ints] if g else ints
        lead = next(v for v in ints if v != 0)
        if lead < 0:
            ints = [-v for v in ints]
        basis.append(tuple(ints))
    return basis


@dataclass(frozen=True)
class CrossoverResult:
    converged: bool
    x_star: float | None
    cost_at_x: float | None
    delta_at_x: float | None
    iterations: int
    winner_below: str
    winner_above: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "converged": self.converged,
            "x_star": self.x_star,
            "cost_at_x": self.cost_at_x,
            "delta_at_x": self.delta_at_x,
            "iterations": self.iterations,
            "winner_below": self.winner_below,
            "winner_above": self.winner_above,
        }


def solve_crossover_equilibrium(
    cost_a: Callable[[float], float],
    cost_b: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    tol: float = 1e-6,
    max_iter: int = 100,
) -> CrossoverResult:
    """Bisection for cost_a(x) == cost_b(x) on [lo, hi]; winners are the cheaper side ('a'|'b')."""
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError("lo and hi must be finite")
    if lo >= hi:
        raise ValueError("lo must be < hi")
    if not (math.isfinite(tol) and tol > 0):
        raise ValueError("tol must be finite and > 0")
    if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter < 1:
        raise ValueError("max_iter must be an integer >= 1")

    def _eval(x: float) -> tuple[float, float, float]:
        ca = float(cost_a(x))
        cb = float(cost_b(x))
        return ca, cb, ca - cb

    ca_lo, cb_lo, d_lo = _eval(lo)
    ca_hi, cb_hi, d_hi = _eval(hi)
    if not (math.isfinite(ca_lo) and math.isfinite(cb_lo) and math.isfinite(ca_hi) and math.isfinite(cb_hi)):
        raise ValueError("cost functions must be finite at lo and hi")

    def cheaper(d: float) -> str:
        return "a" if d < 0 else "b"

    def other(w: str) -> str:
        return "b" if w == "a" else "a"

    if d_lo == 0 or d_hi == 0:
        if d_lo == 0 and d_hi == 0:
            mid0 = lo + 0.5 * (hi - lo)
            ca_m, cb_m, d_m = _eval(mid0)
            if math.isfinite(ca_m) and math.isfinite(cb_m) and d_m != 0:
                w = cheaper(d_m)
                return CrossoverResult(True, lo, ca_lo, 0.0, 0, w, w)
            return CrossoverResult(True, lo, ca_lo, 0.0, 0, "tie", "tie")
        if d_lo == 0:
            above = cheaper(d_hi)
            return CrossoverResult(True, lo, ca_lo, 0.0, 0, other(above), above)
        below = cheaper(d_lo)
        return CrossoverResult(True, hi, ca_hi, 0.0, 0, below, other(below))

    if (d_lo < 0) == (d_hi < 0):
        w = cheaper(d_lo)
        return CrossoverResult(False, None, None, None, 0, w, w)

    below, above = cheaper(d_lo), cheaper(d_hi)
    a, b = lo, hi
    sign_a_neg = d_lo < 0
    iterations = 0
    mid = a + 0.5 * (b - a)
    ca_mid, cb_mid, d_mid = ca_lo, cb_lo, d_lo
    converged = False
    while iterations < max_iter:
        iterations += 1
        mid = a + 0.5 * (b - a)
        ca_mid, cb_mid, d_mid = _eval(mid)
        if not (math.isfinite(ca_mid) and math.isfinite(cb_mid) and math.isfinite(d_mid)):
            return CrossoverResult(False, None, None, None, iterations, below, above)
        if d_mid == 0 or 0.5 * (b - a) <= tol:
            converged = True
            break
        if (d_mid < 0) == sign_a_neg:
            a = mid
        else:
            b = mid
    return CrossoverResult(converged, mid, ca_mid, d_mid, iterations, below, above)
