# Note 05 — Primes, Smallest Rationals & Semantic Numbers

*Date: 2026-12-08 · Lab Prototype: `lab/rationals.py` · Tests: `lab/tests/test_rationals.py` · **Production Core (`v0.17.0`):** graduated into [`prism/primes.py`](../prism/primes.py) (Density-Paged Suspect Primes & IUPAC Periodic Atomic Table; full writeup in [`docs/WHITEPAPER.md`](../docs/WHITEPAPER.md)).*

## 1. Decimal Magnitude vs. Prime Semantics

Our decimal system asks one question of every number: **how big is it?** On a 1-dimensional number line, `12` and `13` sit right next to each other while `12` and `36` look far apart—hiding the fact that `36` is simply `12 × 3` while `13` is completely indivisible.

Prime-factorized positive rationals ($\mathbb{Q}_{>0}$) ask the opposite question: **what irreducible pieces make this up, and what cancels out?** By the Fundamental Theorem of Arithmetic, every reduced fraction $q = a/b$ ($\gcd(a,b)=1$) unpacks into a **unique, lossless chord of signed prime exponents**:

$$q = \frac{a}{b} = \prod_{k} p_k^{e_k} \quad \Longleftrightarrow \quad \log_2 q = \sum_{k} e_k \log_2 p_k$$

Because $\log_2 p_1, \log_2 p_2, \dots$ are linearly independent over $\mathbb{Q}$, **no combination of other primes can ever fake another prime**:
- **Each prime** ($2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37$) is an **irreducible semantic atom** (`ENT`, `SET`, `BND`, `GEN`, `TRN`, `END`, `LNK`, `SEP`, `ORD`, `MAG`, `TRU`, `ERR`). Any genuinely new concept that cannot be factored from the first 12 primes simply claims the next open prime ($41, 43, 47, \dots$).
- **Numerator primes ($e_k > 0$)** = active / asserted concepts; **denominator primes ($e_k < 0$)** = negated / compressed / removed concepts.
  - `compress` = $\frac{\text{TRN}\cdot\text{TRU}}{\text{MAG}} = \frac{11 \cdot 31}{29} = \mathbf{\frac{341}{29}}$ (*transforms toward truth while reducing magnitude*).
  - `bloat` = $\frac{\text{TRN}\cdot\text{MAG}}{\text{TRU}} = \frac{11 \cdot 29}{31} = \mathbf{\frac{319}{31}}$.
- **Fraction reduction (`gcd`) IS lossless semantic compression:** composing `create` ($7/1$) with `destroy` ($1/7$) cancels automatically to `1/1` (`0` bits); composing `compress * bloat` cancels `MAG` and `TRU` and leaves `TRN²` ($121/1$).
- **Exact semantic delta (`q2 / q1`):** Dividing two meanings yields the exact minimal rational transformation between them (`prism -> compress` = $1 / (19 \cdot 29) = 1/551$, i.e., drop `SEP` and invert `MAG`).
- **Tenney Harmonic Height** $H(a/b) = \log_2(a \cdot b)$ measures the exact bit cost of the reduced frequency ratio (`1/1` = 0 bits, `3/2` = 2.58 bits).

## 2. Why Meaning Moves Across People & Contexts — And How Stern–Brocot Snapping Compresses It

In live speech, meaning drifts slightly from person to person and context to context (e.g., two speakers emit continuous ratios `1.4981` and `1.5042`). Training neural networks on raw surface text forces models to memorize millions of floating-point variations of the exact same ratio.

Walking the **Stern–Brocot / continued-fraction tree** (`snap_frequency(x, tol)`) finds the **provably smallest-denominator rational** within tolerance `tol`:
- Both `1.4981` and `1.5042` snap to **`3/2`** (`2.585` bits),
- While preserving the exact person/context micro-stretch as a **phase residual in cents** (`-2.19¢` vs `+4.84¢`)!

## 3. Ordered Sentences as Non-Commutative Continued Fractions

Prime multiplication is commutative ($p_1 \cdot p_2 = p_2 \cdot p_1$ — a chord/concept). To preserve **sentence order** (`"prism splits light"` $\neq$ `"light splits prism"`), finite **continued fractions** map any ordered tuple of prime atoms bijectively onto ONE irreducible rational:

$$[p_S;\; p_P,\; p_O] = p_S + \frac{1}{p_P + \frac{1}{p_O}}$$

- `[SEP=19; TRN=11, TRU=31]` $\to \mathbf{\frac{6529}{342}}$
- `[TRU=31; TRN=11, SEP=19]` $\to \mathbf{\frac{6529}{210}}$

Different irreducible fractions, **100% reversible** back to the exact ordered roles via Euclid's `divmod` algorithm on any CPU.

## 4. Honest Mathematical Boundary

Even two primes (`2` and `3`) generate a set $\{2^a 3^b\}$ that is dense on the 1D real line $\mathbb{R}_{>0}$, so scalar density alone does *not* collapse infinite meaning into 2 dimensions. What a finite set of $K$ primes *does* give is a **$K$-dimensional orthogonal lattice ($\mathbb{Z}^K$)** where every ratio has a unique lowest-terms form—and whenever reality produces a concept orthogonal to the existing $K$ primes (high residual stretch across every axis), the prime sequence naturally opens axis $K+1$.
