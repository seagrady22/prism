"""Unit tests for Prism Prime-Rational Semantic Algebra & Continued-Fraction Encoding."""
from __future__ import annotations

from fractions import Fraction
from prism.rationals import (
    BASE_PRIMES,
    SEMANTIC_RATIONALS,
    SemanticRational,
    continuous_to_prime_rational,
    decode_cf_sentence,
    encode_cf_sentence,
    snap_frequency,
)


def test_prime_rational_composition_and_gcd_contradiction_cancellation():
    create = SEMANTIC_RATIONALS["create"]     # 7/1  [GEN]
    destroy = SEMANTIC_RATIONALS["destroy"]   # 1/7  [1/GEN]
    compress = SEMANTIC_RATIONALS["compress"] # 341/29 [TRN·TRU / MAG]
    bloat = SEMANTIC_RATIONALS["bloat"]       # 319/31 [TRN·MAG / TRU]

    # Exact opposite composition cancels completely via gcd -> 1/1 (0 bits!)
    neutral = create.compose(destroy)
    assert neutral.value == Fraction(1, 1)
    assert neutral.tenney_bits() == 0.0

    # Composing compress * bloat cancels MAG and TRU, leaving pure TRN^2 (121/1)!
    net = compress.compose(bloat)
    assert net.value == Fraction(11 * 11, 1)
    assert net.base_exponents() == {"TRN": 2}

    # Exact semantic delta round-trip: A * delta(A -> B) == B
    prism = SEMANTIC_RATIONALS["prism"]
    delta = prism.delta(compress)
    assert prism.compose(delta).value == compress.value
    # Going from prism (TRN·SEP·TRU) to compress (TRN·TRU/MAG) cancels TRN & TRU, leaving 1/(SEP·MAG)
    assert delta.base_exponents() == {"SEP": -1, "MAG": -1}


def test_stern_brocot_snaps_drifting_context_frequencies_to_smallest_rational():
    # Two people/contexts uttering slightly drifted measurements of a 3:2 frequency ratio
    snap_a = snap_frequency(1.4981, tol=0.01)
    snap_b = snap_frequency(1.5042, tol=0.01)
    assert snap_a.rational == Fraction(3, 2)
    assert snap_b.rational == Fraction(3, 2)
    # Phase residuals capture the exact person-to-person micro-stretch in cents!
    assert snap_a.phase_residual_cents < 0.0
    assert snap_b.phase_residual_cents > 0.0

    # Unreduced 300/200 reduces automatically to 3/2 (2.585 bits Tenney height)
    sr = SemanticRational(Fraction(300, 200))
    assert (sr.num, sr.den) == (3, 2)
    assert sr.tenney_bits() < 2.6


def test_continued_fraction_sentences_are_non_commutative_and_lossless():
    # "prism splits light": [SEP=19, TRN=11, TRU=31] vs "light splits prism": [TRU=31, TRN=11, SEP=19]
    q_forward = encode_cf_sentence([BASE_PRIMES["SEP"], BASE_PRIMES["TRN"], BASE_PRIMES["TRU"]])
    q_reverse = encode_cf_sentence([BASE_PRIMES["TRU"], BASE_PRIMES["TRN"], BASE_PRIMES["SEP"]])

    assert q_forward != q_reverse
    assert decode_cf_sentence(q_forward) == (19, 11, 31)
    assert decode_cf_sentence(q_reverse) == (31, 11, 19)

    # Continuous Prism-12 vector quantizes cleanly to an exact prime rational
    v = SEMANTIC_RATIONALS["prism"].to_prism12_vector()
    q_back = continuous_to_prime_rational(v, max_exp=1)
    assert q_back.value == SEMANTIC_RATIONALS["prism"].value
