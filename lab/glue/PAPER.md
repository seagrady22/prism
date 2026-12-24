# Glue and the problem of distinguishing acceptance criteria with finite observations

Prism Project · Technical report 0.21.0b1 · December 2026 · Preprint

## Abstract

An observed history can agree with several specifications that require different next actions. We study two questions. Which additional examples identify a policy on a finite table? How many point observations certify that a qualifying event is absent? Glue computes a minimum fixed batch and an optimal worst-case adaptive question for finite deterministic policies. For a binary recording, we give a constructive threshold algorithm for excluding at least D changed ticks distributed over at most k runs. The two problems share a constraint. A measurement can resolve only alternatives that predict different observable outcomes.

All 1,820 sets of four distinct binary policies on four labeled questions were enumerated. On 672 sets, adaptive questioning reduced worst-case depth from three to two. A separate enumeration checked 1,097,724 temporal configurations. A learned pair of endpoint rules matched the independent oracle on 96,512 longer examples, yet the rules disagreed about stopping in 20,980. These counts describe finite populations. The objective and the authority that interprets it are external inputs.

## 1. A minimal disagreement

Consider three ticks and a requirement of two changed ticks. A zero records the baseline. An unmeasured value is denoted by a question mark. We have measured only the center.

| History | Tick 0 | Tick 1 | Tick 2 |
| --- | --- | --- | --- |
| Observed | ? | 0 | ? |
| Completion A | 0 | 0 | 0 |
| Completion B | 1 | 0 | 1 |

No compatible completion contains two consecutive ones. Completion B does contain two ones. One further zero at either end excludes both events. A positive reading at an end leaves the other end unresolved.

**The distinguishing question.** Can two changes separated by a return to baseline count together? The same observation history makes this a question about the specification. Sampling the center repeatedly cannot answer it. A system that needs a decision can expose the pair of completions, retain both interpretations and request an authoritative answer.

<!-- page -->

## 2. Finite policies and scoped evidence

Let H be a finite set of proposed policies on a finite set Q of labeled questions. Each h maps every q to a typed answer. A family is a named decision context with its own revision, policy table and evidence source. Families may share questions while assigning them different answers. For accepted observations E, define the surviving set and equivalence relation by

$$
V(E)=\{h\in H:\ \forall (q,y)\in E,\ h(q)=y\},\qquad h\sim g\ \Longleftrightarrow\ \forall q\in Q,\ h(q)=g(q).
$$

A repeated observation is idempotent. Contradictory answers or an empty surviving set raise an error. We identify classes modulo agreement on Q. If two names yield the same vector, a further question in Q cannot distinguish them. This stopping condition says nothing about inputs outside Q.

### Fixed and adaptive plans

For a set S of surviving classes, write P(S) for its unordered pairs. A question covers a pair when their answers differ. A minimum separating batch is the test-cover problem [1]. The beta tests subsets in increasing cardinality, so the first cover is minimal.

$$
F(S)=\min_{B\subseteq Q}\{|B|:\ \forall \{h,g\}\in P(S),\ \exists q\in B,\ h(q)\ne g(q)\}.
$$

An adaptive question partitions S into nonempty branches S(q,y). Restrict the minimum to questions producing at least two branches. The cost of identification with unit query prices and adversarial answers is

$$
A(S)=0\quad (|S|\leq 1),\qquad A(S)=1+\min_q\ \max_{y:S(q,y)\ne\emptyset} A(S(q,y)).
$$

Every decision tree pays for the root and its most expensive child. Conversely, attaching an optimal tree to each branch attains that cost. Induction on the number of classes proves the recurrence. A fixed plan is a feasible adaptive plan, hence A is at most F. Glue memoizes subsets within a call. The worst case remains exponential, so this beta limits both dimensions to 16. It optimizes the exact recurrence. Generalized binary search [2] studies the balanced-split heuristic.

### What can cross a family boundary?

A peer may propose a question ID to break ties between equally good plans. Only observations carrying the requested scope and source label enter E. A digest binds family, revision, authority and the canonical table. The caller must establish provenance and authenticate the source. No digest can establish which objective the family should choose. The implementation performs no network exchange.

<!-- page -->

## 3. An exact census of four-policy tables

Each policy is one of 16 binary vectors on four labeled questions. We enumerate every unordered set of four distinct policies. For each table, an independent checker enumerates fixed subsets and tests decision-tree feasibility by increasing depth. It also simulates each possible target through the beta planner. The largest realized depth must match the independently computed optimum.

| Minimum fixed batch | Adaptive depth | Tables |
| --- | --- | --- |
| 2 | 2 | 972 |
| 3 | 2 | 672 |
| 3 | 3 | 176 |
| Total | | 1,820 |

**Worked example.** Take the policies 0000, 0100, 1000 and 1010. All three informative coordinates are necessary in a fixed batch. Asking the first coordinate leaves a choice between two policies. When the answer is zero the second coordinate separates them. When it is one the third coordinate separates them.

### Independent combinatorial check

Two binary questions are necessary for four distinct answers and three suffice by successively splitting an unresolved class. Temporarily label the four rows. A column is either constant, isolates one row, or splits the rows into two pairs. A balanced column determines one of three unordered bipartitions, each with two possible orientations.

A fixed pair suffices exactly when two distinct balanced bipartitions occur. Of 16 possible columns, ten are unbalanced. Inclusion-exclusion over the three choices of at most one balanced type gives the count below. Every counted matrix has distinct rows, so division by 4! removes row order.

$$
N_{2,2}=\frac{16^4-3\cdot12^4+2\cdot10^4}{4!}=972.
$$

An adaptive depth of two is possible exactly when some column is balanced. Without one, distinct rows require at least three different singleton types. Ignore orientation. The four positions can contain three distinct singleton types plus a constant, three types with one repeated, or four types. Restoring the two orientations per column gives

$$
N_{3,3}=\frac{2^4}{4!}(96+144+24)=176,\qquad N_{3,2}=\binom{16}{4}-972-176=672.
$$

The 96 cases come from four choices of constant position times 24 assignments. The 144 come from four choices of missing type times three repeated-type choices times 12 arrangements. The remaining 24 are permutations. The agreement with enumeration checks the small population exactly. It gives no distribution over actual software tasks.

<!-- page -->

## 4. Excluding a change with a bounded number of runs

Let a binary recording have N ticks numbered 0 through N−1. All positions in Z were observed to be zero. The sensor is exact and the recording is immutable. The alternative is a completion with at least D ones in at most k contiguous runs, with D and k positive integers. The cost is the minimum number of further point readings sufficient to exclude the alternative along the all-zero branch.

Insert outside markers at −1 and N. For neighboring marks a and b the free gap has length g = b−a−1. Let G be the multiset of free gap lengths, sorted in descending order and padded by zeros as necessary.

**Proposition 1.** The maximum number of changed ticks consistent with the readings and the run limit is the sum of the k largest gaps.

$$
C_k(G)=\sum_{i=1}^{k}g_{(i)}.
$$

Each run lies inside one gap, so its union touches at most k gaps. Filling the k largest gaps attains the bound. When the capacity reaches D, truncating the last selected run gives a witness with exactly D ones. A zero certificate is valid precisely when the capacity is less than D.

### The two limiting objectives

One run gives the continuous rule. When k is at least D, any D unseen ticks can realize the event. With U equal to the sum of all gap lengths, the respective minimum numbers of further zero readings are

$$
M_1(G,D)=\sum_{g\in G}\left\lfloor\frac{g}{D}\right\rfloor,\qquad M_{k\geq D}(G,D)=\max(0,U-D+1).
$$

Disjoint D-blocks in each gap each require a reading. Observing every Dth free position from the start of each gap attains the lower bound. At the other extreme a reading removes at most one available tick, and any set leaving only D−1 unseen positions suffices.

### Shortest history separating adjacent limits

**Proposition 2.** The shortest recording on which stopping differs for k and k+1 has length 2k+1, allowing the threshold to vary. A difference requires at least k+1 positive gaps, hence at least k separating zeros. Alternating k+1 unread positions with k measured zeros attains this bound with D = k+1. The first instance is the three-tick example on page 1. For k from one to five, exhaustive search found lengths 3, 5, 7, 9 and 11.

An exclusion plan is conditional on continued zero observations. Finding a one invalidates this branch. It can take additional observations to decide whether the duration requirement is met.

<!-- page -->

## 5. Exact construction for intermediate run limits

**Theorem.** A threshold search with a greedy allocation at each threshold minimizes the additional all-zero readings. The construction uses the standard sum-of-largest-components reformulation [3]. A subscript plus denotes the positive part, max(0,x). For residual gaps H after the new readings,

$$
C_k(H)=\min_{t\in\mathbb{Z}_{\geq0}}\left(kt+\sum_{h\in H}(h-t)_+\right).
$$

For any t, each of the k largest terms is at most t plus its excess. At the kth largest length, including zero padding, equality holds. Thus a feasible certificate has some integer threshold t between zero and the floor of (D−1)/k.

### Proof of the allocation rule

For a fixed threshold, placing p new zeros in an original gap of length g leaves p+1 subgaps of total length g−p. Their combined excess above t has minimum

$$
E_t(g,p)=\max\{0,\ g-t-p(t+1)\}.
$$

The subgaps can absorb at most (p+1)t ticks without excess. Cut after each t free ticks until p cuts have been made or the remainder has at most t ticks. Additional zeros cannot increase the excess. Only the productive cuts are needed.

The required reduction from the initial excess is

$$
R_t=\max\left\{0,\ kt+\sum_{g\in G}(g-t)_+-(D-1)\right\}.
$$

A gap supplies successive reductions of size t+1, possibly followed by one smaller positive residue, then zeros. These are nonincreasing. Take full reductions first, then the largest remaining residues until their sum meets the target. The order respects the prerequisite cuts in each gap. No equal-size selection has greater reduction, so no smaller selection can meet the target. Minimizing this count over feasible thresholds proves the theorem. On the all-zero path adaptive observations supply no alternative answer on which to improve the bound.

### Example and complexity

Take gaps of lengths 3, 3, 3 with D = 5. The minimum costs for one, two, three and unrestricted runs are respectively 0, 2, 3 and 5. For two runs, cutting the centers of two gaps leaves lengths 3, 1, 1, 1, 1. The two largest sum to four.

For m positive gaps and T candidate thresholds, the scan uses O(T m log(m+1)) time and O(m) auxiliary storage after sorting the observations. The implementation represents regular probe sequences by start, step and count. It rejects intermediate scans above two million threshold-gap pairs. The direct endpoint formulas bypass that limit.

<!-- page -->

## 6. Computational checks and limits

**Endpoint synthesis.** For each length 1 through 7, enumerate the measured-zero mask and every duration 1 through N+1. For each of 1,792 inputs, enumerate compatible completions and further measurement subsets. Search expressions on neighboring timestamps a,b, duration d and one, with up to three additions, subtractions or integer divisions and one sum, minimum or maximum reduction. For cumulative cost a second search uses the learned capacity, d, zero, one and up to three arithmetic or min/max operators. It merges terms agreeing on all training inputs, an example of observational equivalence reduction [4].

The first matches were the largest gap, the sum of per-gap integer quotients, the sum of gaps, and U−min(U,D−1). On the 96,512 length 8 through 12 cases both endpoint predictors agreed with the oracle. The stopping decisions differed on 20,980 cases and budgets on 36,127. These are overlapping counts. The conjecture that equal capacities imply equal budgets for a single gap failed on 645 of 3,240 cases with at most one free interval. One center measurement splits a gap of three but cannot exclude two separated changes.

**Independent oracle.** For an unread mask M, enumerate feasible binary words and propagate their maximum weights to supersets. Define B(M) to be zero if its capacity is below D. Otherwise B(M) is one plus the minimum B after clearing one unread bit. This recurrence tries every next observation without using gap arithmetic. A second direct completion check covers lengths through seven.

**Why the objective matters.** For any fixed mask the continuous and cumulative stop decisions disagree exactly when the largest gap is smaller than D and D is at most U. The number of separating thresholds for that mask is therefore U minus its largest gap. This gives a second check on the census without computing a single query plan.

$$
\sum_{N=8}^{12}\sum_{Z\subseteq\{0,\ldots,N-1\}}\left(U(Z)-\max(G(Z)\cup\{0\})\right)=20{,}980.
$$

| Checked population | Cases |
| --- | --- |
| N = 1 through 12, every mask, D = 1 through N+1, k = 1 through N | 1,097,724 |
| Interior limits with 1 < k < N | 901,120 |
| Interior limits with positive budget and k < D | 65,488 |

The implementation matched every bound and minimum. Every returned schedule excluded the target upon zero responses. Every positive witness had D unread ones in at most k runs. The latter rows are nested subsets. Many cases are trivial. Repeated configurations are dependent, and no significance tests or speedup claims follow.

**Scope.** This is a deterministic replication of previously explored endpoints and an investigator-derived extension. The grammar, objectives and admissible evidence were supplied. The solver did not invent the meaning of a run or the value of missing data. Noise, time-varying baselines, query costs, incorrect authorities and incomplete hypothesis classes remain open.

<!-- page -->

## 7. From an example to an evidence request

Suppose two channels A and B have always agreed. The only observations are that the pair (0,0) was rejected and (1,1) was accepted. The Boolean discovery adapter fits projections and pairwise conjunctions and disjunctions. All four policies below survive. Each question retains the identity of its channels.

| Input (A,B) | A | B | A AND B | A OR B |
| --- | --- | --- | --- | --- |
| (0,0) declared | 0 | 0 | 0 | 0 |
| (0,1) proposed | 0 | 1 | 0 | 1 |
| (1,0) proposed | 1 | 0 | 0 | 1 |
| (1,1) declared | 1 | 1 | 1 | 1 |

The two proposed rows identify the policy. If an authorized source accepts (0,1), B and the disjunction remain. A rejection of (1,0) then selects B. The same evidence sent under another family's scope leaves its four candidates intact. Unordered readings would collapse the two useful questions.

The distinction between competing objectives and competing observations is central. A measurement answers a question about the recording. A policy response answers a question about the applicable criterion. The finite planner can request either, provided the answer space is specified. An external authority remains necessary when the criterion is normative.

### Reproduction and provenance

Use the [versioned source](https://github.com/seagrady22/prism/tree/v0.21.0b1/lab/glue) with Python 3.10 or later. Run the following from the repository root in an isolated environment. The numerical experiment requires only the standard library and the Prism package. The [expected output](https://github.com/seagrady22/prism/blob/v0.21.0b1/lab/glue/counts.json) is checked separately and never read by the solver.

~~~
python -m pip install --no-deps prism-tokens==0.21.0b1
python lab/glue/reproduce.py
prism glue witness 1
~~~

Prism Project technical preprint. The implementation, computational checks and exposition were developed with AI assistance. All examples are synthetic. No peer review or priority claim is implied.

### References

[1] K. M. J. De Bontridder et al. [Approximation algorithms for the test cover problem](https://doi.org/10.1007/s10107-003-0414-6). Mathematical Programming 98, 477–491 (2003).

[2] R. D. Nowak. [The geometry of generalized binary search](https://doi.org/10.1109/TIT.2011.2169298). IEEE Transactions on Information Theory 57, 7893–7906 (2011).

[3] W. Ogryczak and A. Tamir. [Minimizing the sum of the k largest functions in linear time](https://doi.org/10.1016/S0020-0190%2802%2900370-8). Information Processing Letters 85, 117–122 (2003).

[4] A. Albarghouthi, S. Gulwani and Z. Kincaid. [Recursive program synthesis](https://doi.org/10.1007/978-3-642-39799-8_67). Computer Aided Verification, LNCS 8044 (2013).
