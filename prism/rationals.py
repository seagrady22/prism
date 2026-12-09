"""Prism Prime-Rational Semantic Algebra — Giving Numbers Semantic Meaning Instead of Decimal Magnitude.

Core mathematics:
1. Decimal is 1-dimensional quantitative magnitude (12 and 13 look adjacent; 12 and 36 look far).
2. Prime-factorized positive rationals Q_{>0} (by the Fundamental Theorem of Arithmetic) form
   the free abelian group over the primes: every reduced fraction a/b (gcd(a, b) = 1) is a
   UNIQUE, LOSSLESS, MOST-COMPRESSED semantic chord:
       q = prod_k p_k^{e_k}  <==>  log(q) = sum_k e_k * log(p_k)
   - Numerator primes (e_k > 0) = asserted / active semantic primitives.
   - Denominator primes (e_k < 0) = inverse / negated / reduced primitives.
   - Composition (q1 * q2) automatically reduces by gcd, cancelling redundant & opposite factors!
   - Semantic delta (q2 / q1) gives the exact minimal transformation from meaning q1 to q2!
   - Tenney Harmonic Height log2(num * den) measures exact rational bit-complexity.
3. Continued fractions (Stern-Brocot best rational approximation) snap noisy floating-point
   ratios from drifting human/context signals to the provably SMALLEST reduced rational within
   tolerance tol, isolating the exact context phase residual!
4. Non-commutative Continued-Fraction Sentences [s; p, o] = s + 1/(p + 1/o) give a 100%
   bijective, order-sensitive irreducible rational for directed clauses (invertible by Euclid's
   algorithm) so 'prism splits light' != 'light splits prism'.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Mapping, Sequence
import numpy as np

from prism.graph_basis import BASE_INDEX, BASE_KEYS

__all__ = [
    "BASE_PRIMES",
    "PRIME_TO_BASE",
    "SEMANTIC_RATIONALS",
    "SemanticRational",
    "RationalSnap",
    "factor_integer",
    "best_rational",
    "snap_frequency",
    "encode_cf_sentence",
    "decode_cf_sentence",
    "continuous_to_prime_rational",
]

#: First 12 primes mapped 1-to-1 onto Prism-12's 12 fundamental conceptual poles.
#: Primes 41, 43, 47, ... remain open slots for genuinely irreducible novel concepts!
BASE_PRIMES: dict[str, int] = {
    "ENT": 2,   # Being: entity / node
    "SET": 3,   # Being: system / field
    "BND": 5,   # Being: boundary / frame
    "GEN": 7,   # Change: create / emit
    "TRN": 11,  # Change: transform / move
    "END": 13,  # Change: stop / cut
    "LNK": 17,  # Relation: link / cause
    "SEP": 19,  # Relation: split / filter
    "ORD": 23,  # Relation: order / time / scale
    "MAG": 29,  # Quality: magnitude / weight / cost
    "TRU": 31,  # Quality: truth / signal / fidelity
    "ERR": 37,  # Quality: error / noise / drift
}
PRIME_TO_BASE: dict[int, str] = {p: k for k, p in BASE_PRIMES.items()}


def factor_integer(n: int) -> dict[int, int]:
    """Exact prime factorization of a positive integer n >= 1."""
    if n < 1:
        raise ValueError(f"Expected positive integer, got {n}")
    out: dict[int, int] = {}
    d = 2
    while d * d <= n:
        while n % d == 0:
            out[d] = out.get(d, 0) + 1
            n //= d
        d = 3 if d == 2 else d + 2
    if n > 1:
        out[n] = out.get(n, 0) + 1
    return out


@dataclass(frozen=True)
class SemanticRational:
    """An irreducible positive rational number carrying exact prime-factorized semantic meaning."""
    value: Fraction
    label: str = ""

    @classmethod
    def from_exponents(cls, exponents: Mapping[str, int], *, label: str = "") -> "SemanticRational":
        num, den = 1, 1
        for base, exp in exponents.items():
            p = BASE_PRIMES[base]
            if exp > 0:
                num *= p ** exp
            elif exp < 0:
                den *= p ** (-exp)
        return cls(Fraction(num, den), label=label)

    @property
    def num(self) -> int:
        return self.value.numerator

    @property
    def den(self) -> int:
        return self.value.denominator

    def prime_exponents(self) -> dict[int, int]:
        """Exact signed prime exponents: numerator primes > 0, denominator primes < 0."""
        exps = factor_integer(self.num)
        for p, e in factor_integer(self.den).items():
            exps[p] = exps.get(p, 0) - e
        return {p: e for p, e in sorted(exps.items()) if e != 0}

    def base_exponents(self) -> dict[str, int]:
        """Map prime exponents onto named Prism-12 poles (plus `P<n>` for primes > 37)."""
        out: dict[str, int] = {}
        for p, e in self.prime_exponents().items():
            out[PRIME_TO_BASE.get(p, f"P{p}")] = e
        return out

    def compose(self, other: "SemanticRational", *, label: str = "") -> "SemanticRational":
        """Compose two meanings via rational multiplication; `gcd` automatically cancels
        exact opposites (p in numerator * p in denominator = 1) into lowest terms!"""
        return SemanticRational(self.value * other.value, label=label)

    def invert(self, *, label: str = "") -> "SemanticRational":
        """Exact semantic inverse (swaps asserted numerator primes with negated denominator primes)."""
        return SemanticRational(Fraction(self.den, self.num), label=label)

    def delta(self, target: "SemanticRational", *, label: str = "") -> "SemanticRational":
        """Exact minimal rational transformation from `self` -> `target` (`self * delta == target`)."""
        return SemanticRational(target.value / self.value, label=label)

    def tenney_bits(self) -> float:
        """Tenney harmonic height log2(num * den): exact bit complexity of the reduced ratio."""
        return round(math.log2(self.num * self.den), 3)

    def log_frequency(self) -> float:
        """Additive log-frequency position sum(e_k * log2(p_k))."""
        return round(math.log2(self.num) - math.log2(self.den), 5)

    def to_prism12_vector(self) -> tuple[float, ...]:
        """Project exact prime exponents onto the unit 12-dim Prism-12 hypersphere."""
        v = np.zeros(12, dtype=np.float64)
        for p, e in self.prime_exponents().items():
            b = PRIME_TO_BASE.get(p)
            if b is not None:
                v[BASE_INDEX[b]] = float(e)
        n = float(np.linalg.norm(v))
        if n > 1e-12:
            v /= n
        return tuple(round(float(x), 4) for x in v)

    def format(self) -> str:
        exps = self.base_exponents()
        pos = "·".join(f"{k}^{e}" if e > 1 else k for k, e in exps.items() if e > 0) or "1"
        neg = "·".join(f"{k}^{-e}" if -e > 1 else k for k, e in exps.items() if e < 0)
        sym = f"{pos}/{neg}" if neg else pos
        frac = f"{self.num}/{self.den}" if self.den != 1 else f"{self.num}"
        tag = f" ({self.label})" if self.label else ""
        return f"{frac} [{sym} | {self.tenney_bits():.2f}b]{tag}"


#: Canonical Prism concepts expressed as exact irreducible prime rationals!
SEMANTIC_RATIONALS: dict[str, SemanticRational] = {
    "entity":         SemanticRational.from_exponents({"ENT": 1}, label="entity"),
    "system":         SemanticRational.from_exponents({"SET": 1}, label="system"),
    "boundary":       SemanticRational.from_exponents({"BND": 1}, label="boundary"),
    "create":         SemanticRational.from_exponents({"GEN": 1}, label="create"),
    "destroy":        SemanticRational.from_exponents({"GEN": -1}, label="destroy/uncreate"),
    "prism":          SemanticRational.from_exponents({"TRN": 1, "SEP": 1, "TRU": 1}, label="prism"),
    "compress":       SemanticRational.from_exponents({"TRN": 1, "TRU": 1, "MAG": -1}, label="compress"),
    "bloat":          SemanticRational.from_exponents({"TRN": 1, "MAG": 1, "TRU": -1}, label="bloat"),
    "mistranslation": SemanticRational.from_exponents({"TRN": 1, "ERR": 1, "TRU": -1}, label="mistranslation"),
    "clarity":        SemanticRational.from_exponents({"SEP": 1, "TRU": 1, "ERR": -1}, label="clarity"),
    "guardrail":      SemanticRational.from_exponents({"BND": 1, "END": 1, "ERR": -1}, label="guardrail"),
    "bridge":         SemanticRational.from_exponents({"LNK": 1, "TRN": 1, "SEP": -1}, label="bridge"),
    "language":       SemanticRational.from_exponents({"SET": 1, "LNK": 1, "TRU": 1}, label="language"),
    "rhythm":         SemanticRational.from_exponents({"ORD": 1, "LNK": 1}, label="rhythm"),
}


# ----------------------------- Continued Fractions & Best Rational Snapping


@dataclass(frozen=True)
class RationalSnap:
    """Result of snapping a noisy continuous frequency ratio to its simplest reduced rational."""
    observed: float
    rational: Fraction
    error: float                       # observed - float(rational)
    phase_residual_cents: float        # 1200 * log2(observed / rational) (musical cents of stretch!)
    tenney_bits: float
    cf_terms: tuple[int, ...]


def best_rational(x: float, *, max_denominator: int = 1000) -> Fraction:
    """Closest reduced rational to x with denominator <= max_denominator (via continued fractions)."""
    return Fraction(x).limit_denominator(max_denominator)


def snap_frequency(x: float, *, tol: float = 0.015, max_denominator: int = 256) -> RationalSnap:
    """Find the SMALLEST-HEIGHT (most compressed) reduced rational a/b within relative tolerance
    `tol` of continuous ratio `x` by walking the Stern-Brocot / mediant tree.

    Because the Stern-Brocot tree visits rationals in strictly increasing denominator complexity,
    the FIRST fraction inside [x*(1-tol), x*(1+tol)] is provably the most compressed rational
    reproducing that frequency within `tol`!
    """
    if x <= 0:
        raise ValueError(f"Frequency ratio must be positive, got {x}")
    lo_target = x * (1.0 - tol)
    hi_target = x * (1.0 + tol)

    # Stern-Brocot mediant walk from 0/1 and 1/0
    a, b = 0, 1
    c, d = 1, 0
    best = Fraction(x).limit_denominator(max_denominator)
    for _ in range(max_denominator * 4):
        m_num = a + c
        m_den = b + d
        if m_den > max_denominator:
            break
        val = m_num / m_den
        if lo_target <= val <= hi_target:
            best = Fraction(m_num, m_den)
            break
        if val < x:
            a, b = m_num, m_den
        else:
            c, d = m_num, m_den

    val_f = float(best)
    cents = 1200.0 * math.log2(x / val_f)
    # Compute exact finite continued fraction terms of `best`
    cf = decode_cf_sentence(best)
    return RationalSnap(
        observed=x,
        rational=best,
        error=round(x - val_f, 6),
        phase_residual_cents=round(cents, 2),
        tenney_bits=round(math.log2(best.numerator * best.denominator), 3),
        cf_terms=cf,
    )


def continuous_to_prime_rational(vec12: Sequence[float], *, max_exp: int = 2, threshold: float = 0.22) -> SemanticRational:
    """Quantize a continuous 12-dim Prism-12 spectral vector into its simplest exact prime rational."""
    v = np.asarray(vec12, dtype=np.float64)
    vmax = float(np.max(np.abs(v))) if len(v) else 0.0
    if vmax < 1e-12:
        return SemanticRational(Fraction(1, 1))
    exps: dict[str, int] = {}
    for i, base in enumerate(BASE_KEYS):
        if abs(v[i]) >= threshold:
            scaled = int(round((v[i] / vmax) * max_exp))
            if scaled != 0:
                exps[base] = scaled
    return SemanticRational.from_exponents(exps)


# ----------------------------- Non-Commutative Continued-Fraction Sentences


def encode_cf_sentence(terms: Sequence[int]) -> Fraction:
    """Encode an ordered sequence of positive integer prime/concept codes [a_0, a_1, ..., a_k]
    as ONE exact irreducible rational via finite continued fraction:
        [a_0; a_1, ..., a_k] = a_0 + 1 / (a_1 + 1 / (... + 1/a_k))
    Strictly NON-COMMUTATIVE: [19, 11, 29] != [29, 11, 19], and 100% lossless via Euclid!
    """
    if not terms or any(t < 1 for t in terms):
        raise ValueError(f"Continued fraction terms must be positive integers >= 1, got {terms}")
    # Ensure canonical uniqueness (last term >= 2 when len > 1, which all primes >= 2 satisfy!)
    acc = Fraction(terms[-1], 1)
    for t in reversed(terms[:-1]):
        acc = Fraction(t, 1) + Fraction(1, acc)
    return acc


def decode_cf_sentence(q: Fraction) -> tuple[int, ...]:
    """Invert an irreducible rational q > 0 back to its exact ordered concept sequence via Euclid's algorithm."""
    if q <= 0:
        raise ValueError(f"Expected positive rational, got {q}")
    num, den = q.numerator, q.denominator
    terms: list[int] = []
    while den:
        quo, rem = divmod(num, den)
        terms.append(quo)
        num, den = den, rem
    return tuple(terms)
