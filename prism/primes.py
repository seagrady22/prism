"""Density-Paged Suspect Prime Engine & Periodic Atomic Table Compression (Zero-Dependency Stdlib Leaf).

Assigns every standalone indivisible concept ("Suspect Prime" — leaf function, constant,
equation variable, irreducible SCC, or atomic kernel) a globally unique, density-ordered
2-byte prime ``P = (D << 8) | L`` and maps it bijectively onto the IUPAC Periodic Table:

  1. **Density-Paged 8-Bit Prime Fields (``P = (D << 8) | L``):**
     - ``D = 0`` (``0..255``): **54 primes** (``2..251``) — maps **1-to-1 onto Periods 1-5
       (``H`` = 1 through Noble Gas ``Xe`` = 54)**! Light, ubiquitous primitives fit in 1 byte.
     - ``D = 1`` (``256..511``): **43 primes** (``257..509``) — maps onto ``Cs`` (55) .. ``Bk`` (97).
     - ``D = 2`` (``512..767``): **38 primes** (``521..761``) — maps onto ``Cf`` (98) .. ``Og`` (118)
       + systematic superheavy transuranics (``Uue`` = 119 ..).
     - Across ``D = 0..255`` (exact 2-byte ``uint16``): **6,542 globally coprime primes**
       (``2..65,521``), thinning naturally with mass per the Prime Number Theorem.
     - Ordering Suspect Primes by operational density ``rho`` (mass per 1 indivisible unit)
       makes composite bit-length ``log2(M) = sum(a_i * log2(P_i))`` a literal **Molar Mass**
       while automatically Huffman-packing the lightest primitives into the smallest primes.

  2. **Unlabeled Composite Compression:**
     - **Only standalone indivisible concepts** (Suspect Primes) carry entries in the Periodic
       Table legend.
     - **Composites are never labeled**: every composite function, call chain, or derived equation
       compresses directly into its exact integer prime product ``M = prod(P_i ** a_i)`` and
       strictly bijective canonical IUPAC periodic formula (e.g. ``H2HeCs`` <-> ``3084``), paired
       with a first-appearance chiral order tuple to distinguish non-commutative isomers.

  3. **Scale Jumping / Renormalization (Condense UP, Fission DOWN):**
     - **Jump UP (``condense_molecule``):** Promote a dense Field-``k`` molecule into a single
       prime in Field ``>= k + 1``, rewriting composites that contain it while preserving exact
       floor equivalence.
     - **Jump DOWN (``fission_prime``):** Split a Suspect Prime when deeper zoom (``prism_hydrate``
       / ``prism_binary``) proves it composite, rewriting every composite and condensation cleanly.
     - **Floor-Normalized Algebra (``molecule_gcd``, ``molecule_lcm``, ``molecule_contains``):**
       Iteratively expands condensed/fissioned primes to a shared floor before computing ``gcd``
       or ``lcm`` so cross-density queries never lie.

Leaf-safe dependency rule: top-level imports ONLY Python stdlib (all cross-module calls
into ``prism._safe_io``, ``prism.blind_prime``, and ``prism.skeleton`` are downward lazy
imports -> guaranteed 0 dependency cycles).
"""
from __future__ import annotations

import ast
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence
import zlib

__all__ = [
    "MAX_DENSITY_FIELD",
    "MAX_EXPONENT",
    "MAX_MOLECULE_BITS",
    "FIELD0_PRIME_COUNT",
    "PERIODIC_ELEMENTS",
    "PeriodicElement",
    "ConceptSpec",
    "SuspectPrime",
    "CompositeMolecule",
    "CompressionBenchmark",
    "PrimePeriodicTable",
    "is_prime",
    "primes_in_field",
    "prime_to_field_slot",
    "field_slot_to_prime",
    "format_density_addr",
    "parse_density_addr",
    "prime_index",
    "nth_prime",
    "atomic_element",
    "prime_to_element",
    "element_to_prime",
    "encode_periodic_formula",
    "parse_periodic_formula",
    "factorize_molecule",
    "factors_to_int",
    "molar_mass_bits",
    "extract_equation_concepts",
    "build_periodic_prime_table",
    "expand_to_floor",
    "condense_molecule",
    "fission_prime",
    "molecule_gcd",
    "molecule_lcm",
    "molecule_contains",
    "benchmark_prime_compression",
    "analyze_sources_primes",
    "analyze_paths_primes",
    "format_prime_report",
]

MAX_DENSITY_FIELD: int = 4095  # primes up to (4096 * 256 - 1) = 1,048,575 (82,025 primes)
_MAX_PRIME_UNIVERSE: int = (MAX_DENSITY_FIELD + 1) * 256 - 1
_MAX_PRIME_COUNT: int = 82_025  # exact pi(1_048_575)
MAX_MOLECULE_BITS: int = 8192  # <= 2,467 decimal digits (safely under Python's 4,300 str limit)
MAX_EXPONENT: int = 8192  # aligned with MAX_MOLECULE_BITS so 2**k round-trips symmetrically
FIELD0_PRIME_COUNT: int = 54  # pi(256) == 54 == Z(Xe), exact closing Noble Gas of Period 5
_MAX_CONCEPTS: int = 65_536  # strictly <= _MAX_PRIME_COUNT so valid inputs never exhaust primes
_MAX_FORMULA_LEN: int = 65_536
_UINT64_LIMIT: int = 1 << 64
_DEFAULT_OCTAVE_RATIO: float = 4.0  # 4x irreducible mass jump per density shell D
_MAX_AUTO_CONDENSE_DEPTH: int = 6
_MAX_POLLARD_STEPS: int = 200_000


# ==================================================================== 1. IUPAC Periodic Table

@dataclass(frozen=True)
class PeriodicElement:
    """Single element on the IUPAC Periodic Table (Z = 1..118 + systematic Z >= 119)."""

    atomic_number: int
    symbol: str
    name: str
    period: int
    group: int
    block: str
    family: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "Z": self.atomic_number,
            "symbol": self.symbol,
            "name": self.name,
            "period": self.period,
            "group": self.group,
            "block": self.block,
            "family": self.family,
        }


# All 118 standard IUPAC elements: (Z, symbol, name, period, group, block, family).
# Group 0 denotes lanthanides (57..71) and actinides (89..103) in f-block.
_RAW_IUPAC_118: tuple[tuple[int, str, str, int, int, str, str], ...] = (
    # Period 1 (2)
    (1, "H", "Hydrogen", 1, 1, "s", "nonmetal"),
    (2, "He", "Helium", 1, 18, "s", "noble_gas"),
    # Period 2 (8)
    (3, "Li", "Lithium", 2, 1, "s", "alkali_metal"),
    (4, "Be", "Beryllium", 2, 2, "s", "alkaline_earth"),
    (5, "B", "Boron", 2, 13, "p", "metalloid"),
    (6, "C", "Carbon", 2, 14, "p", "nonmetal"),
    (7, "N", "Nitrogen", 2, 15, "p", "nonmetal"),
    (8, "O", "Oxygen", 2, 16, "p", "nonmetal"),
    (9, "F", "Fluorine", 2, 17, "p", "halogen"),
    (10, "Ne", "Neon", 2, 18, "p", "noble_gas"),
    # Period 3 (8)
    (11, "Na", "Sodium", 3, 1, "s", "alkali_metal"),
    (12, "Mg", "Magnesium", 3, 2, "s", "alkaline_earth"),
    (13, "Al", "Aluminium", 3, 13, "p", "post_transition"),
    (14, "Si", "Silicon", 3, 14, "p", "metalloid"),
    (15, "P", "Phosphorus", 3, 15, "p", "nonmetal"),
    (16, "S", "Sulfur", 3, 16, "p", "nonmetal"),
    (17, "Cl", "Chlorine", 3, 17, "p", "halogen"),
    (18, "Ar", "Argon", 3, 18, "p", "noble_gas"),
    # Period 4 (18)
    (19, "K", "Potassium", 4, 1, "s", "alkali_metal"),
    (20, "Ca", "Calcium", 4, 2, "s", "alkaline_earth"),
    (21, "Sc", "Scandium", 4, 3, "d", "transition_metal"),
    (22, "Ti", "Titanium", 4, 4, "d", "transition_metal"),
    (23, "V", "Vanadium", 4, 5, "d", "transition_metal"),
    (24, "Cr", "Chromium", 4, 6, "d", "transition_metal"),
    (25, "Mn", "Manganese", 4, 7, "d", "transition_metal"),
    (26, "Fe", "Iron", 4, 8, "d", "transition_metal"),
    (27, "Co", "Cobalt", 4, 9, "d", "transition_metal"),
    (28, "Ni", "Nickel", 4, 10, "d", "transition_metal"),
    (29, "Cu", "Copper", 4, 11, "d", "transition_metal"),
    (30, "Zn", "Zinc", 4, 12, "d", "transition_metal"),
    (31, "Ga", "Gallium", 4, 13, "p", "post_transition"),
    (32, "Ge", "Germanium", 4, 14, "p", "metalloid"),
    (33, "As", "Arsenic", 4, 15, "p", "metalloid"),
    (34, "Se", "Selenium", 4, 16, "p", "nonmetal"),
    (35, "Br", "Bromine", 4, 17, "p", "halogen"),
    (36, "Kr", "Krypton", 4, 18, "p", "noble_gas"),
    # Period 5 (18) — closes at Z = 54 (Xe) == pi(256) (exact 8-bit prime ceiling!)
    (37, "Rb", "Rubidium", 5, 1, "s", "alkali_metal"),
    (38, "Sr", "Strontium", 5, 2, "s", "alkaline_earth"),
    (39, "Y", "Yttrium", 5, 3, "d", "transition_metal"),
    (40, "Zr", "Zirconium", 5, 4, "d", "transition_metal"),
    (41, "Nb", "Niobium", 5, 5, "d", "transition_metal"),
    (42, "Mo", "Molybdenum", 5, 6, "d", "transition_metal"),
    (43, "Tc", "Technetium", 5, 7, "d", "transition_metal"),
    (44, "Ru", "Ruthenium", 5, 8, "d", "transition_metal"),
    (45, "Rh", "Rhodium", 5, 9, "d", "transition_metal"),
    (46, "Pd", "Palladium", 5, 10, "d", "transition_metal"),
    (47, "Ag", "Silver", 5, 11, "d", "transition_metal"),
    (48, "Cd", "Cadmium", 5, 12, "d", "transition_metal"),
    (49, "In", "Indium", 5, 13, "p", "post_transition"),
    (50, "Sn", "Tin", 5, 14, "p", "post_transition"),
    (51, "Sb", "Antimony", 5, 15, "p", "metalloid"),
    (52, "Te", "Tellurium", 5, 16, "p", "metalloid"),
    (53, "I", "Iodine", 5, 17, "p", "halogen"),
    (54, "Xe", "Xenon", 5, 18, "p", "noble_gas"),
    # Period 6 (32)
    (55, "Cs", "Caesium", 6, 1, "s", "alkali_metal"),
    (56, "Ba", "Barium", 6, 2, "s", "alkaline_earth"),
    (57, "La", "Lanthanum", 6, 3, "f", "lanthanide"),
    (58, "Ce", "Cerium", 6, 0, "f", "lanthanide"),
    (59, "Pr", "Praseodymium", 6, 0, "f", "lanthanide"),
    (60, "Nd", "Neodymium", 6, 0, "f", "lanthanide"),
    (61, "Pm", "Promethium", 6, 0, "f", "lanthanide"),
    (62, "Sm", "Samarium", 6, 0, "f", "lanthanide"),
    (63, "Eu", "Europium", 6, 0, "f", "lanthanide"),
    (64, "Gd", "Gadolinium", 6, 0, "f", "lanthanide"),
    (65, "Tb", "Terbium", 6, 0, "f", "lanthanide"),
    (66, "Dy", "Dysprosium", 6, 0, "f", "lanthanide"),
    (67, "Ho", "Holmium", 6, 0, "f", "lanthanide"),
    (68, "Er", "Erbium", 6, 0, "f", "lanthanide"),
    (69, "Tm", "Thulium", 6, 0, "f", "lanthanide"),
    (70, "Yb", "Ytterbium", 6, 0, "f", "lanthanide"),
    (71, "Lu", "Lutetium", 6, 3, "d", "lanthanide"),
    (72, "Hf", "Hafnium", 6, 4, "d", "transition_metal"),
    (73, "Ta", "Tantalum", 6, 5, "d", "transition_metal"),
    (74, "W", "Tungsten", 6, 6, "d", "transition_metal"),
    (75, "Re", "Rhenium", 6, 7, "d", "transition_metal"),
    (76, "Os", "Osmium", 6, 8, "d", "transition_metal"),
    (77, "Ir", "Iridium", 6, 9, "d", "transition_metal"),
    (78, "Pt", "Platinum", 6, 10, "d", "transition_metal"),
    (79, "Au", "Gold", 6, 11, "d", "transition_metal"),
    (80, "Hg", "Mercury", 6, 12, "d", "transition_metal"),
    (81, "Tl", "Thallium", 6, 13, "p", "post_transition"),
    (82, "Pb", "Lead", 6, 14, "p", "post_transition"),
    (83, "Bi", "Bismuth", 6, 15, "p", "post_transition"),
    (84, "Po", "Polonium", 6, 16, "p", "post_transition"),
    (85, "At", "Astatine", 6, 17, "p", "halogen"),
    (86, "Rn", "Radon", 6, 18, "p", "noble_gas"),
    # Period 7 (32)
    (87, "Fr", "Francium", 7, 1, "s", "alkali_metal"),
    (88, "Ra", "Radium", 7, 2, "s", "alkaline_earth"),
    (89, "Ac", "Actinium", 7, 3, "f", "actinide"),
    (90, "Th", "Thorium", 7, 0, "f", "actinide"),
    (91, "Pa", "Protactinium", 7, 0, "f", "actinide"),
    (92, "U", "Uranium", 7, 0, "f", "actinide"),
    (93, "Np", "Neptunium", 7, 0, "f", "actinide"),
    (94, "Pu", "Plutonium", 7, 0, "f", "actinide"),
    (95, "Am", "Americium", 7, 0, "f", "actinide"),
    (96, "Cm", "Curium", 7, 0, "f", "actinide"),
    (97, "Bk", "Berkelium", 7, 0, "f", "actinide"),
    (98, "Cf", "Californium", 7, 0, "f", "actinide"),
    (99, "Es", "Einsteinium", 7, 0, "f", "actinide"),
    (100, "Fm", "Fermium", 7, 0, "f", "actinide"),
    (101, "Md", "Mendelevium", 7, 0, "f", "actinide"),
    (102, "No", "Nobelium", 7, 0, "f", "actinide"),
    (103, "Lr", "Lawrencium", 7, 3, "d", "actinide"),
    (104, "Rf", "Rutherfordium", 7, 4, "d", "transition_metal"),
    (105, "Db", "Dubnium", 7, 5, "d", "transition_metal"),
    (106, "Sg", "Seaborgium", 7, 6, "d", "transition_metal"),
    (107, "Bh", "Bohrium", 7, 7, "d", "transition_metal"),
    (108, "Hs", "Hassium", 7, 8, "d", "transition_metal"),
    (109, "Mt", "Meitnerium", 7, 9, "d", "transition_metal"),
    (110, "Ds", "Darmstadtium", 7, 10, "d", "transition_metal"),
    (111, "Rg", "Roentgenium", 7, 11, "d", "transition_metal"),
    (112, "Cn", "Copernicium", 7, 12, "d", "transition_metal"),
    (113, "Nh", "Nihonium", 7, 13, "p", "post_transition"),
    (114, "Fl", "Flerovium", 7, 14, "p", "post_transition"),
    (115, "Mc", "Moscovium", 7, 15, "p", "post_transition"),
    (116, "Lv", "Livermorium", 7, 16, "p", "post_transition"),
    (117, "Ts", "Tennessine", 7, 17, "p", "halogen"),
    (118, "Og", "Oganesson", 7, 18, "p", "noble_gas"),
)

PERIODIC_ELEMENTS: tuple[PeriodicElement, ...] = tuple(
    PeriodicElement(*row) for row in _RAW_IUPAC_118
)
_SYMBOL_TO_Z: dict[str, int] = {el.symbol: el.atomic_number for el in PERIODIC_ELEMENTS}

_IUPAC_DIGIT_ROOTS: tuple[str, ...] = (
    "nil", "un", "bi", "tri", "quad", "pent", "hex", "sept", "oct", "enn",
)
_IUPAC_DIGIT_SYMS: tuple[str, ...] = ("n", "u", "b", "t", "q", "p", "h", "s", "o", "e")
_IUPAC_SYM_TO_DIGIT: dict[str, int] = {ch: i for i, ch in enumerate(_IUPAC_DIGIT_SYMS)}


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {type(value).__name__}")
    return value


def _systematic_iupac_element(z: int) -> PeriodicElement:
    """Build deterministic IUPAC systematic element for Z >= 119 (bijective base-10 symbol)."""
    digits = [int(ch) for ch in str(z)]
    sym = "".join(_IUPAC_DIGIT_SYMS[d] for d in digits).capitalize()
    roots = [_IUPAC_DIGIT_ROOTS[d] for d in digits]
    parts: list[str] = []
    for idx, r in enumerate(roots):
        if idx > 0 and roots[idx - 1] == "enn" and r == "nil":
            parts[-1] = "en"
        parts.append(r)
    stem = "".join(parts)
    full_name = (stem + "um").capitalize() if stem.endswith("i") else (stem + "ium").capitalize()
    period = 8 + (z - 119) // 50
    return PeriodicElement(
        atomic_number=z,
        symbol=sym,
        name=full_name,
        period=period,
        group=0,
        block="g",
        family="superheavy",
    )


def atomic_element(atomic_number: int) -> PeriodicElement:
    """Return the IUPAC PeriodicElement for atomic number ``Z >= 1``."""
    z = _require_int(atomic_number, "atomic_number")
    if z < 1:
        raise ValueError(f"atomic_number must be >= 1, got {z}")
    if z <= len(PERIODIC_ELEMENTS):
        return PERIODIC_ELEMENTS[z - 1]
    return _systematic_iupac_element(z)


def _symbol_to_atomic_number(symbol: str) -> int:
    """Bijectively map an IUPAC symbol (``H..Og`` or systematic ``Uue..``) to ``Z >= 1``."""
    if not isinstance(symbol, str) or not symbol or not symbol.isascii():
        raise ValueError(f"invalid periodic symbol: {symbol!r}")
    if symbol in _SYMBOL_TO_Z:
        return _SYMBOL_TO_Z[symbol]
    # Systematic superheavy symbol: >= 3 ASCII letters, bounded length so Z never overflows!
    if 3 <= len(symbol) <= 12 and symbol[0].isupper() and symbol[1:].islower():
        low = symbol.lower()
        if all(ch in _IUPAC_SYM_TO_DIGIT for ch in low) and low[0] != "n":
            z = 0
            for ch in low:
                z = z * 10 + _IUPAC_SYM_TO_DIGIT[ch]
            if z >= 119:
                return z
    raise ValueError(f"unknown or non-canonical IUPAC element symbol: {symbol!r}")


# ==================================================================== 2. Density-Paged Prime Engine

def _jacobi_symbol(a: int, n: int) -> int:
    """Compute Jacobi symbol ``(a / n)`` for odd ``n >= 3``."""
    a %= n
    result = 1
    while a != 0:
        while (a & 1) == 0:
            a >>= 1
            if (n & 7) in (3, 5):
                result = -result
        a, n = n, a
        if (a & 3) == 3 and (n & 3) == 3:
            result = -result
        a %= n
    return result if n == 1 else 0


def _strong_lucas_probable_prime(n: int) -> bool:
    """Selfridge strong Lucas probable prime test (Baillie-PSW half)."""
    r = math.isqrt(n)
    if r * r == n:
        return False
    # Choose first D in 5, -7, 9, -11, ... with Jacobi(D, n) == -1
    d = 5
    step = 0
    while True:
        j = _jacobi_symbol(d, n)
        if j == 0:
            return abs(d) == n
        if j == -1:
            break
        d = -(d + 2) if d > 0 else -(d - 2)
        step += 1
        if step > 1000:
            return False
    p_param = 1
    q_param = (1 - d) // 4
    if math.gcd(q_param, n) != 1:
        return False

    # Write n + 1 = s_odd * 2^s_twos
    delta = n + 1
    s_twos = 0
    while (delta & 1) == 0:
        delta >>= 1
        s_twos += 1

    # Lucas sequence U_k, V_k mod n via binary doubling
    inv2 = (n + 1) // 2
    u = 1
    v = p_param % n
    qk = q_param % n

    for bit in bin(delta)[3:]:
        u = (u * v) % n
        v = (v * v - 2 * qk) % n
        qk = (qk * qk) % n
        if bit == "1":
            u_next = (p_param * u + v) * inv2 % n
            v_next = (d * u + p_param * v) * inv2 % n
            u, v = u_next, v_next
            qk = (qk * q_param) % n

    if u == 0 or v == 0:
        return True
    for _ in range(s_twos - 1):
        v = (v * v - 2 * qk) % n
        qk = (qk * qk) % n
        if v == 0:
            return True
    return False


def is_prime(n: int) -> bool:
    """Primality test (rejects bool/non-int).

    Uses exact trial division for ``n < 10^6``, deterministic Miller-Rabin with the first
    20 prime bases ``2..71`` (proven exact well beyond ``3.317e24``), plus the Selfridge
    strong Lucas test (full Baillie-PSW, which has zero known counterexamples).
    """
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError(f"is_prime expects int, got {type(n).__name__}")
    if n < 2:
        return False
    small_primes = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71)
    for sp in small_primes:
        if n == sp:
            return True
        if n % sp == 0:
            return False
    if n < 73 * 73:
        return True
    if n < 1_000_000:
        d = 73
        while d * d <= n:
            if n % d == 0 or n % (d + 2) == 0:
                return False
            d += 6
        return True

    d_odd = n - 1
    s = 0
    while (d_odd & 1) == 0:
        d_odd >>= 1
        s += 1

    for a in small_primes:
        if a >= n:
            continue
        x = pow(a, d_odd, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False

    # Baillie-PSW strong Lucas verification eliminates all known strong pseudoprimes
    return _strong_lucas_probable_prime(n)


def _sieve_primes_up_to(limit: int) -> tuple[int, ...]:
    if limit < 2:
        return ()
    sieve = bytearray(b"\x01") * (limit + 1)
    sieve[0] = 0
    sieve[1] = 0
    r = math.isqrt(limit)
    for i in range(2, r + 1):
        if sieve[i]:
            sieve[i * i : limit + 1 : i] = b"\x00" * (((limit - i * i) // i) + 1)
    return tuple(i for i, flag in enumerate(sieve) if flag)


# Cached 16-bit prime universe (fields D = 0..255 -> 6,542 primes up to 65,521)
_PRIMES_16BIT: tuple[int, ...] = _sieve_primes_up_to(65535)
_PRIME_TO_INDEX_16BIT: dict[int, int] = {p: i + 1 for i, p in enumerate(_PRIMES_16BIT)}

_EXTENDED_LIMIT: int = 65535
_EXTENDED_PRIMES: tuple[int, ...] = _PRIMES_16BIT
_EXTENDED_INDEX: dict[int, int] = _PRIME_TO_INDEX_16BIT


def _ensure_prime_cache(max_n: int) -> None:
    global _EXTENDED_LIMIT, _EXTENDED_PRIMES, _EXTENDED_INDEX
    if max_n <= _EXTENDED_LIMIT:
        return
    if max_n > _MAX_PRIME_UNIVERSE:
        raise ValueError(
            f"prime universe limit exceeded: {max_n} > {_MAX_PRIME_UNIVERSE} "
            f"(MAX_DENSITY_FIELD={MAX_DENSITY_FIELD})"
        )
    target = _EXTENDED_LIMIT + 1
    while target - 1 < max_n:
        target = min(_MAX_PRIME_UNIVERSE + 1, target * 2)
    primes = _sieve_primes_up_to(target - 1)
    _EXTENDED_LIMIT = target - 1
    _EXTENDED_PRIMES = primes
    _EXTENDED_INDEX = {p: i + 1 for i, p in enumerate(primes)}


@lru_cache(maxsize=512)
def primes_in_field(field: int) -> tuple[int, ...]:
    """Return all global primes ``P = (field << 8) | L`` in density field ``field`` (0..MAX_DENSITY_FIELD)."""
    d = _require_int(field, "field")
    if d < 0 or d > MAX_DENSITY_FIELD:
        raise ValueError(f"field must be in [0, {MAX_DENSITY_FIELD}], got {d}")
    lo = d << 8
    hi = lo + 255
    _ensure_prime_cache(hi)
    arr = _EXTENDED_PRIMES
    l_idx, r_idx = 0, len(arr)
    while l_idx < r_idx:
        mid = (l_idx + r_idx) // 2
        if arr[mid] < lo:
            l_idx = mid + 1
        else:
            r_idx = mid
    start = l_idx
    end = start
    n_arr = len(arr)
    while end < n_arr and arr[end] <= hi:
        end += 1
    return arr[start:end]


def prime_to_field_slot(p: int) -> tuple[int, int]:
    """Decompose global prime ``P`` into ``(density_field D, 8-bit slot L)`` where ``P == (D << 8) | L``."""
    val = _require_int(p, "p")
    if val < 2 or val > _MAX_PRIME_UNIVERSE:
        raise ValueError(f"prime {val} out of supported density-field range [2, {_MAX_PRIME_UNIVERSE}]")
    if not is_prime(val):
        raise ValueError(f"{val} is not a prime number")
    return val >> 8, val & 0xFF


def field_slot_to_prime(field: int, slot: int) -> int:
    """Reconstruct global prime ``P = (field << 8) | slot``, validating primality."""
    d = _require_int(field, "field")
    l_val = _require_int(slot, "slot")
    if d < 0 or d > MAX_DENSITY_FIELD:
        raise ValueError(f"field must be in [0, {MAX_DENSITY_FIELD}], got {d}")
    if l_val < 0 or l_val > 255:
        raise ValueError(f"slot must be an 8-bit integer in [0, 255], got {l_val}")
    p = (d << 8) | l_val
    if not is_prime(p):
        raise ValueError(f"({d}, {l_val}) -> {p} is not prime")
    return p


def format_density_addr(p: int) -> str:
    """Format global prime as canonical compact address: ``'7'`` for Field 0, ``'D:L'`` for Field D >= 1."""
    d, l_val = prime_to_field_slot(p)
    return str(l_val) if d == 0 else f"{d}:{l_val}"


def _parse_canonical_uint(tok: str, label: str) -> int:
    if not tok or not tok.isascii() or not tok.isdigit():
        raise ValueError(f"invalid {label}: {tok!r}")
    if len(tok) > 1 and tok[0] == "0":
        raise ValueError(f"leading zero not allowed in {label}: {tok!r}")
    if len(tok) > 10:
        raise ValueError(f"{label} exceeds supported range: {tok!r}")
    return int(tok)


def parse_density_addr(addr: str) -> int:
    """Parse canonical ``'7'`` (Field 0), ``'D:L'`` (Field D >= 1), or bare global prime ``P``."""
    if not isinstance(addr, str) or not addr.strip():
        raise ValueError(f"invalid density address: {addr!r}")
    s = addr.strip()
    if ":" in s:
        parts = s.split(":")
        if len(parts) != 2:
            raise ValueError(f"invalid density address: {addr!r}")
        d = _parse_canonical_uint(parts[0], "density field")
        if d == 0:
            raise ValueError(f"field 0 uses bare address without '0:' prefix: {addr!r}")
        l_val = _parse_canonical_uint(parts[1], "density slot")
        return field_slot_to_prime(d, l_val)
    p = _parse_canonical_uint(s, "density address")
    if p > _MAX_PRIME_UNIVERSE:
        raise ValueError(f"prime {p} exceeds MAX_DENSITY_FIELD ({MAX_DENSITY_FIELD})")
    d, l_val = prime_to_field_slot(p)
    return (d << 8) | l_val


def prime_index(p: int) -> int:
    """Return 1-based prime index ``Z = pi(p)`` (``2 -> 1 (H)``, ``251 -> 54 (Xe)``, ``257 -> 55 (Cs)``)."""
    val = _require_int(p, "p")
    if val < 2 or val > _MAX_PRIME_UNIVERSE:
        raise ValueError(f"prime {val} out of supported range [2, {_MAX_PRIME_UNIVERSE}]")
    _ensure_prime_cache(val)
    idx = _EXTENDED_INDEX.get(val)
    if idx is None:
        raise ValueError(f"{val} is not prime")
    return idx


def nth_prime(z: int) -> int:
    """Return the ``z``-th prime (1-based: ``1 -> 2``, ``54 -> 251``, ``55 -> 257``)."""
    idx = _require_int(z, "z")
    if idx < 1:
        raise ValueError(f"z must be >= 1, got {idx}")
    if idx > _MAX_PRIME_COUNT:
        raise ValueError(f"z={idx} exceeds prime cache capacity ({_MAX_PRIME_COUNT} primes)")
    if idx <= len(_EXTENDED_PRIMES):
        return _EXTENDED_PRIMES[idx - 1]
    est = 15 if idx < 6 else int(idx * (math.log(idx) + math.log(math.log(idx)) + 1.5)) + 64
    _ensure_prime_cache(min(_MAX_PRIME_UNIVERSE, max(est, _EXTENDED_LIMIT * 2)))
    if idx > len(_EXTENDED_PRIMES):
        _ensure_prime_cache(_MAX_PRIME_UNIVERSE)
    if idx > len(_EXTENDED_PRIMES):
        raise ValueError(f"z={idx} exceeds prime cache capacity ({len(_EXTENDED_PRIMES)} primes)")
    return _EXTENDED_PRIMES[idx - 1]


def prime_to_element(p: int) -> PeriodicElement:
    """Bijectively map global prime ``p`` to its IUPAC Periodic Table element (``Z = pi(p)``)."""
    return atomic_element(prime_index(p))


def element_to_prime(symbol_or_z: str | int) -> int:
    """Bijectively map an IUPAC element symbol (``'H'``, ``'Xe'``, ``'Cs'``) or ``Z`` to its global prime."""
    if isinstance(symbol_or_z, str):
        z = _symbol_to_atomic_number(symbol_or_z)
    else:
        z = _require_int(symbol_or_z, "symbol_or_z")
    return nth_prime(z)


# ==================================================================== 3. Molecular Arithmetic & Periodic Formulas

def _normalize_factors(
    factors: Mapping[int, int] | Sequence[tuple[int, int]],
    *,
    enforce_cap: bool = True,
) -> tuple[tuple[int, int], ...]:
    merged: dict[int, int] = {}
    items = factors.items() if isinstance(factors, Mapping) else factors
    for raw_p, raw_e in items:
        p = _require_int(raw_p, "prime")
        e = _require_int(raw_e, "exponent")
        if not is_prime(p):
            raise ValueError(f"factor {p} is not prime")
        if e < 0:
            raise ValueError(f"exponent for prime {p} must be >= 0, got {e}")
        if e == 0:
            continue
        merged[p] = merged.get(p, 0) + e
    if enforce_cap:
        for p, e in merged.items():
            if e > MAX_EXPONENT:
                raise ValueError(f"exponent {e} for prime {p} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
    return tuple(sorted(merged.items()))


def molar_mass_bits(factors: Mapping[int, int] | Sequence[tuple[int, int]] | int) -> float:
    """Exact additive Molar Mass ``log2(M) = sum(a_i * log2(P_i))`` in bits."""
    if isinstance(factors, int) and not isinstance(factors, bool):
        if factors < 1:
            raise ValueError(f"molecule integer must be >= 1, got {factors}")
        return 0.0 if factors == 1 else math.log2(factors)
    norm = _normalize_factors(factors, enforce_cap=False)
    return math.fsum(e * math.log2(p) for p, e in norm)


def factors_to_int(
    factors: Mapping[int, int] | Sequence[tuple[int, int]],
    *,
    max_bits: int = MAX_MOLECULE_BITS,
) -> int | None:
    """Multiply prime factors into exact integer ``M``, returning ``None`` if bit-length exceeds ``max_bits``."""
    norm = _normalize_factors(factors, enforce_cap=False)
    if not norm:
        return 1
    est_bits = math.fsum(e * math.log2(p) for p, e in norm)
    if est_bits > max_bits + 0.5:
        return None
    acc = 1
    for p, e in norm:
        acc *= pow(p, e)
        if acc.bit_length() > max_bits:
            return None
    return acc


def _pollard_brent_factor(n: int, *, budget: list[int]) -> int | None:
    """Deterministic bounded Brent-Pollard rho factor finder (returns nontrivial factor or None)."""
    if (n & 1) == 0:
        return 2
    r = math.isqrt(n)
    if r * r == n:
        return r
    # Check small exact integer roots (cubes, 5th powers) quickly
    for c_seed in (1, 3, 5, 7, 11, 13, 17, 19):
        if budget[0] <= 0:
            return None
        y = 2
        m = 128
        g = 1
        q = 1
        r_pow = 1
        x = y
        ys = y
        while g == 1 and budget[0] > 0:
            x = y
            steps = min(r_pow, budget[0])
            for _ in range(steps):
                y = (y * y + c_seed) % n
            budget[0] -= steps
            k = 0
            while k < r_pow and g == 1 and budget[0] > 0:
                ys = y
                lim = min(m, r_pow - k, budget[0])
                for _ in range(lim):
                    y = (y * y + c_seed) % n
                    q = (q * abs(x - y)) % n
                budget[0] -= lim
                g = math.gcd(q, n)
                k += lim
            r_pow <<= 1
        if g == n:
            while budget[0] > 0:
                ys = (ys * ys + c_seed) % n
                budget[0] -= 1
                g = math.gcd(abs(x - ys), n)
                if g > 1:
                    break
        if 1 < g < n:
            return g
    return None


def factorize_molecule(
    m: int,
    *,
    known_primes: Sequence[int] | None = None,
) -> tuple[tuple[int, int], ...]:
    """Return exact sorted ``((prime, exponent), ...)`` factorization of positive integer ``m``.

    Uses fast trial division over known/cached primes, O(1) exact square-root splitting,
    and bounded deterministic Brent-Pollard rho; raises ``ValueError`` if a composite
    exceeds the deterministic work budget (never hangs unboundedly on adversarial semiprimes).
    """
    val = _require_int(m, "m")
    if val < 1:
        raise ValueError(f"molecule integer must be >= 1, got {val}")
    if val == 1:
        return ()
    if val.bit_length() > MAX_MOLECULE_BITS:
        raise ValueError(f"molecule integer exceeds MAX_MOLECULE_BITS ({MAX_MOLECULE_BITS})")

    rem = val
    out: dict[int, int] = {}

    if known_primes is not None:
        for kp in sorted(set(known_primes)):
            p = _require_int(kp, "known_prime")
            if p < 2:
                continue
            if rem % p == 0:
                if not is_prime(p):
                    raise ValueError(f"known_primes entry {p} is not prime")
                cnt = 0
                while rem % p == 0:
                    rem //= p
                    cnt += 1
                out[p] = out.get(p, 0) + cnt
                if rem == 1:
                    break

    if rem > 1:
        for p in _EXTENDED_PRIMES:
            if p * p > rem:
                break
            if rem % p == 0:
                cnt = 0
                while rem % p == 0:
                    rem //= p
                    cnt += 1
                out[p] = out.get(p, 0) + cnt
                if rem == 1:
                    break

    if rem > 1:
        # Iterative bounded splitting via square-root + Brent-Pollard rho
        work: list[tuple[int, int]] = [(rem, 1)]
        budget = [_MAX_POLLARD_STEPS]
        while work:
            cur, mult = work.pop()
            if cur == 1:
                continue
            if is_prime(cur):
                out[cur] = out.get(cur, 0) + mult
                continue
            r = math.isqrt(cur)
            if r * r == cur:
                work.append((r, mult * 2))
                continue
            fac = _pollard_brent_factor(cur, budget=budget)
            if fac is None:
                raise ValueError(
                    f"composite factor ({cur.bit_length()} bits) exceeds deterministic factorization budget"
                )
            other = cur // fac
            work.append((fac, mult))
            work.append((other, mult))

    return tuple(sorted(out.items()))


def encode_periodic_formula(
    factors_or_int: Mapping[int, int] | Sequence[tuple[int, int]] | int,
) -> str:
    """Encode a composite molecule bijectively as a canonical unlabeled IUPAC Periodic Formula."""
    if isinstance(factors_or_int, int) and not isinstance(factors_or_int, bool):
        norm = _normalize_factors(factorize_molecule(factors_or_int), enforce_cap=True)
    else:
        norm = _normalize_factors(factors_or_int, enforce_cap=True)
    if not norm:
        return "1"
    parts: list[str] = []
    for p, exp in norm:
        sym = prime_to_element(p).symbol
        parts.append(sym if exp == 1 else f"{sym}{exp}")
    formula = "".join(parts)
    if len(formula) > _MAX_FORMULA_LEN:
        raise ValueError(f"encoded periodic formula length {len(formula)} exceeds cap ({_MAX_FORMULA_LEN})")
    return formula


_FORMULA_TOKEN_RE = re.compile(r"([A-Z][a-z]*)([0-9]*)")


def parse_periodic_formula(formula: str) -> tuple[tuple[int, int], ...]:
    """Parse a canonical unlabeled IUPAC Periodic Formula (e.g. ``H2HeCs``) back into exact
    ``((prime, exp), ...)``. Strictly enforces ascending prime order and no duplicate elements
    so ``encode_periodic_formula`` <-> ``parse_periodic_formula`` is an exact bijection."""
    if not isinstance(formula, str):
        raise ValueError(f"formula must be str, got {type(formula).__name__}")
    s = formula.strip()
    if not s or len(s) > _MAX_FORMULA_LEN:
        raise ValueError(f"invalid periodic formula length: {len(s)}")
    if s == "1":
        return ()
    if not s.isascii():
        raise ValueError(f"periodic formula must be ASCII: {formula!r}")
    pos = 0
    prev_p = 0
    out: list[tuple[int, int]] = []
    for m in _FORMULA_TOKEN_RE.finditer(s):
        if m.start() != pos:
            raise ValueError(f"unexpected syntax in periodic formula at offset {pos}: {formula!r}")
        pos = m.end()
        sym, exp_s = m.group(1), m.group(2)
        p = element_to_prime(sym)
        if p <= prev_p:
            raise ValueError(
                f"non-canonical periodic formula order/duplicate at {sym!r} (must be strictly ascending Z): {formula!r}"
            )
        prev_p = p
        if exp_s:
            if exp_s.startswith("0"):
                raise ValueError(f"invalid leading zero in exponent for {sym}: {formula!r}")
            exp = int(exp_s)
            if exp < 2:
                raise ValueError(f"explicit exponent must be >= 2 for {sym}, got {exp}")
            if exp > MAX_EXPONENT:
                raise ValueError(f"exponent {exp} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
        else:
            exp = 1
        out.append((p, exp))
    if pos != len(s):
        raise ValueError(f"trailing invalid syntax in periodic formula at offset {pos}: {formula!r}")
    return tuple(out)


# ==================================================================== 4. Core Data Structures

@dataclass(frozen=True)
class ConceptSpec:
    """Input specification for any standalone concept, equation, place, or code unit."""

    unit_id: str
    name: str
    body: str = ""
    kind: str = "concept"
    refs: tuple[str, ...] = ()
    density_hint: float | None = None
    address: str = ""
    source_path: str = ""
    line_start: int = 0
    line_end: int = 0
    external_calls: tuple[str, ...] = ()


@dataclass(frozen=True)
class SuspectPrime:
    """Indivisible standalone concept assigned a density-paged prime & IUPAC element."""

    prime: int
    field: int
    slot: int
    density_addr: str
    atomic_number: int
    element_symbol: str
    element_name: str
    period: int
    family: str
    density: float
    molar_mass_bits: float
    status: str  # "suspect_prime" | "scc_nucleus" | "fission_candidate" | "condensed"
    canonical_name: str
    kind: str
    blind_hash: str
    aliases: tuple[str, ...] = ()
    addresses: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "prime": self.prime,
            "field": self.field,
            "slot": self.slot,
            "density_addr": self.density_addr,
            "Z": self.atomic_number,
            "symbol": self.element_symbol,
            "element": self.element_name,
            "period": self.period,
            "family": self.family,
            "density": round(self.density, 4),
            "molar_mass_bits": round(self.molar_mass_bits, 4),
            "status": self.status,
            "canonical_name": self.canonical_name,
            "kind": self.kind,
            "blind_hash": self.blind_hash,
            "aliases": list(self.aliases),
            "addresses": list(self.addresses),
        }


@dataclass(frozen=True)
class CompositeMolecule:
    """Unlabeled composite compressed purely into its prime product & IUPAC periodic formula."""

    slot_index: int
    address: str
    factors: tuple[tuple[int, int], ...]
    molecule_int: int | None
    formula: str
    molar_mass_bits: float
    max_field: int
    fits_uint64: bool
    chiral_order: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot_index": self.slot_index,
            "address": self.address,
            "factors": [[p, e] for p, e in self.factors],
            "molecule_int": self.molecule_int,
            "formula": self.formula,
            "molar_mass_bits": round(self.molar_mass_bits, 4),
            "max_field": self.max_field,
            "fits_uint64": self.fits_uint64,
            "chiral_order": list(self.chiral_order),
        }


@dataclass(frozen=True)
class CompressionBenchmark:
    """Honest byte- and token-level compression audit of the Periodic Prime encoding."""

    total_units: int
    standalone_unit_count: int
    prime_count: int
    dedup_collapsed_count: int
    composite_count: int
    unlabeled_composite_pct: float
    raw_source_bytes: int
    raw_source_tokens: int
    raw_graph_bytes: int
    raw_graph_tokens: int
    prime_legend_bytes: int
    prime_legend_tokens: int
    condensation_bytes: int
    condensation_tokens: int
    composite_stream_bytes: int
    composite_stream_tokens: int
    compressed_total_bytes: int
    compressed_total_tokens: int
    source_compression_ratio: float
    graph_compression_ratio: float
    byte_compression_ratio: float
    uint64_fit_pct: float
    field_histogram: tuple[tuple[int, int], ...]
    roundtrip_verified: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_units": self.total_units,
            "standalone_unit_count": self.standalone_unit_count,
            "prime_count": self.prime_count,
            "dedup_collapsed_count": self.dedup_collapsed_count,
            "composite_count": self.composite_count,
            "unlabeled_composite_pct": round(self.unlabeled_composite_pct, 2),
            "raw_source_bytes": self.raw_source_bytes,
            "raw_source_tokens": self.raw_source_tokens,
            "raw_graph_bytes": self.raw_graph_bytes,
            "raw_graph_tokens": self.raw_graph_tokens,
            "prime_legend_bytes": self.prime_legend_bytes,
            "prime_legend_tokens": self.prime_legend_tokens,
            "condensation_bytes": self.condensation_bytes,
            "condensation_tokens": self.condensation_tokens,
            "composite_stream_bytes": self.composite_stream_bytes,
            "composite_stream_tokens": self.composite_stream_tokens,
            "compressed_total_bytes": self.compressed_total_bytes,
            "compressed_total_tokens": self.compressed_total_tokens,
            "source_compression_ratio": round(self.source_compression_ratio, 3),
            "graph_compression_ratio": round(self.graph_compression_ratio, 3),
            "byte_compression_ratio": round(self.byte_compression_ratio, 3),
            "uint64_fit_pct": round(self.uint64_fit_pct, 2),
            "field_histogram": {str(d): c for d, c in self.field_histogram},
            "roundtrip_verified": self.roundtrip_verified,
        }


@dataclass(frozen=True)
class PrimePeriodicTable:
    """Density-paged Periodic Table of Suspect Primes + unlabeled compressed composites."""

    density_mode: str
    primes: tuple[SuspectPrime, ...]
    composites: tuple[CompositeMolecule, ...]
    condensations: tuple[tuple[int, tuple[tuple[int, int], ...]], ...] = ()
    fissions: tuple[tuple[int, tuple[tuple[int, int], ...]], ...] = ()
    benchmark: CompressionBenchmark | None = None
    unreadable_paths: tuple[str, ...] = ()

    @property
    def prime_map(self) -> dict[int, SuspectPrime]:
        return {sp.prime: sp for sp in self.primes}

    @property
    def condensation_map(self) -> dict[int, tuple[tuple[int, int], ...]]:
        return dict(self.condensations)

    @property
    def fission_map(self) -> dict[int, tuple[tuple[int, int], ...]]:
        return dict(self.fissions)

    def render_compact_legend(self) -> str:
        """Render the self-contained standalone Prime Legend (+ any unlabeled density-jump
        condensation rules, with zero composite string names)."""
        lines = [
            f"{sp.element_symbol}={sp.density_addr}:{sp.canonical_name}"
            for sp in self.primes
        ]
        if self.condensations:
            lines.append("# CONDENSE")
            for cp, cfacs in self.condensations:
                sym = prime_to_element(cp).symbol
                lines.append(f"{sym}={format_density_addr(cp)}:{encode_periodic_formula(cfacs)}")
        return "\n".join(lines)

    def render_composite_stream(self, *, use_formula: bool = True) -> str:
        """Render the unlabeled composite stream (pure IUPAC formulas or pure integers)."""
        if use_formula:
            return " ".join(c.formula for c in self.composites)
        parts: list[str] = []
        for c in self.composites:
            parts.append(str(c.molecule_int) if c.molecule_int is not None else c.formula)
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "density_mode": self.density_mode,
            "prime_count": len(self.primes),
            "composite_count": len(self.composites),
            "primes": [sp.to_dict() for sp in self.primes],
            "composites": [c.to_dict() for c in self.composites],
            "condensations": {
                str(p): [[q, e] for q, e in facs] for p, facs in self.condensations
            },
            "fissions": {
                str(p): [[q, e] for q, e in facs] for p, facs in self.fissions
            },
            "benchmark": self.benchmark.to_dict() if self.benchmark is not None else None,
            "unreadable_paths": list(self.unreadable_paths),
        }


# ==================================================================== 5. Density Scoring & SCC Sieve

def _shannon_entropy_bits(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    total = len(text)
    ent = 0.0
    for c in counts.values():
        p = c / total
        ent -= p * math.log2(p)
    return ent


def _compute_concept_density(spec: ConceptSpec, blind_body: str) -> tuple[float, int]:
    """Compute operational density ``rho > 0`` (bits of irreducible mass per 1 indivisible unit)
    and estimated branch/operator count."""
    if spec.density_hint is not None:
        if isinstance(spec.density_hint, bool) or not isinstance(spec.density_hint, (int, float)):
            raise ValueError(f"density_hint must be finite positive float, got {spec.density_hint!r}")
        if not math.isfinite(spec.density_hint) or spec.density_hint <= 0.0:
            raise ValueError(f"density_hint must be finite and > 0, got {spec.density_hint!r}")
        return float(spec.density_hint), 0

    payload = blind_body.strip() or spec.body.strip() or spec.name.strip()
    raw_bytes = payload.encode("utf-8", errors="replace")
    if not raw_bytes:
        return 1.0, 0

    ent = _shannon_entropy_bits(payload)
    z_raw = max(1, len(zlib.compress(raw_bytes, 9)) - 11)
    shannon_bits = max(1.0, ent * min(len(payload), 4096) * 0.25)
    branches = len(re.findall(r"\b(?:if|elif|for|while|try|except|match|case|switch|catch|return|yield|raise)\b", payload))
    ops = len(set(re.findall(r"(?:==|!=|<=|>=|<<|>>|\*\*|&&|\|\||[+\-*/%^&|~<>])", payload)))
    rho = max(1.0, (z_raw * 6.0 + shannon_bits) * (1.0 + 0.06 * min(branches, 40) + 0.04 * ops))
    return float(rho), branches


def _target_density_field(
    rho: float,
    thresholds: Sequence[float] | None,
    *,
    rho_base: float = 1.0,
    octave_ratio: float = _DEFAULT_OCTAVE_RATIO,
) -> int:
    if thresholds is not None:
        field = 0
        for t in thresholds:
            if rho > t:
                field += 1
            else:
                break
        return min(field, MAX_DENSITY_FIELD)
    # Overflow-safe log subtraction across the entire positive finite IEEE-754 range [1e-308, 1e308].
    # Exact powers of octave_ratio (within 1e-12) land cleanly in the new octave.
    base = max(rho_base, 1e-308)
    val = max(rho, base)
    log_diff = math.log(val) - math.log(base)
    if log_diff <= 0.0:
        return 0
    octave_pos = log_diff / math.log(octave_ratio)
    field = int(math.floor(octave_pos + 1e-12))
    return min(max(0, field), MAX_DENSITY_FIELD)


def _tarjan_scc(nodes: Sequence[str], adj: Mapping[str, Sequence[str]]) -> list[list[str]]:
    """Iterative Tarjan's strongly connected components algorithm in reverse-topological order
    (sinks / leaves first, callers later)."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs: list[list[str]] = []

    for start in nodes:
        if start in indices:
            continue
        call_stack: list[tuple[str, int, list[str]]] = []
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        stack.append(start)
        on_stack.add(start)
        call_stack.append((start, 0, list(adj.get(start, ()))))

        while call_stack:
            v, idx, nbrs = call_stack[-1]
            if idx < len(nbrs):
                call_stack[-1] = (v, idx + 1, nbrs)
                w = nbrs[idx]
                if w not in indices:
                    indices[w] = lowlink[w] = index_counter
                    index_counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0, list(adj.get(w, ()))))
                elif w in on_stack:
                    if indices[w] < lowlink[v]:
                        lowlink[v] = indices[w]
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[v] < lowlink[parent]:
                        lowlink[parent] = lowlink[v]
                if lowlink[v] == indices[v]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    comp.sort()
                    sccs.append(comp)
    return sccs


def _blind_fingerprint(spec: ConceptSpec) -> tuple[str, str]:
    """Return ``(blind_body, sha256_prefix)`` for operational equivalence deduplication.

    Alpha-normalizes parameters, locals, and the function's own name while preserving
    external call targets (``spec.external_calls``) so distinct external library calls
    like ``mylib.alpha(u)`` vs ``mylib.beta(u)`` never falsely merge into one prime.
    """
    body = spec.body.strip()
    if not body:
        canon = f"{spec.kind}:{spec.name.strip()}"
        digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]
        return canon, digest

    if spec.kind in ("function", "method", "async_function", "code"):
        from prism.blind_prime import alpha_normalize_source

        norm_path = spec.source_path or "module.py"
        try:
            norm = alpha_normalize_source(body, path=norm_path)
            blind = re.sub(r"\s+", " ", norm.blind_source).strip()
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            blind = re.sub(r"\s+", " ", body).strip()
    else:
        blind = re.sub(r"\s+", " ", body).strip()

    ext_sig = ",".join(sorted(set(spec.external_calls))) if spec.external_calls else ""
    digest = hashlib.sha256(f"{spec.kind}|{ext_sig}|{blind}".encode("utf-8")).hexdigest()[:16]
    return blind, digest


# ==================================================================== 6. Equation / Arbitrary Concept Extractor

_EQ_IGNORE_TOKENS: frozenset[str] = frozenset({
    "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
    "log", "ln", "log2", "log10", "exp", "sqrt", "cbrt", "abs", "min", "max",
    "sum", "prod", "mod", "floor", "ceil", "round", "sign", "pi", "inf",
})
_EQ_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
_EQ_FRAC_POWER_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\*\*|\^)\s*([0-9]+\.[0-9]+|-[0-9]+)\b")
_EQ_POWER_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\*\*|\^)\s*([0-9]+)\b(?!\.[0-9])")


def extract_equation_concepts(
    equations: Sequence[str],
) -> tuple[ConceptSpec, ...]:
    """Parse equations/expressions (e.g. ``'F = m * a'``, ``'E = m * c^2'``) or bare standalone
    concept names into ``ConceptSpec`` objects with exact integer multiplicities.

    Standalone RHS variables become Suspect Primes; LHS derived formulas become unlabeled
    composites whose prime exponents preserve exact positive integer powers (``c^2`` -> ``c``
    with multiplicity 2). Duplicate LHS definitions, zero/negative/fractional exponents, and
    exponents above ``MAX_EXPONENT`` raise ``ValueError`` (never silently truncated).
    """
    if isinstance(equations, (str, bytes, bytearray)):
        raise ValueError("equations must be a sequence of strings, not a bare str/bytes")

    lhs_defs: dict[str, tuple[str, tuple[str, ...]]] = {}
    ordered_lhs: list[str] = []
    standalone_atoms: list[str] = []
    seen_atoms: set[str] = set()

    for idx, raw in enumerate(equations):
        if not isinstance(raw, str):
            raise ValueError(f"equation[{idx}] must be str, got {type(raw).__name__}")
        line = raw.strip()
        if not line:
            continue
        if "=" in line:
            lhs_raw, rhs_raw = line.split("=", 1)
            lhs = lhs_raw.strip()
            rhs = rhs_raw.strip()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", lhs):
                raise ValueError(f"invalid equation LHS {lhs!r} in {raw!r}")
            if lhs in lhs_defs:
                raise ValueError(f"duplicate equation definition for {lhs!r}")
            bad_pow = _EQ_FRAC_POWER_RE.search(rhs)
            if bad_pow is not None:
                raise ValueError(
                    f"non-positive or fractional exponent {bad_pow.group(2)!r} on {bad_pow.group(1)!r} "
                    f"is not representable as a prime multiplicity in {raw!r}"
                )
            refs: list[str] = []

            def _expand_pow(m: re.Match[str]) -> str:
                ident = m.group(1)
                exp_s = m.group(2)
                if len(exp_s) > 6:
                    raise ValueError(f"exponent {exp_s} on {ident!r} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
                exp = int(exp_s)
                if exp < 1:
                    raise ValueError(f"exponent on {ident!r} must be >= 1, got {exp} in {raw!r}")
                if exp > MAX_EXPONENT:
                    raise ValueError(f"exponent {exp} on {ident!r} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
                if ident.lower() not in _EQ_IGNORE_TOKENS:
                    refs.extend([ident] * exp)
                return " "

            masked = _EQ_POWER_RE.sub(_expand_pow, rhs)
            for ident in _EQ_IDENT_RE.findall(masked):
                if ident.lower() not in _EQ_IGNORE_TOKENS:
                    refs.append(ident)
            ordered_lhs.append(lhs)
            lhs_defs[lhs] = (line, tuple(refs))
        else:
            name = line
            if name not in seen_atoms:
                seen_atoms.add(name)
                standalone_atoms.append(name)

    for lhs in ordered_lhs:
        _, refs = lhs_defs[lhs]
        for ref in refs:
            if ref not in lhs_defs and ref not in seen_atoms:
                seen_atoms.add(ref)
                standalone_atoms.append(ref)

    specs: list[ConceptSpec] = []
    for atom in standalone_atoms:
        specs.append(
            ConceptSpec(
                unit_id=atom,
                name=atom,
                body="",
                kind="atom",
                refs=(),
                address=f"atom:{atom}",
            )
        )
    for idx, lhs in enumerate(ordered_lhs):
        expr, refs = lhs_defs[lhs]
        specs.append(
            ConceptSpec(
                unit_id=lhs,
                name=lhs,
                body=expr,
                kind="equation",
                refs=refs,
                address=f"eq:{idx}",
            )
        )
    return tuple(specs)


# ==================================================================== 7. Periodic Prime Table Builder

def _allocate_prime(
    desired_field: int,
    used_primes: set[int],
    min_prime: int = 2,
) -> int:
    """Allocate the smallest unused prime ``P >= min_prime`` starting at ``desired_field``."""
    field = max(0, desired_field)
    floor_field = min_prime >> 8
    if field < floor_field:
        field = floor_field
    while field <= MAX_DENSITY_FIELD:
        for p in primes_in_field(field):
            if p >= min_prime and p not in used_primes:
                used_primes.add(p)
                return p
        field += 1
    raise ValueError(f"exhausted prime universe up to MAX_DENSITY_FIELD={MAX_DENSITY_FIELD}")


def _compose_floor_factors(
    direct_refs: Sequence[str],
    unit_floor_factors: Mapping[str, dict[int, int]],
    pure_prime_units: Mapping[str, int],
    *,
    algebraic_multiply: bool = False,
) -> tuple[dict[int, int], tuple[int, ...]]:
    """Compute exact base-prime (floor) factors for a composite unit.

    - For ``algebraic_multiply=True`` (equations like ``E = a^2; F = E^2``): exact algebraic
      multiplication of direct reference multiplicities, raising ``ValueError`` if any
      exponent exceeds ``MAX_EXPONENT`` (zero silent truncation!).
    - For ``algebraic_multiply=False`` (code call graphs): combines composite children via
      idempotent ``lcm`` (preventing $2^N$ blowup on diamond DAGs while preserving every
      reachable atom, including dependencies of called cyclic SCCs!) plus direct prime calls.
    """
    chiral_seen: set[int] = set()
    chiral_order: list[int] = []

    def _record_chiral(p: int) -> None:
        if p not in chiral_seen:
            chiral_seen.add(p)
            chiral_order.append(p)

    if algebraic_multiply:
        acc: dict[int, int] = {}
        ref_counts = Counter(direct_refs)
        # Preserve first-appearance chiral order across direct_refs
        seen_ref: set[str] = set()
        for ref in direct_refs:
            if ref in seen_ref:
                continue
            seen_ref.add(ref)
            mult = ref_counts[ref]
            if ref in pure_prime_units:
                p = pure_prime_units[ref]
                nxt = acc.get(p, 0) + mult
                if nxt > MAX_EXPONENT:
                    raise ValueError(f"exponent {nxt} for prime {p} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
                acc[p] = nxt
                _record_chiral(p)
            elif ref in unit_floor_factors:
                for p, exp in sorted(unit_floor_factors[ref].items()):
                    nxt = acc.get(p, 0) + exp * mult
                    if nxt > MAX_EXPONENT:
                        raise ValueError(f"exponent {nxt} for prime {p} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
                    acc[p] = nxt
                    _record_chiral(p)
        return acc, tuple(chiral_order)

    direct_prime_counts: Counter[int] = Counter()
    lcm_composite_factors: dict[int, int] = {}
    for ref in direct_refs:
        if ref in pure_prime_units:
            p = pure_prime_units[ref]
            direct_prime_counts[p] += 1
            _record_chiral(p)
        elif ref in unit_floor_factors:
            sub = unit_floor_factors[ref]
            for p, exp in sorted(sub.items()):
                if exp > lcm_composite_factors.get(p, 0):
                    lcm_composite_factors[p] = exp
                _record_chiral(p)

    combined: dict[int, int] = dict(lcm_composite_factors)
    for p, cnt in direct_prime_counts.items():
        nxt = combined.get(p, 0) + cnt
        if nxt > MAX_EXPONENT:
            raise ValueError(f"exponent {nxt} for prime {p} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
        combined[p] = nxt
    return combined, tuple(chiral_order)


def _factor_out_condensations(
    floor_fac: Mapping[int, int],
    cond_entries: Sequence[tuple[int, dict[int, int]]],
) -> dict[int, int]:
    """Greedily factor out condensed hub primes by **exact multiset subtraction**.

    Invariant: ``expand_to_floor(result) == floor_fac`` strictly (guarantees ``auto_condense=True``
    and ``auto_condense=False`` always produce identical floor semantics even on diamond DAGs!).
    """
    rem = dict(floor_fac)
    # Largest hubs first (by distinct prime count, then total multiplicity, then descending prime)
    for p_cond, hub_floor in cond_entries:
        if all(rem.get(p, 0) >= e for p, e in hub_floor.items()):
            copies = min(rem[p] // e for p, e in hub_floor.items())
            if copies > 0:
                for p, e in hub_floor.items():
                    left = rem[p] - copies * e
                    if left == 0:
                        del rem[p]
                    else:
                        rem[p] = left
                rem[p_cond] = rem.get(p_cond, 0) + copies
    return rem


def build_periodic_prime_table(
    concepts: Sequence[ConceptSpec],
    *,
    density_mode: str = "jump",
    density_thresholds: Sequence[float] | None = None,
    auto_condense: bool = True,
    raw_source_bytes: int = 0,
    raw_source_tokens: int = 0,
    unreadable_paths: Sequence[str] = (),
) -> PrimePeriodicTable:
    """Classify standalone concepts into density-ordered Suspect Primes mapped to the IUPAC
    Periodic Table, and compress all composites into unlabeled prime products & formulas.

    Parameters
    ----------
    concepts:
        Sequence of ``ConceptSpec`` units (equations, functions, modules, places, etc.).
    density_mode:
        - ``"jump"`` (default): assign each Suspect Prime to its density shell ``D`` by
          log-octave operational mass relative to the corpus's atomic baseline (or explicit
          ``density_thresholds``), jumping straight to ``D=1``/``D=2`` for dense kernels
          and spilling to ``D+1`` on field overflow.
        - ``"pack"``: pack lightest-to-heaviest strictly from ``D=0`` (``2..251``, ``H..Xe``)
          upward for maximum single-byte compression before overflowing to ``D=1``.
    auto_condense:
        When ``True`` (default), heavily reused composite hubs (external in-degree >= 2 and
        >= 4 prime factors) automatically jump UP to a higher density field as unlabeled
        algebraic condensations (``P_heavy = formula``), factored out strictly by exact
        multiset subtraction so floor semantics are 100% identical to ``auto_condense=False``.
    """
    if density_mode not in ("jump", "pack"):
        raise ValueError(f"density_mode must be 'jump' or 'pack', got {density_mode!r}")
    if len(concepts) > _MAX_CONCEPTS:
        raise ValueError(f"concept count {len(concepts)} exceeds cap ({_MAX_CONCEPTS})")

    thresholds: tuple[float, ...] | None = None
    if density_thresholds is not None:
        thresholds = tuple(float(t) for t in density_thresholds)
        if any(not math.isfinite(t) or t <= 0.0 for t in thresholds):
            raise ValueError("density_thresholds must contain finite positive floats")
        if list(thresholds) != sorted(thresholds):
            raise ValueError("density_thresholds must be sorted non-decreasing")

    unit_map: dict[str, ConceptSpec] = {}
    ordered_ids: list[str] = []
    for spec in concepts:
        if not isinstance(spec, ConceptSpec):
            raise ValueError(f"expected ConceptSpec, got {type(spec).__name__}")
        if not spec.unit_id:
            raise ValueError("ConceptSpec.unit_id must be non-empty")
        if spec.unit_id not in unit_map:
            unit_map[spec.unit_id] = spec
            ordered_ids.append(spec.unit_id)

    if not ordered_ids:
        empty_bench = benchmark_prime_compression(
            concepts=(),
            primes=(),
            composites=(),
            condensations=(),
            standalone_unit_count=0,
            raw_source_bytes=raw_source_bytes,
            raw_source_tokens=raw_source_tokens,
        )
        return PrimePeriodicTable(
            density_mode=density_mode,
            primes=(),
            composites=(),
            benchmark=empty_bench,
            unreadable_paths=tuple(unreadable_paths),
        )

    internal_refs: dict[str, tuple[str, ...]] = {}
    unique_adj: dict[str, tuple[str, ...]] = {}
    for uid in ordered_ids:
        refs = tuple(r for r in unit_map[uid].refs if r in unit_map and r != uid)
        internal_refs[uid] = refs
        seen_r: set[str] = set()
        uniq: list[str] = []
        for r in refs:
            if r not in seen_r:
                seen_r.add(r)
                uniq.append(r)
        unique_adj[uid] = tuple(uniq)

    sccs = _tarjan_scc(ordered_ids, unique_adj)
    node_to_scc: dict[str, int] = {}
    for scc_idx, comp in enumerate(sccs):
        for uid in comp:
            node_to_scc[uid] = scc_idx

    # Count external in-degree per SCC (strictly ignoring intra-SCC cyclic edges!)
    scc_ext_in_degree: Counter[int] = Counter()
    for uid in ordered_ids:
        src_scc = node_to_scc[uid]
        seen_dst_scc: set[int] = set()
        for r in unique_adj[uid]:
            dst_scc = node_to_scc[r]
            if dst_scc != src_scc and dst_scc not in seen_dst_scc:
                seen_dst_scc.add(dst_scc)
                scc_ext_in_degree[dst_scc] += 1

    blind_bodies: dict[str, str] = {}
    blind_hashes: dict[str, str] = {}
    densities: dict[str, float] = {}
    branches_map: dict[str, int] = {}
    for uid in ordered_ids:
        bb, bh = _blind_fingerprint(unit_map[uid])
        rho, br = _compute_concept_density(unit_map[uid], bb)
        blind_bodies[uid] = bb
        blind_hashes[uid] = bh
        densities[uid] = rho
        branches_map[uid] = br

    prime_groups: dict[str, dict[str, Any]] = {}
    uid_to_prime_group: dict[str, str] = {}
    scc_external_refs: dict[int, tuple[str, ...]] = {}
    standalone_unit_count = 0

    for scc_idx, comp in enumerate(sccs):
        comp_set = set(comp)
        ext_refs: list[str] = []
        for uid in comp:
            for r in internal_refs[uid]:
                if r not in comp_set:
                    ext_refs.append(r)
        scc_external_refs[scc_idx] = tuple(ext_refs)

        if len(comp) == 1 and not ext_refs:
            uid = comp[0]
            spec = unit_map[uid]
            standalone_unit_count += 1
            bh = blind_hashes[uid]
            rho = densities[uid]
            br = branches_map[uid]
            gkey = f"leaf:{bh}"
            uid_to_prime_group[uid] = gkey
            if gkey not in prime_groups:
                prime_groups[gkey] = {
                    "rho": rho,
                    "branches": br,
                    "status": "suspect_prime",
                    "canonical_name": spec.name,
                    "kind": spec.kind,
                    "blind_hash": bh,
                    "aliases": [spec.name],
                    "addresses": [spec.address or spec.unit_id],
                    "member_uids": [uid],
                }
            else:
                grp = prime_groups[gkey]
                grp["rho"] = min(grp["rho"], rho)
                grp["branches"] = min(grp["branches"], br)
                if spec.name not in grp["aliases"]:
                    grp["aliases"].append(spec.name)
                addr = spec.address or spec.unit_id
                if addr not in grp["addresses"]:
                    grp["addresses"].append(addr)
                grp["member_uids"].append(uid)
                grp["canonical_name"] = min(grp["aliases"], key=lambda s: (len(s), s))
        elif len(comp) > 1:
            if not ext_refs:
                standalone_unit_count += len(comp)
            total_rho = math.fsum(densities[u] for u in comp)
            names = sorted(unit_map[u].name for u in comp)
            canon = "+".join(names[:3]) + (f"+{len(names) - 3}" if len(names) > 3 else "")
            cycle_hash = hashlib.sha256("|".join(sorted(blind_hashes[u] for u in comp)).encode("utf-8")).hexdigest()[:16]
            gkey = f"scc:{scc_idx}:{cycle_hash}"
            for u in comp:
                uid_to_prime_group[u] = gkey
            prime_groups[gkey] = {
                "rho": total_rho,
                "branches": sum(branches_map[u] for u in comp),
                "status": "scc_nucleus",
                "canonical_name": canon,
                "kind": "scc_cycle",
                "blind_hash": cycle_hash,
                "aliases": names,
                "addresses": [unit_map[u].address or u for u in comp],
                "member_uids": list(comp),
            }

    sorted_groups = sorted(
        prime_groups.items(),
        key=lambda kv: (kv[1]["rho"], kv[1]["blind_hash"], kv[1]["canonical_name"]),
    )
    rho_base = sorted_groups[0][1]["rho"] if sorted_groups else 1.0

    used_primes: set[int] = set()
    gkey_to_prime: dict[str, int] = {}
    suspect_primes: list[SuspectPrime] = []
    last_prime = 1

    for gkey, grp in sorted_groups:
        rho = float(grp["rho"])
        desired_field = (
            0
            if density_mode == "pack"
            else _target_density_field(rho, thresholds, rho_base=rho_base)
        )
        p = _allocate_prime(desired_field, used_primes, min_prime=last_prime + 1)
        last_prime = p
        gkey_to_prime[gkey] = p
        d, slot = prime_to_field_slot(p)
        el = prime_to_element(p)
        status = grp["status"]
        if status == "suspect_prime" and d >= 2 and grp["branches"] >= 8:
            status = "fission_candidate"
        suspect_primes.append(
            SuspectPrime(
                prime=p,
                field=d,
                slot=slot,
                density_addr=format_density_addr(p),
                atomic_number=el.atomic_number,
                element_symbol=el.symbol,
                element_name=el.name,
                period=el.period,
                family=el.family,
                density=rho,
                molar_mass_bits=math.log2(p),
                status=status,
                canonical_name=grp["canonical_name"],
                kind=grp["kind"],
                blind_hash=grp["blind_hash"],
                aliases=tuple(sorted(grp["aliases"])),
                addresses=tuple(grp["addresses"]),
            )
        )

    # IMPORTANT: Only pure standalone units (leaves & cyclic SCCs with ZERO external refs!)
    # belong in pure_prime_units. Cyclic SCCs that ALSO call external refs are composites whose
    # full floor factorization {nuc_p: 1, ...ext_factors} lives in unit_floor_factors so their
    # callers ALWAYS inherit every reachable external atom!
    pure_prime_units: dict[str, int] = {}
    scc_nucleus_prime: dict[int, int] = {}
    for scc_idx, comp in enumerate(sccs):
        ext_refs = scc_external_refs[scc_idx]
        if len(comp) == 1 and not ext_refs:
            uid = comp[0]
            pure_prime_units[uid] = gkey_to_prime[uid_to_prime_group[uid]]
        elif len(comp) > 1:
            nuc_p = gkey_to_prime[uid_to_prime_group[comp[0]]]
            scc_nucleus_prime[scc_idx] = nuc_p
            if not ext_refs:
                for u in comp:
                    pure_prime_units[u] = nuc_p

    # Pass 1: Compute EXACT floor factors for every unit in reverse-topological SCC order
    # (strictly independent of auto_condense!).
    unit_floor_factors: dict[str, dict[int, int]] = {
        uid: {p: 1} for uid, p in pure_prime_units.items()
    }
    composite_records: list[tuple[int, str, dict[int, int], tuple[int, ...]]] = []

    for scc_idx, comp in enumerate(sccs):
        ext_refs = scc_external_refs[scc_idx]
        if not ext_refs:
            continue
        if len(comp) > 1:
            nuc_p = scc_nucleus_prime[scc_idx]
            alg = all(unit_map[u].kind == "equation" for u in comp)
            ext_fac, chiral_ext = _compose_floor_factors(
                ext_refs, unit_floor_factors, pure_prime_units, algebraic_multiply=alg
            )
            fac = dict(ext_fac)
            nxt = fac.get(nuc_p, 0) + 1
            if nxt > MAX_EXPONENT:
                raise ValueError(f"exponent {nxt} for prime {nuc_p} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
            fac[nuc_p] = nxt
            chiral = (nuc_p,) + tuple(p for p in chiral_ext if p != nuc_p)
            for u in comp:
                unit_floor_factors[u] = fac
            addr = unit_map[comp[0]].address or f"@C{len(composite_records)}"
            composite_records.append((scc_idx, addr, fac, chiral))
            continue

        uid = comp[0]
        spec = unit_map[uid]
        alg = spec.kind == "equation"
        fac, chiral = _compose_floor_factors(
            internal_refs[uid], unit_floor_factors, pure_prime_units, algebraic_multiply=alg
        )
        unit_floor_factors[uid] = fac
        addr = spec.address or f"@C{len(composite_records)}"
        composite_records.append((scc_idx, addr, fac, chiral))

    # Pass 2: Optional unlabeled higher-density auto-condensation via EXACT multiset subtraction!
    # Every promoted hub's floor factors are factored out cleanly so:
    #   expand_to_floor(auto_condense=True, c) == expand_to_floor(auto_condense=False, c)
    # holds identically for EVERY composite!
    condensations_list: list[tuple[int, tuple[tuple[int, int], ...]]] = []
    cond_entries_floor: list[tuple[int, dict[int, int]]] = []  # (p_cond, exact_floor_dict)
    cond_by_floor: dict[tuple[tuple[int, int], ...], int] = {}
    cond_depth: dict[int, int] = {}

    if auto_condense:
        for scc_idx, _addr, floor_fac, _chiral in composite_records:
            if scc_ext_in_degree[scc_idx] < 2 or len(floor_fac) < 4:
                continue
            floor_key = tuple(sorted(floor_fac.items()))
            if floor_key in cond_by_floor:
                continue
            # Express this hub using any already-promoted smaller hubs first (exact subtraction!)
            ordered_hubs = sorted(
                cond_entries_floor,
                key=lambda kv: (-len(kv[1]), -sum(kv[1].values()), -kv[0]),
            )
            compressed_def = _factor_out_condensations(floor_fac, ordered_hubs)
            if len(compressed_def) < 2 and sum(compressed_def.values()) < 2:
                continue
            depth = max((cond_depth.get(p, 0) for p in compressed_def), default=0) + 1
            if depth > _MAX_AUTO_CONDENSE_DEPTH:
                continue
            dest_field = max((p >> 8) for p in compressed_def) + 1
            if dest_field > MAX_DENSITY_FIELD:
                continue
            p_cond = _allocate_prime(dest_field, used_primes, min_prime=(dest_field << 8))
            norm_def = _normalize_factors(compressed_def, enforce_cap=True)
            condensations_list.append((p_cond, norm_def))
            cond_entries_floor.append((p_cond, dict(floor_fac)))
            cond_by_floor[floor_key] = p_cond
            cond_depth[p_cond] = depth

    ordered_hubs_final = sorted(
        cond_entries_floor,
        key=lambda kv: (-len(kv[1]), -sum(kv[1].values()), -kv[0]),
    )

    composites: list[CompositeMolecule] = []
    for idx, (_scc_idx, addr, floor_fac, chiral) in enumerate(composite_records):
        rep_fac = _factor_out_condensations(floor_fac, ordered_hubs_final) if ordered_hubs_final else floor_fac
        norm = _normalize_factors(rep_fac, enforce_cap=True)
        m_int = factors_to_int(norm)
        composites.append(
            CompositeMolecule(
                slot_index=idx,
                address=addr,
                factors=norm,
                molecule_int=m_int,
                formula=encode_periodic_formula(norm),
                molar_mass_bits=molar_mass_bits(norm),
                max_field=max((p >> 8) for p, _ in norm) if norm else 0,
                fits_uint64=(m_int is not None and m_int < _UINT64_LIMIT),
                chiral_order=chiral,
            )
        )

    primes_tuple = tuple(suspect_primes)
    composites_tuple = tuple(composites)
    condensations_tuple = tuple(sorted(condensations_list, key=lambda kv: kv[0]))
    bench = benchmark_prime_compression(
        concepts=tuple(unit_map[uid] for uid in ordered_ids),
        primes=primes_tuple,
        composites=composites_tuple,
        condensations=condensations_tuple,
        fissions=(),
        standalone_unit_count=standalone_unit_count,
        dedup_collapsed_count=max(
            0, sum(len(g["member_uids"]) - 1 for k, g in prime_groups.items() if k.startswith("leaf:"))
        ),
        expected_floors=tuple(dict(rec[2]) for rec in composite_records),
        raw_source_bytes=raw_source_bytes,
        raw_source_tokens=raw_source_tokens,
    )
    return PrimePeriodicTable(
        density_mode=density_mode,
        primes=primes_tuple,
        composites=composites_tuple,
        condensations=condensations_tuple,
        fissions=(),
        benchmark=bench,
        unreadable_paths=tuple(unreadable_paths),
    )


# ==================================================================== 8. Renormalization (Condense UP / Fission DOWN) & Floor Algebra

def _to_factor_dict(
    factors_or_int: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    *,
    known_primes: Sequence[int] | None = None,
) -> dict[int, int]:
    if isinstance(factors_or_int, int) and not isinstance(factors_or_int, bool):
        return dict(factorize_molecule(factors_or_int, known_primes=known_primes))
    return dict(_normalize_factors(factors_or_int, enforce_cap=False))


def _all_known_primes(table: PrimePeriodicTable) -> list[int]:
    return sorted(
        {sp.prime for sp in table.primes}
        | {p for p, _ in table.condensations}
        | {p for p, _ in table.fissions}
    )


def _build_rule_map(table: PrimePeriodicTable) -> dict[int, tuple[tuple[int, int], ...]]:
    rules: dict[int, tuple[tuple[int, int], ...]] = {}
    for p, facs in table.condensations:
        rules[p] = facs
    for p, facs in table.fissions:
        rules[p] = facs
    return rules


def _reachable_primes(table: PrimePeriodicTable, start_p: int) -> set[int]:
    """Iteratively collect ALL intermediate and leaf primes reachable from ``start_p`` in
    ``table.condensations`` and ``table.fissions``."""
    rules = _build_rule_map(table)
    visited: set[int] = set()
    stack: list[int] = [start_p]
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        for sub_p, _ in rules.get(cur, ()):
            if sub_p not in visited:
                stack.append(sub_p)
    return visited


def expand_to_floor(
    table: PrimePeriodicTable,
    factors_or_int: Mapping[int, int] | Sequence[tuple[int, int]] | int,
) -> dict[int, int]:
    """Iteratively expand any condensed (Field D >= 1) or fissioned prime down to the base prime
    floor (zero recursion limit risk even on >1,000 chained condensations; strict cycle guard)."""
    start = _to_factor_dict(factors_or_int, known_primes=_all_known_primes(table))
    rules = _build_rule_map(table)
    memo: dict[int, dict[int, int]] = {}

    def _compute_prime(root_p: int) -> dict[int, int]:
        if root_p in memo:
            return memo[root_p]
        # Iterative explicit post-order DFS with 3-color cycle detection (0=enter, 1=exit)
        state: dict[int, int] = {}  # 1 = visiting (on stack), 2 = done
        stack: list[tuple[int, bool]] = [(root_p, False)]
        while stack:
            p, exiting = stack.pop()
            if exiting:
                acc: dict[int, int] = {}
                for sub_p, sub_e in rules[p]:
                    for base_p, base_e in memo[sub_p].items():
                        acc[base_p] = acc.get(base_p, 0) + sub_e * base_e
                memo[p] = acc
                state[p] = 2
                continue
            if p in memo:
                continue
            if state.get(p) == 1:
                raise ValueError(f"cycle detected in prime renormalization rules at prime {p}")
            if p not in rules:
                memo[p] = {p: 1}
                state[p] = 2
                continue
            state[p] = 1
            stack.append((p, True))
            for sub_p, _ in rules[p]:
                if state.get(sub_p) == 1:
                    raise ValueError(f"cycle detected in prime renormalization rules at prime {sub_p}")
                if sub_p not in memo:
                    stack.append((sub_p, False))
        return memo[root_p]

    out: dict[int, int] = {}
    for p, e in start.items():
        expanded = _compute_prime(p)
        for base_p, base_e in expanded.items():
            out[base_p] = out.get(base_p, 0) + e * base_e
    return dict(sorted(out.items()))


def _rebuild_composite(
    comp: CompositeMolecule,
    new_factors: dict[int, int],
    *,
    new_chiral: tuple[int, ...] | None = None,
) -> CompositeMolecule:
    norm = _normalize_factors(new_factors, enforce_cap=True)
    m_int = factors_to_int(norm)
    return CompositeMolecule(
        slot_index=comp.slot_index,
        address=comp.address,
        factors=norm,
        molecule_int=m_int,
        formula=encode_periodic_formula(norm),
        molar_mass_bits=molar_mass_bits(norm),
        max_field=max((p >> 8) for p, _ in norm) if norm else 0,
        fits_uint64=(m_int is not None and m_int < _UINT64_LIMIT),
        chiral_order=comp.chiral_order if new_chiral is None else new_chiral,
    )


def _refresh_benchmark_after_transform(
    prev: CompressionBenchmark | None,
    primes: tuple[SuspectPrime, ...],
    composites: tuple[CompositeMolecule, ...],
    condensations: tuple[tuple[int, tuple[tuple[int, int], ...]], ...],
    fissions: tuple[tuple[int, tuple[tuple[int, int], ...]], ...],
) -> CompressionBenchmark | None:
    if prev is None:
        return None
    legend_text = "\n".join(f"{sp.element_symbol}={sp.density_addr}:{sp.canonical_name}" for sp in primes)
    cond_lines = [
        f"{prime_to_element(cp).symbol}={format_density_addr(cp)}:{encode_periodic_formula(cfacs)}"
        for cp, cfacs in condensations
    ]
    cond_text = "\n".join(cond_lines)
    comp_parts = [
        str(c.molecule_int) if (c.molecule_int is not None and len(str(c.molecule_int)) <= len(c.formula)) else c.formula
        for c in composites
    ]
    comp_text = " ".join(comp_parts)

    legend_bytes = len(legend_text.encode("utf-8"))
    legend_tokens = _est_tokens(legend_text)
    cond_bytes = len(cond_text.encode("utf-8"))
    cond_tokens = _est_tokens(cond_text)
    comp_bytes = len(comp_text.encode("utf-8"))
    comp_tokens = _est_tokens(comp_text)
    total_bytes = legend_bytes + cond_bytes + comp_bytes
    total_tokens = legend_tokens + cond_tokens + comp_tokens

    fits_u64 = sum(1 for c in composites if c.fits_uint64)
    u64_pct = (100.0 * fits_u64 / len(composites)) if composites else 100.0
    src_ratio = (prev.raw_source_tokens / total_tokens) if total_tokens > 0 else prev.source_compression_ratio
    graph_ratio = (prev.raw_graph_tokens / total_tokens) if total_tokens > 0 else prev.graph_compression_ratio
    byte_ratio = (prev.raw_graph_bytes / total_bytes) if total_bytes > 0 else prev.byte_compression_ratio

    field_counts = Counter(sp.field for sp in primes)
    prime_set = {sp.prime for sp in primes}
    for cp, _ in condensations:
        if cp not in prime_set:
            field_counts[cp >> 8] += 1

    roundtrip_ok = True
    for cp, cfacs in condensations:
        try:
            if parse_periodic_formula(encode_periodic_formula(cfacs)) != tuple(sorted(cfacs)):
                roundtrip_ok = False
        except ValueError:
            roundtrip_ok = False
    for c in composites:
        try:
            if parse_periodic_formula(c.formula) != c.factors:
                roundtrip_ok = False
        except ValueError:
            roundtrip_ok = False

    return CompressionBenchmark(
        total_units=prev.total_units,
        standalone_unit_count=prev.standalone_unit_count,
        prime_count=len(primes),
        dedup_collapsed_count=prev.dedup_collapsed_count,
        composite_count=len(composites),
        unlabeled_composite_pct=prev.unlabeled_composite_pct,
        raw_source_bytes=prev.raw_source_bytes,
        raw_source_tokens=prev.raw_source_tokens,
        raw_graph_bytes=prev.raw_graph_bytes,
        raw_graph_tokens=prev.raw_graph_tokens,
        prime_legend_bytes=legend_bytes,
        prime_legend_tokens=legend_tokens,
        condensation_bytes=cond_bytes,
        condensation_tokens=cond_tokens,
        composite_stream_bytes=comp_bytes,
        composite_stream_tokens=comp_tokens,
        compressed_total_bytes=total_bytes,
        compressed_total_tokens=total_tokens,
        source_compression_ratio=src_ratio,
        graph_compression_ratio=graph_ratio,
        byte_compression_ratio=byte_ratio,
        uint64_fit_pct=u64_pct,
        field_histogram=tuple(sorted(field_counts.items())),
        roundtrip_verified=roundtrip_ok,
    )


def condense_molecule(
    table: PrimePeriodicTable,
    factors_or_int: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    *,
    canonical_name: str = "",
    target_field: int | None = None,
) -> tuple[PrimePeriodicTable, int]:
    """Jump UP in density: promote a multi-atom Field-``k`` molecule into a single heavy prime
    ``P_new`` in density field ``>= k + 1``, rewriting all composites that contain it!"""
    target_fac = _to_factor_dict(factors_or_int, known_primes=_all_known_primes(table))
    total_atoms = sum(target_fac.values())
    if total_atoms < 2:
        raise ValueError("condense_molecule requires a composite with at least 2 prime factors (counting multiplicity)")

    norm_target = _normalize_factors(target_fac, enforce_cap=True)
    max_src_field = max((p >> 8) for p, _ in norm_target)
    min_dest_field = max_src_field + 1
    if target_field is not None:
        tf = _require_int(target_field, "target_field")
        if tf < min_dest_field or tf > MAX_DENSITY_FIELD:
            raise ValueError(
                f"target_field must be in [{min_dest_field}, {MAX_DENSITY_FIELD}] "
                f"(strictly above source max field {max_src_field}), got {tf}"
            )
        dest_field = tf
    else:
        dest_field = min_dest_field

    used = set(_all_known_primes(table))
    p_new = _allocate_prime(dest_field, used, min_prime=(dest_field << 8))
    d, slot = prime_to_field_slot(p_new)
    el = prime_to_element(p_new)

    pmap = table.prime_map
    combined_rho = math.fsum(
        e * (pmap[p].density if p in pmap else math.log2(p) * 16.0)
        for p, e in norm_target
    )
    formula = encode_periodic_formula(norm_target)
    name = canonical_name.strip() or f"condensed:{formula}"
    bhash = hashlib.sha256(f"condense:{formula}".encode("utf-8")).hexdigest()[:16]

    new_sp = SuspectPrime(
        prime=p_new,
        field=d,
        slot=slot,
        density_addr=format_density_addr(p_new),
        atomic_number=el.atomic_number,
        element_symbol=el.symbol,
        element_name=el.name,
        period=el.period,
        family=el.family,
        density=combined_rho,
        molar_mass_bits=math.log2(p_new),
        status="condensed",
        canonical_name=name,
        kind="condensed_cluster",
        blind_hash=bhash,
        aliases=(name,),
        addresses=(f"condense:{format_density_addr(p_new)}",),
    )

    new_composites: list[CompositeMolecule] = []
    for comp in table.composites:
        cdict = dict(comp.factors)
        if all(cdict.get(p, 0) >= e for p, e in norm_target):
            copies = min(cdict[p] // e for p, e in norm_target)
            for p, e in norm_target:
                rem = cdict[p] - copies * e
                if rem == 0:
                    del cdict[p]
                else:
                    cdict[p] = rem
            nxt_e = cdict.get(p_new, 0) + copies
            if nxt_e > MAX_EXPONENT:
                raise ValueError(f"condensed exponent {nxt_e} exceeds MAX_EXPONENT ({MAX_EXPONENT})")
            cdict[p_new] = nxt_e
            target_set = {p for p, _ in norm_target}
            new_chiral: list[int] = []
            inserted = False
            for cp in comp.chiral_order:
                if cp in target_set:
                    if not inserted:
                        new_chiral.append(p_new)
                        inserted = True
                    if cp in cdict:
                        new_chiral.append(cp)
                else:
                    new_chiral.append(cp)
            if not inserted:
                new_chiral.append(p_new)
            new_composites.append(_rebuild_composite(comp, cdict, new_chiral=tuple(new_chiral)))
        else:
            new_composites.append(comp)

    new_primes = tuple(sorted(table.primes + (new_sp,), key=lambda sp: sp.prime))
    new_condensations = tuple(sorted(table.condensations + ((p_new, norm_target),), key=lambda kv: kv[0]))
    new_comp_t = tuple(new_composites)
    refreshed_bench = _refresh_benchmark_after_transform(
        table.benchmark, new_primes, new_comp_t, new_condensations, table.fissions
    )
    return (
        PrimePeriodicTable(
            density_mode=table.density_mode,
            primes=new_primes,
            composites=new_comp_t,
            condensations=new_condensations,
            fissions=table.fissions,
            benchmark=refreshed_bench,
            unreadable_paths=table.unreadable_paths,
        ),
        p_new,
    )


def fission_prime(
    table: PrimePeriodicTable,
    prime_id: int,
    sub_factors: Mapping[int, int] | Sequence[tuple[int, int]],
    *,
    sub_names: Mapping[int, str] | None = None,
) -> PrimePeriodicTable:
    """Jump DOWN (Nuclear Fission): split a Suspect Prime ``prime_id`` into sub-primes
    ``sub_factors``, retiring ``prime_id`` into ``fissions`` and algebraically rewriting
    every composite and condensation cleanly: ``M' = (M / p^k) * (prod q_i^e_i)^k``.

    Strictly rejects cycles through intermediate condensed primes, resurrection of already-retired
    fission primes, collision with unlabeled condensed primes, and silent exponent truncation.
    """
    pid = _require_int(prime_id, "prime_id")
    pmap = table.prime_map
    if pid not in pmap:
        raise ValueError(f"prime {pid} is not an active Suspect Prime in this table")
    norm_sub = _normalize_factors(sub_factors, enforce_cap=True)
    if sum(e for _, e in norm_sub) < 2:
        raise ValueError("fission_prime requires at least 2 sub-prime factors (counting multiplicity)")

    retired_set = {p for p, _ in table.fissions}
    unlabeled_cond_set = {p for p, _ in table.condensations} - set(pmap.keys())

    for q, _ in norm_sub:
        if q == pid:
            raise ValueError(f"fission_prime cannot reference retired prime {pid} in its own daughters")
        if q in retired_set:
            raise ValueError(f"fission_prime cannot resurrect already-retired prime {q}")
        if q in unlabeled_cond_set:
            raise ValueError(f"fission_prime cannot collide with condensed prime {q}")
        # Full intermediate + leaf reachability cycle guard!
        if pid in _reachable_primes(table, q):
            raise ValueError(f"fission_prime cycle: daughter prime {q} reaches {pid} through existing rules")

    parent_sp = pmap[pid]
    total_sub_exp = sum(e for _, e in norm_sub)
    daughter_rho = max(1.0, parent_sp.density / total_sub_exp)

    active_primes: dict[int, SuspectPrime] = {p: sp for p, sp in pmap.items() if p != pid}
    for q, _ in norm_sub:
        if q not in active_primes:
            d, slot = prime_to_field_slot(q)
            el = prime_to_element(q)
            cname = (sub_names or {}).get(q) or f"{parent_sp.canonical_name}:sub_{el.symbol}"
            bhash = hashlib.sha256(f"fission:{pid}->{q}:{cname}".encode("utf-8")).hexdigest()[:16]
            active_primes[q] = SuspectPrime(
                prime=q,
                field=d,
                slot=slot,
                density_addr=format_density_addr(q),
                atomic_number=el.atomic_number,
                element_symbol=el.symbol,
                element_name=el.name,
                period=el.period,
                family=el.family,
                density=daughter_rho,
                molar_mass_bits=math.log2(q),
                status="suspect_prime",
                canonical_name=cname,
                kind=parent_sp.kind,
                blind_hash=bhash,
                aliases=(cname,),
                addresses=parent_sp.addresses,
            )

    def _rewrite_dict_exact(d_in: dict[int, int]) -> dict[int, int]:
        if pid not in d_in:
            return d_in
        k = d_in[pid]
        d_out = {p: e for p, e in d_in.items() if p != pid}
        for q, qe in norm_sub:
            nxt = d_out.get(q, 0) + k * qe
            if nxt > MAX_EXPONENT:
                raise ValueError(
                    f"fission rewrite exponent {nxt} for prime {q} exceeds MAX_EXPONENT ({MAX_EXPONENT})"
                )
            d_out[q] = nxt
        return d_out

    new_composites: list[CompositeMolecule] = []
    for comp in table.composites:
        cdict = dict(comp.factors)
        if pid in cdict:
            rewritten = _rewrite_dict_exact(cdict)
            new_chiral: list[int] = []
            seen_ch: set[int] = set()
            for cp in comp.chiral_order:
                if cp == pid:
                    for q, _ in norm_sub:
                        if q not in seen_ch:
                            seen_ch.add(q)
                            new_chiral.append(q)
                elif cp not in seen_ch:
                    seen_ch.add(cp)
                    new_chiral.append(cp)
            new_composites.append(_rebuild_composite(comp, rewritten, new_chiral=tuple(new_chiral)))
        else:
            new_composites.append(comp)

    new_condensations: list[tuple[int, tuple[tuple[int, int], ...]]] = []
    for cp, cfacs in table.condensations:
        if cp == pid:
            continue
        cdict = dict(cfacs)
        if pid in cdict:
            cdict = _rewrite_dict_exact(cdict)
        new_condensations.append((cp, _normalize_factors(cdict, enforce_cap=True)))

    new_primes = tuple(sorted(active_primes.values(), key=lambda sp: sp.prime))
    new_comp_t = tuple(new_composites)
    new_cond_t = tuple(sorted(new_condensations, key=lambda kv: kv[0]))
    new_fiss_t = tuple(sorted(table.fissions + ((pid, norm_sub),), key=lambda kv: kv[0]))
    refreshed_bench = _refresh_benchmark_after_transform(
        table.benchmark, new_primes, new_comp_t, new_cond_t, new_fiss_t
    )
    return PrimePeriodicTable(
        density_mode=table.density_mode,
        primes=new_primes,
        composites=new_comp_t,
        condensations=new_cond_t,
        fissions=new_fiss_t,
        benchmark=refreshed_bench,
        unreadable_paths=table.unreadable_paths,
    )


def molecule_gcd(
    table: PrimePeriodicTable,
    mol_a: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    mol_b: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    *,
    normalize_floor: bool = True,
) -> tuple[tuple[int, int], ...]:
    """Compute exact shared atomic core ``gcd(A, B)`` (floor-normalized across density jumps by default)."""
    known = _all_known_primes(table)
    fa = expand_to_floor(table, mol_a) if normalize_floor else _to_factor_dict(mol_a, known_primes=known)
    fb = expand_to_floor(table, mol_b) if normalize_floor else _to_factor_dict(mol_b, known_primes=known)
    shared = {p: min(fa[p], fb[p]) for p in fa.keys() & fb.keys()}
    return tuple(sorted(shared.items()))


def molecule_lcm(
    table: PrimePeriodicTable,
    mol_a: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    mol_b: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    *,
    normalize_floor: bool = True,
) -> tuple[tuple[int, int], ...]:
    """Compute exact union bonded context ``lcm(A, B)`` (floor-normalized across density jumps by default)."""
    known = _all_known_primes(table)
    fa = expand_to_floor(table, mol_a) if normalize_floor else _to_factor_dict(mol_a, known_primes=known)
    fb = expand_to_floor(table, mol_b) if normalize_floor else _to_factor_dict(mol_b, known_primes=known)
    union = {p: max(fa.get(p, 0), fb.get(p, 0)) for p in fa.keys() | fb.keys()}
    return tuple(sorted(union.items()))


def molecule_contains(
    table: PrimePeriodicTable,
    mol: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    target_prime_or_mol: Mapping[int, int] | Sequence[tuple[int, int]] | int,
    *,
    normalize_floor: bool = True,
) -> bool:
    """Exact divisibility test: does ``mol`` contain ``target_prime_or_mol`` (floor-normalized by default)?"""
    known = _all_known_primes(table)
    fm = expand_to_floor(table, mol) if normalize_floor else _to_factor_dict(mol, known_primes=known)
    ft = (
        expand_to_floor(table, target_prime_or_mol)
        if normalize_floor
        else _to_factor_dict(target_prime_or_mol, known_primes=known)
    )
    return all(fm.get(p, 0) >= e for p, e in ft.items())


# ==================================================================== 9. Compression Benchmark

def _est_tokens(text: str) -> int:
    if not text:
        return 0
    try:
        from prism.skeleton import estimate_tokens

        return int(estimate_tokens(text))
    except Exception:
        return max(1, (len(text) + 3) // 4)


def benchmark_prime_compression(
    concepts: Sequence[ConceptSpec],
    primes: Sequence[SuspectPrime],
    composites: Sequence[CompositeMolecule],
    *,
    condensations: Sequence[tuple[int, tuple[tuple[int, int], ...]]] = (),
    fissions: Sequence[tuple[int, tuple[tuple[int, int], ...]]] = (),
    standalone_unit_count: int | None = None,
    dedup_collapsed_count: int | None = None,
    expected_floors: Sequence[Mapping[int, int]] | None = None,
    raw_source_bytes: int = 0,
    raw_source_tokens: int = 0,
) -> CompressionBenchmark:
    """Measure honest apples-to-apples bytes & tokens of Raw Compact Labeled Graph vs.
    Prime-Compressed Periodic Table (where composites carry ZERO string labels) and verify
    full end-to-end text-to-floor lossless round-trip."""
    # 1. Compact labeled baseline: uses short names (never inflated full file paths on every edge!)
    uid_to_name = {c.unit_id: c.name for c in concepts}
    raw_graph_lines: list[str] = []
    for c in concepts:
        if c.refs:
            ref_names = ", ".join(uid_to_name.get(r, r) for r in c.refs)
            raw_graph_lines.append(f"{c.name}: {ref_names}")
        else:
            stripped_body = c.body.strip()
            if stripped_body:
                first_line = stripped_body.splitlines()[0][:120]
                raw_graph_lines.append(f"{c.name}: {first_line}")
            else:
                raw_graph_lines.append(c.name)
    raw_graph_text = "\n".join(raw_graph_lines)
    raw_graph_bytes = len(raw_graph_text.encode("utf-8"))
    raw_graph_tokens = _est_tokens(raw_graph_text)

    if raw_source_bytes <= 0:
        src_text = "\n".join(c.body or c.name for c in concepts)
        raw_source_bytes = len(src_text.encode("utf-8"))
        raw_source_tokens = _est_tokens(src_text)
    elif raw_source_tokens <= 0:
        raw_source_tokens = max(1, (raw_source_bytes + 3) // 4)

    # 2. Compressed representation: ONLY standalone Suspect Primes in legend; ZERO labels on composites!
    legend_text = "\n".join(f"{sp.element_symbol}={sp.density_addr}:{sp.canonical_name}" for sp in primes)

    # Include unlabeled algebraic condensation rules (Sym=D:L:formula) and verify full decode!
    roundtrip_ok = True
    decoded_cond_rules: dict[int, tuple[tuple[int, int], ...]] = {}
    cond_lines: list[str] = []
    for cp, cfacs in condensations:
        sym = prime_to_element(cp).symbol
        cform = encode_periodic_formula(cfacs)
        line = f"{sym}={format_density_addr(cp)}:{cform}"
        cond_lines.append(line)
        try:
            lhs_sym, rhs = line.split("=", 1)
            addr_s, form_s = rhs.rsplit(":", 1)
            p_dec = parse_density_addr(addr_s)
            if p_dec != cp or element_to_prime(lhs_sym) != cp:
                roundtrip_ok = False
            parsed_def = parse_periodic_formula(form_s)
            if parsed_def != tuple(sorted(cfacs)):
                roundtrip_ok = False
            decoded_cond_rules[p_dec] = parsed_def
        except ValueError:
            roundtrip_ok = False
    cond_text = "\n".join(cond_lines)

    # Build a temporary decoded table solely from serialized rules to verify true end-to-end floor roundtrip!
    decoded_table = PrimePeriodicTable(
        density_mode="jump",
        primes=tuple(primes),
        composites=(),
        condensations=tuple(sorted(decoded_cond_rules.items())),
        fissions=tuple(fissions),
    )

    comp_tokens_parts: list[str] = []
    fits_u64 = 0
    for idx, c in enumerate(composites):
        if c.fits_uint64:
            fits_u64 += 1
        try:
            parsed = parse_periodic_formula(c.formula)
            if parsed != c.factors:
                roundtrip_ok = False
            elif expected_floors is not None and idx < len(expected_floors):
                if expand_to_floor(decoded_table, parsed) != dict(sorted(expected_floors[idx].items())):
                    roundtrip_ok = False
        except ValueError:
            roundtrip_ok = False
        int_s = str(c.molecule_int) if c.molecule_int is not None else c.formula
        comp_tokens_parts.append(int_s if len(int_s) <= len(c.formula) else c.formula)

    comp_stream_text = " ".join(comp_tokens_parts)
    legend_bytes = len(legend_text.encode("utf-8"))
    legend_tokens = _est_tokens(legend_text)
    cond_bytes = len(cond_text.encode("utf-8"))
    cond_tokens = _est_tokens(cond_text)
    comp_bytes = len(comp_stream_text.encode("utf-8"))
    comp_tokens = _est_tokens(comp_stream_text)
    total_bytes = legend_bytes + cond_bytes + comp_bytes
    total_tokens = legend_tokens + cond_tokens + comp_tokens

    total_units = len(concepts)
    standalone_cnt = len(primes) if standalone_unit_count is None else standalone_unit_count
    dedup_collapsed = (
        max(0, standalone_cnt - len(primes))
        if dedup_collapsed_count is None
        else max(0, int(dedup_collapsed_count))
    )
    comp_cnt = len(composites)
    unlabeled_pct = min(100.0, (100.0 * comp_cnt / total_units)) if total_units > 0 else 0.0
    u64_pct = (100.0 * fits_u64 / comp_cnt) if comp_cnt > 0 else 100.0

    src_ratio = (raw_source_tokens / total_tokens) if total_tokens > 0 else (1.0 if raw_source_tokens == 0 else float(raw_source_tokens))
    graph_ratio = (raw_graph_tokens / total_tokens) if total_tokens > 0 else (1.0 if raw_graph_tokens == 0 else float(raw_graph_tokens))
    byte_ratio = (raw_graph_bytes / total_bytes) if total_bytes > 0 else (1.0 if raw_graph_bytes == 0 else float(raw_graph_bytes))

    field_counts = Counter(sp.field for sp in primes)
    prime_set = {sp.prime for sp in primes}
    for cp, _ in condensations:
        if cp not in prime_set:
            field_counts[cp >> 8] += 1
    return CompressionBenchmark(
        total_units=total_units,
        standalone_unit_count=standalone_cnt,
        prime_count=len(primes),
        dedup_collapsed_count=dedup_collapsed,
        composite_count=comp_cnt,
        unlabeled_composite_pct=unlabeled_pct,
        raw_source_bytes=raw_source_bytes,
        raw_source_tokens=raw_source_tokens,
        raw_graph_bytes=raw_graph_bytes,
        raw_graph_tokens=raw_graph_tokens,
        prime_legend_bytes=legend_bytes,
        prime_legend_tokens=legend_tokens,
        condensation_bytes=cond_bytes,
        condensation_tokens=cond_tokens,
        composite_stream_bytes=comp_bytes,
        composite_stream_tokens=comp_tokens,
        compressed_total_bytes=total_bytes,
        compressed_total_tokens=total_tokens,
        source_compression_ratio=src_ratio,
        graph_compression_ratio=graph_ratio,
        byte_compression_ratio=byte_ratio,
        uint64_fit_pct=u64_pct,
        field_histogram=tuple(sorted(field_counts.items())),
        roundtrip_verified=roundtrip_ok,
    )


# ==================================================================== 10. Source Code & Repo Analyzer

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", "__pycache__", "node_modules",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "target", ".eggs",
})


def _collect_local_bindings(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Collect parameter and locally bound names (excluding explicit ``global``/``nonlocal``,
    imports, nested defs/classes, and comprehension-scoped targets)."""
    locals_set: set[str] = set()
    globals_set: set[str] = set()
    args = fn_node.args
    for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs):
        locals_set.add(a.arg)
    if args.vararg is not None:
        locals_set.add(args.vararg.arg)
    if args.kwarg is not None:
        locals_set.add(args.kwarg.arg)

    stack = list(reversed(fn_node.body))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            locals_set.add(node.name)
            continue
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            continue
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            globals_set.update(node.names)
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            locals_set.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            locals_set.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return locals_set - globals_set


def _extract_python_units(path: str, source: str) -> tuple[list[dict[str, Any]], bool]:
    """Extract functions & methods + AST nodes for forward-scoped call/import resolution."""
    from prism.skeleton import _collect_py_block_imports

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return [], False

    lines = source.splitlines()
    top_imp_nodes = _collect_py_block_imports(tree.body)
    units: list[dict[str, Any]] = []

    stk: list[tuple[ast.stmt, str]] = [(node, "") for node in reversed(tree.body)]
    while stk:
        node, class_prefix = stk.pop()
        if isinstance(node, ast.ClassDef):
            nxt = f"{class_prefix}.{node.name}" if class_prefix else node.name
            stk.extend((child, nxt) for child in reversed(node.body))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qname = f"{class_prefix}.{node.name}" if class_prefix else node.name
            s_ln = max(1, int(getattr(node, "lineno", 1)))
            e_ln = max(s_ln, int(getattr(node, "end_lineno", s_ln)))
            seg = "\n".join(lines[s_ln - 1 : e_ln])
            uid = f"{path}::{qname}"
            units.append({
                "unit_id": uid,
                "name": qname,
                "short_name": node.name,
                "class_prefix": class_prefix,
                "path": path,
                "body": seg,
                "kind": "method" if class_prefix else "function",
                "line_start": s_ln,
                "line_end": e_ln,
                "raw_calls": (),
                "fn_node": node,
                "top_imp_nodes": top_imp_nodes,
            })
        elif isinstance(node, ast.If):
            stk.extend((child, class_prefix) for child in reversed(node.orelse))
            stk.extend((child, class_prefix) for child in reversed(node.body))
        elif isinstance(node, ast.Try):
            stk.extend((child, class_prefix) for child in reversed(node.finalbody))
            stk.extend((child, class_prefix) for child in reversed(node.orelse))
            for h in reversed(node.handlers):
                stk.extend((child, class_prefix) for child in reversed(h.body))
            stk.extend((child, class_prefix) for child in reversed(node.body))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            stk.extend((child, class_prefix) for child in reversed(node.body))

    return units, True


def _extract_polyglot_units(path: str, source: str) -> list[dict[str, Any]]:
    """Fallback polyglot function extraction using ``prism.skeleton.extract_skeleton``."""
    from prism.skeleton import extract_skeleton

    lines = source.splitlines()
    try:
        events = extract_skeleton(source, path)
    except Exception:
        return []

    units: list[dict[str, Any]] = []
    call_re = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
    fn_kinds = frozenset({"func", "async_func", "method", "function", "async_function", "fn", "def", "proc"})
    for ev in events:
        if ev.kind not in fn_kinds:
            continue
        ev_name = ev.event_id.split("::", 1)[1] if "::" in ev.event_id else ev.event_id
        ev_name = ev_name.strip() or f"L{ev.start_line}"
        short_name = ev_name.rsplit(".", 1)[-1]
        s_ln = max(1, int(ev.start_line))
        e_ln = max(s_ln, int(ev.end_line))
        seg = "\n".join(lines[s_ln - 1 : e_ln])
        raw_calls = [("", m.group(1)) for m in call_re.finditer(seg) if m.group(1) != short_name]
        uid = f"{path}::{ev_name}"
        units.append({
            "unit_id": uid,
            "name": ev_name,
            "short_name": short_name,
            "class_prefix": ev_name.rsplit(".", 1)[0] if "." in ev_name else "",
            "path": path,
            "body": seg,
            "kind": "method" if ev.kind == "method" else "function",
            "line_start": s_ln,
            "line_end": e_ln,
            "raw_calls": raw_calls,
        })
    return units


def analyze_sources_primes(
    sources: Mapping[str, str],
    *,
    density_mode: str = "jump",
    density_thresholds: Sequence[float] | None = None,
    auto_condense: bool = True,
    unreadable_paths: Sequence[str] = (),
) -> PrimePeriodicTable:
    """Analyze a ``{path: source}`` mapping, extract standalone Suspect Primes & unlabeled
    composite functions, map primes to the IUPAC Periodic Table, and benchmark compression."""
    if not isinstance(sources, Mapping):
        raise ValueError(f"sources must be a Mapping[str, str], got {type(sources).__name__}")

    raw_units: list[dict[str, Any]] = []
    total_src_bytes = 0
    total_src_tokens = 0
    file_indices: dict[str, int] = {}

    for idx, (path, text) in enumerate(sorted(sources.items())):
        if not isinstance(text, str):
            raise ValueError(f"source for {path!r} must be str")
        file_indices[path] = idx
        total_src_bytes += len(text.encode("utf-8"))
        total_src_tokens += _est_tokens(text)

        suffix = Path(path).suffix.lower()
        if suffix in (".py", ".pyw", ".pyi"):
            py_units, ok = _extract_python_units(path, text)
            if ok:
                raw_units.extend(py_units)
                continue
        raw_units.extend(_extract_polyglot_units(path, text))

    # Build conservative, ambiguity-free symbol resolution tables:
    # - Bare calls only match top-level functions (never random class methods `Cls.foo`!)
    # - Module-qualified calls `mod.foo` require a unique `(stem, short)` across the corpus
    by_path_qname: dict[tuple[str, str], str] = {}
    by_path_top_fn: dict[tuple[str, str], list[str]] = {}
    by_global_top_fn: dict[str, list[str]] = {}
    by_module_top_fn: dict[tuple[str, str], list[str]] = {}

    for u in raw_units:
        uid = u["unit_id"]
        path = u["path"]
        qname = u["name"]
        short = u["short_name"]
        by_path_qname[(path, qname)] = uid
        if not u["class_prefix"]:
            by_path_top_fn.setdefault((path, short), []).append(uid)
            by_global_top_fn.setdefault(short, []).append(uid)
            stem = Path(path).stem
            by_module_top_fn.setdefault((stem, short), []).append(uid)

    from prism.skeleton import (
        _apply_py_import_node,
        _attr_chain,
        _extract_store_names,
        _fn_param_names,
    )

    sorted_known_paths = sorted(sources.keys())
    known_paths_set = set(sorted_known_paths)
    top_imp_cache: dict[
        str,
        tuple[dict[str, str], dict[str, tuple[str, str]], dict[str, str], dict[str, str]],
    ] = {}

    def _resolve_py_fn_calls(
        fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
        uid: str,
        path: str,
        cls: str,
        top_mods: dict[str, str],
        top_syms: dict[str, tuple[str, str]],
        top_ext_mods: dict[str, str],
        top_ext_syms: dict[str, str],
    ) -> tuple[list[str], list[str]]:
        """Walk a Python function & its closures in exact source evaluation order,
        maintaining per-scope incremental imports, shadowing, and canonical external names."""
        resolved_refs: list[str] = []
        external_calls: list[str] = []

        def _walk_fn_scope(
            stmts: Sequence[ast.stmt],
            cur_mods: dict[str, str],
            cur_syms: dict[str, tuple[str, str]],
            cur_ext_mods: dict[str, str],
            cur_ext_syms: dict[str, str],
            cur_locals: set[str],
        ) -> None:
            def _emit_call(cnode: ast.Call, sh: set[str]) -> None:
                fn = cnode.func
                if isinstance(fn, ast.Name):
                    cname = fn.id
                    if cname in sh:
                        return
                    if cname in cur_ext_syms:
                        external_calls.append(cur_ext_syms[cname])
                        return
                    target: str | None = None
                    if cname in cur_syms:
                        t_path, orig = cur_syms[cname]
                        target = by_path_qname.get((t_path, orig))
                    if target is None:
                        target = by_path_qname.get((path, cname))
                    if target is None:
                        same_f = by_path_top_fn.get((path, cname), [])
                        if len(same_f) == 1:
                            target = same_f[0]
                        else:
                            glob_m = by_global_top_fn.get(cname, [])
                            if len(glob_m) == 1:
                                target = glob_m[0]
                    if target is not None and target != uid:
                        resolved_refs.append(target)
                    elif target is None:
                        external_calls.append(cname)
                elif isinstance(fn, ast.Attribute):
                    chain = _attr_chain(fn)
                    if not chain or len(chain) < 2:
                        external_calls.append(fn.attr)
                        return
                    root_ident = chain[0]
                    qual = ".".join(chain[:-1])
                    cname = chain[-1]
                    if root_ident in ("self", "cls") and len(chain) == 2 and cls:
                        target = by_path_qname.get((path, f"{cls}.{cname}"))
                        if target is not None and target != uid:
                            resolved_refs.append(target)
                        elif target is None:
                            external_calls.append(f"{root_ident}.{cname}")
                        return
                    if root_ident in sh:
                        external_calls.append(cname)
                        return
                    if qual in cur_ext_mods:
                        external_calls.append(f"{cur_ext_mods[qual]}.{cname}")
                        return
                    if root_ident in cur_ext_mods and len(chain) > 2:
                        rest = ".".join(chain[1:-1])
                        external_calls.append(f"{cur_ext_mods[root_ident]}.{rest}.{cname}")
                        return
                    target = None
                    if qual in cur_mods:
                        t_path = cur_mods[qual]
                        target = by_path_qname.get((t_path, cname))
                    if target is None:
                        mod_m = by_module_top_fn.get((qual, cname), [])
                        if len(mod_m) == 1:
                            target = mod_m[0]
                        else:
                            target = by_path_qname.get((path, f"{qual}.{cname}"))
                    if target is not None and target != uid:
                        resolved_refs.append(target)
                    elif target is None:
                        external_calls.append(f"{qual}.{cname}")

            def _walk_expr(root_expr: ast.AST | None, root_sh: set[str]) -> None:
                if root_expr is None:
                    return
                stk: list[tuple[str, Any, set[str]]] = [("expr", root_expr, root_sh)]
                while stk:
                    kind, obj, sh = stk.pop()
                    if kind == "bind":
                        sh.add(obj)
                        continue
                    if kind == "bind_set":
                        sh |= obj
                        continue
                    expr = obj
                    if expr is None:
                        continue
                    if isinstance(expr, ast.Lambda):
                        stk.append(("expr", expr.body, sh | _fn_param_names(expr)))
                    elif isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                        comp_sh = set(sh)
                        if isinstance(expr, ast.DictComp):
                            stk.append(("expr", expr.value, comp_sh))
                            stk.append(("expr", expr.key, comp_sh))
                        else:
                            stk.append(("expr", expr.elt, comp_sh))
                        for gen in reversed(expr.generators):
                            for if_cl in reversed(gen.ifs):
                                stk.append(("expr", if_cl, comp_sh))
                            stk.append(("bind_set", _extract_store_names(gen.target), comp_sh))
                            stk.append(("expr", gen.iter, comp_sh))
                    elif isinstance(expr, ast.NamedExpr):
                        stk.append(("bind", expr.target.id, sh))
                        stk.append(("expr", expr.value, sh))
                    elif isinstance(expr, ast.Call):
                        _emit_call(expr, sh)
                        for kw in reversed(expr.keywords):
                            stk.append(("expr", kw.value, sh))
                        for a in reversed(expr.args):
                            stk.append(("expr", a, sh))
                        stk.append(("expr", expr.func, sh))
                    elif isinstance(expr, ast.Dict):
                        # Exact Python left-to-right dict literal evaluation order: k0, v0, k1, v1, ...
                        for k, v in reversed(list(zip(expr.keys, expr.values))):
                            stk.append(("expr", v, sh))
                            stk.append(("expr", k, sh))
                    else:
                        children = list(ast.iter_child_nodes(expr))
                        for ch in reversed(children):
                            stk.append(("expr", ch, sh))

            def _bind_local(names: set[str]) -> None:
                for nm in names:
                    cur_locals.add(nm)
                    cur_mods.pop(nm, None)
                    cur_syms.pop(nm, None)
                    cur_ext_mods.pop(nm, None)
                    cur_ext_syms.pop(nm, None)

            def _walk_stmt_list(sl: Sequence[ast.stmt]) -> None:
                for st in sl:
                    if isinstance(st, (ast.Import, ast.ImportFrom)):
                        _apply_py_import_node(
                            st, path, sorted_known_paths, known_paths_set,
                            cur_mods, cur_syms, cur_ext_mods, cur_ext_syms, cur_locals,
                        )
                    elif isinstance(st, ast.ClassDef):
                        _bind_local({st.name})
                    elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _bind_local({st.name})
                        # Walk closure in its own child scope so its imports never leak outward!
                        nested_sh = set(cur_locals) | _collect_local_bindings(st)
                        _walk_fn_scope(
                            st.body,
                            dict(cur_mods),
                            dict(cur_syms),
                            dict(cur_ext_mods),
                            dict(cur_ext_syms),
                            nested_sh,
                        )
                    elif isinstance(st, ast.Assign):
                        _walk_expr(st.value, cur_locals)
                        for tgt in st.targets:
                            _bind_local(_extract_store_names(tgt))
                    elif isinstance(st, ast.AnnAssign):
                        _walk_expr(st.value, cur_locals)
                        _bind_local(_extract_store_names(st.target))
                    elif isinstance(st, ast.AugAssign):
                        _walk_expr(st.value, cur_locals)
                        _bind_local(_extract_store_names(st.target))
                    elif isinstance(st, (ast.For, ast.AsyncFor)):
                        _walk_expr(st.iter, cur_locals)
                        _bind_local(_extract_store_names(st.target))
                        _walk_stmt_list(st.body)
                        _walk_stmt_list(st.orelse)
                    elif isinstance(st, (ast.With, ast.AsyncWith)):
                        for item in st.items:
                            _walk_expr(item.context_expr, cur_locals)
                            if item.optional_vars is not None:
                                _bind_local(_extract_store_names(item.optional_vars))
                        _walk_stmt_list(st.body)
                    elif isinstance(st, ast.If):
                        _walk_expr(st.test, cur_locals)
                        if not st.orelse:
                            _walk_stmt_list(st.body)
                        else:
                            b_mods, b_syms = dict(cur_mods), dict(cur_syms)
                            b_em, b_es, b_loc = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_locals)
                            e_mods, e_syms = dict(cur_mods), dict(cur_syms)
                            e_em, e_es, e_loc = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_locals)
                            _walk_fn_scope(st.body, b_mods, b_syms, b_em, b_es, b_loc)
                            _walk_fn_scope(st.orelse, e_mods, e_syms, e_em, e_es, e_loc)
                            cur_mods.clear(); cur_mods.update({**e_mods, **b_mods})
                            cur_syms.clear(); cur_syms.update({**e_syms, **b_syms})
                            cur_ext_mods.clear(); cur_ext_mods.update({**e_em, **b_em})
                            cur_ext_syms.clear(); cur_ext_syms.update({**e_es, **b_es})
                            cur_locals.clear(); cur_locals.update(b_loc & e_loc)
                    elif isinstance(st, ast.While):
                        _walk_expr(st.test, cur_locals)
                        _walk_stmt_list(st.body)
                        _walk_stmt_list(st.orelse)
                    elif isinstance(st, ast.Try):
                        b_mods, b_syms = dict(cur_mods), dict(cur_syms)
                        b_em, b_es, b_loc = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_locals)
                        _walk_fn_scope(st.body, b_mods, b_syms, b_em, b_es, b_loc)
                        _walk_fn_scope(st.orelse, b_mods, b_syms, b_em, b_es, b_loc)
                        merged_loc = set(b_loc)
                        for h in st.handlers:
                            h_mods, h_syms = dict(cur_mods), dict(cur_syms)
                            h_em, h_es, h_loc = dict(cur_ext_mods), dict(cur_ext_syms), set(cur_locals)
                            if h.name:
                                h_loc.add(h.name)
                            _walk_fn_scope(h.body, h_mods, h_syms, h_em, h_es, h_loc)
                            b_mods = {**h_mods, **b_mods}
                            b_syms = {**h_syms, **b_syms}
                            b_em = {**h_em, **b_em}
                            b_es = {**h_es, **b_es}
                            merged_loc &= h_loc
                        cur_mods.clear(); cur_mods.update(b_mods)
                        cur_syms.clear(); cur_syms.update(b_syms)
                        cur_ext_mods.clear(); cur_ext_mods.update(b_em)
                        cur_ext_syms.clear(); cur_ext_syms.update(b_es)
                        cur_locals.clear(); cur_locals.update(merged_loc)
                        _walk_stmt_list(st.finalbody)
                    else:
                        for ch in ast.iter_child_nodes(st):
                            _walk_expr(ch, cur_locals)

            _walk_stmt_list(stmts)

        init_locals = _fn_param_names(fn_node)
        with suppress(RecursionError, MemoryError):  # nested too deeply: what was found until then counts
            _walk_fn_scope(
                fn_node.body,
                dict(top_mods),
                dict(top_syms),
                dict(top_ext_mods),
                dict(top_ext_syms),
                init_locals,
            )
        return resolved_refs, external_calls

    concepts: list[ConceptSpec] = []
    for u in raw_units:
        uid = u["unit_id"]
        path = u["path"]
        cls = u["class_prefix"]
        fn_node = u.get("fn_node")
        if fn_node is not None:
            cached = top_imp_cache.get(path)
            if cached is None:
                t_mods: dict[str, str] = {}
                t_syms: dict[str, tuple[str, str]] = {}
                t_emods: dict[str, str] = {}
                t_esyms: dict[str, str] = {}
                for imp_nd in u.get("top_imp_nodes") or ():
                    _apply_py_import_node(
                        imp_nd, path, sorted_known_paths, known_paths_set,
                        t_mods, t_syms, t_emods, t_esyms,
                    )
                cached = (t_mods, t_syms, t_emods, t_esyms)
                top_imp_cache[path] = cached
            resolved_refs, external_calls = _resolve_py_fn_calls(
                fn_node, uid, path, cls, *cached
            )
        else:
            resolved_refs = []
            external_calls = []
            for qual, cname in u["raw_calls"]:
                target: str | None = None
                if qual in ("self", "cls") and cls:
                    target = by_path_qname.get((path, f"{cls}.{cname}"))
                elif qual == "":
                    target = by_path_qname.get((path, cname))
                    if target is None:
                        same_f = by_path_top_fn.get((path, cname), [])
                        if len(same_f) == 1:
                            target = same_f[0]
                        else:
                            glob_m = by_global_top_fn.get(cname, [])
                            if len(glob_m) == 1:
                                target = glob_m[0]
                elif qual != "*":
                    mod_m = by_module_top_fn.get((qual, cname), [])
                    if len(mod_m) == 1:
                        target = mod_m[0]
                    else:
                        target = by_path_qname.get((path, f"{qual}.{cname}"))

                if target is not None and target != uid:
                    resolved_refs.append(target)
                elif target is None:
                    ext_tok = f"{qual}.{cname}" if qual and qual != "*" else cname
                    external_calls.append(ext_tok)

        fidx = file_indices[path]
        concepts.append(
            ConceptSpec(
                unit_id=uid,
                name=u["name"],
                body=u["body"],
                kind=u["kind"],
                refs=tuple(resolved_refs),
                address=f"@F{fidx}:L{u['line_start']}-L{u['line_end']}",
                source_path=path,
                line_start=u["line_start"],
                line_end=u["line_end"],
                external_calls=tuple(external_calls),
            )
        )

    return build_periodic_prime_table(
        concepts,
        density_mode=density_mode,
        density_thresholds=density_thresholds,
        auto_condense=auto_condense,
        raw_source_bytes=total_src_bytes,
        raw_source_tokens=total_src_tokens,
        unreadable_paths=unreadable_paths,
    )


def analyze_paths_primes(
    paths: Sequence[str | Path],
    *,
    density_mode: str = "jump",
    density_thresholds: Sequence[float] | None = None,
    auto_condense: bool = True,
) -> PrimePeriodicTable:
    """Safely walk ``paths`` (atomic FD-pinned, FIFO-safe) and build its Periodic Prime Table."""
    from prism._safe_io import safe_collect_source_files
    from prism.skeleton import SUPPORTED_SKELETON_SUFFIXES

    allowed = set(SUPPORTED_SKELETON_SUFFIXES) | {".py", ".pyi"}
    sources, unreadable = safe_collect_source_files(
        paths,
        skip_dirs=_SKIP_DIRS,
        allowed_suffixes=allowed,
    )
    return analyze_sources_primes(
        sources,
        density_mode=density_mode,
        density_thresholds=density_thresholds,
        auto_condense=auto_condense,
        unreadable_paths=unreadable,
    )


# ==================================================================== 11. Human Report Formatter

def format_prime_report(
    table: PrimePeriodicTable,
    *,
    top_n: int = 24,
    show_composites: int = 12,
) -> str:
    """Format a compact Periodic Prime Table + compression benchmark summary."""
    lines: list[str] = []
    lines.append(
        f"Prism Periodic Prime Table (mode={table.density_mode}, "
        f"primes={len(table.primes)}, unlabeled_composites={len(table.composites)})"
    )
    b = table.benchmark
    if b is not None:
        fields_str = ", ".join(f"D{d}:{cnt}" for d, cnt in b.field_histogram) or "none"
        lines.append(
            f"  Compression: graph {b.raw_graph_tokens} -> {b.compressed_total_tokens} tok "
            f"({b.graph_compression_ratio:.2f}x, bytes {b.byte_compression_ratio:.2f}x) | "
            f"source {b.raw_source_tokens} -> {b.compressed_total_tokens} tok ({b.source_compression_ratio:.2f}x)"
        )
        lines.append(
            f"  Legend (standalone primes only): {b.prime_legend_tokens} tok | "
            f"Density-jump condensations ({len(table.condensations)}): {b.condensation_tokens} tok | "
            f"Unlabeled composites: {b.composite_stream_tokens} tok ({b.unlabeled_composite_pct:.1f}% of units unlabeled, "
            f"{b.dedup_collapsed_count} blind-deduped)"
        )
        lines.append(
            f"  Density fields: [{fields_str}] | uint64 fit: {b.uint64_fit_pct:.1f}% | "
            f"lossless roundtrip: {'PASS' if b.roundtrip_verified else 'FAIL'}"
        )

    if table.primes:
        lines.append(f"\n  Periodic Table of Suspect Primes (top {min(top_n, len(table.primes))} of {len(table.primes)}):")
        lines.append(f"  {'El':<4} {'Z':>4} {'Prime':>6} {'D:L':>6} {'Rho':>7} {'Status':<18} Concept")
        for sp in table.primes[:top_n]:
            alias_note = f" (+{len(sp.aliases) - 1} blind)" if len(sp.aliases) > 1 else ""
            lines.append(
                f"  {sp.element_symbol:<4} {sp.atomic_number:>4} {sp.prime:>6} "
                f"{sp.density_addr:>6} {sp.density:>7.1f} {sp.status:<18} {sp.canonical_name}{alias_note}"
            )

    if table.composites and show_composites > 0:
        lines.append(f"\n  Unlabeled Composites (sample {min(show_composites, len(table.composites))} of {len(table.composites)} — zero labels stored):")
        for c in table.composites[:show_composites]:
            m_str = str(c.molecule_int) if c.molecule_int is not None else "<big>"
            if len(m_str) > 22:
                m_str = m_str[:19] + "..."
            lines.append(
                f"  {c.address:<18} formula={c.formula:<18} M={m_str:<22} mass={c.molar_mass_bits:.1f}b Dmax={c.max_field}"
            )
    return "\n".join(lines)
