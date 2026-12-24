# Prism 21j (0.21.0b9)

## How many witnesses are enough?

**Three live readings corrected all 256 decisions.** In a synthetic replay of the failed [21i alignment](release-0.21.0b8.md), seven witnesses repeated one incorrect reading and two supplied the correct bit. Voting by headcount inverted every decision. [Glue](glue.md#corroborate-a-reading-across-witnesses) selected witnesses a, c and f, received 1, 0 and 0, and recovered all 256. This includes the first incorrect reading, so it required two additional questions.

Establishing the answer and identifying every erroneous report had different costs. With ordinary history, three replies settled the answer while leaving 877 possible source partitions. With records of three controlled events, the same replies also identified all seven witnesses relaying the erroneous bit. No witness was labeled with its origin, its reliability or the right answer in the request.

## What is given

This study adds synthetic witness observations to the earlier example. It assumes a stable source per witness, exact relaying on observed events, a common event axis and at most f distinct sources wrong on one binary question. Any number of witnesses can relay a single source. The upper bound f is supplied independently. These are structural assumptions. Distinct sources need not be statistically independent or immune to common failures.

In the principal trial f = 1. Each witness has three previous readings. The following table reveals the evaluator's assignment after the fact.

| Witnesses | Historical trace | Live bit |
|---|---|---:|
| a, b, d, e, g, h, i | 010 | 1 |
| c | 100 | 0 |
| f | 001 | 0 |

The passive trial uses these traces alone. The controlled trial also specifies that at most one origin could have produced a positive reading in each historical column. Co-responses to such an event force a shared origin. The calibration premise provides valuable extra information. In an ordinary log, equal histories could arise by coincidence.

The original eight-sensor panel, seed 721, complete binary projection assumption and local predictions come from 21i. The alignment engine first proposes its distinguishing question about v7 at e0. The witness procedure addresses that single bit. The evaluator then reconstructs the panel and checks the resulting rule against all 256 binary words. These are exhaustive consequences of a single binary choice. They are not 256 independent tests of source reliability.

## A finite inference rule

Take the transitive closure of certified co-responses. Form an undirected graph G on the resulting groups. Two vertices are adjacent when they disagree on an observed historical event. Missing entries supply no constraint. Adjacent vertices must represent different origins. An absent edge permits both possibilities.

Let S₀ and S₁ be the vertices reporting 0 and 1 on the live question. The minimum number of origins consistent with a set S of same-bit reporters equals the chromatic number χ of its induced graph. A common origin cannot contain an edge. Conversely, within each color class all observed bits agree wherever both are known, so a single historical sequence can realize the class.

A proposed truth b is possible exactly when

```text
χ(G[S(1 − b)]) ≤ f.
```

Here the subscript means the witnesses reporting the opposite of b. The empty graph needs zero colors. If both bits are possible, the evidence is incomplete. If neither is possible, the observations contradict the model. If exactly one bit survives, the planner returns it and a smallest subset of observed supporters that rules out its opposite. This is a conditional certificate. It cannot verify the premises.

For c and f, the two zero reports disagree in earlier history. They require two different origins. With at most one wrong origin, they cannot both be wrong.

### Minimizing questions

A question reads one as-yet unobserved group. The target outcome is whatever polling all groups would establish under the model, including an unavoidable unknown. Stop on a forced bit, or when even giving all remaining witnesses to either side cannot force an answer. Otherwise, for a partial state s, compute

```text
D(s) = 1 + min over unasked i of max(D(s with i = 0), D(s with i = 1)).
```

Terminal depth is zero. The planner memoizes partial assignments and graph coloring checks during a call. When the already queried groups can be extended to 2f+1 mutually separated groups, polling that set achieves the minimax lower bound. An adversary can keep both counts at most f through 2f answers. The next answer forces a decision. The general search handles graphs where this shortcut is unavailable.

There were three distinct minima in the original case.

| Objective | Passive history | Controlled history |
|---|---:|---:|
| Smallest supporting replies in hindsight | 2 | 2 |
| Fewest live questions guaranteeing a decision in the worst case | 3 | 3 |
| Smallest set proving the answer and every wrong witness on this transcript | 9 | 3 |

The planner minimizes the second row. The third was measured in a separate post hoc enumeration of hidden partitions, possible wrong origins and subsets of the realized replies. After three passive replies, 877 partitions and 64 different sets of wrong witnesses remained possible. Each unasked witness with trace 010 might independently have been correct. On obtaining all nine replies, all seven wrong reporters must share the sole wrong origin. With controlled history, a single positive event already tied all seven together. The supplied three historical events cost 27 archived readings. Their acquisition was outside the live-question optimization.

## Independent checks and failure cases

* A separate oracle enumerated set partitions and assignments of truth and error without using the planner's coloring test. It compared the answer, optimal remaining depth and selected question across all 75 labeled graphs of sizes one through four, with bounds 0 through min(2, n). All 16,260 partial states across 224 graph and bound combinations agreed.
* A five-vertex cycle with one possible faulty source has 22 feasible full transcripts. The oracle checked all 243 partial states. A fixed batch requires five witnesses. Adaptive questioning requires at most four. Ask two neighbors first. If they disagree, ask the vertex opposite that edge, then the neighbor between that vertex and the endpoint with the opposite answer.
* Without historical differences, even the full nine reports cannot distinguish which value has been copied. Glue returns unknown. A deliberately corrupted trace makes a second relay appear separate. The false corroboration inverts all 256 decisions again. Changing the relay assumption can defeat the entire check.

### Randomized hidden sources

The verifier used 128 additional panels, alternating one and two faulty origins. Each had 2f+1 origins, one to three extra relays, shuffled witness assignments and both truth values. The same assignments were tested with three types of history. The ordinary condition used eight random binary events per origin. The sparse version independently hid readings with probability 0.4. The calibrated condition used one exclusive pulse per origin in random order. It recovered the exact groups in all 128 cases.

| Condition | Correct | Wrong | Unknown | Live calls out of 761 | Historical readings |
|---|---:|---:|---:|---:|---:|
| Calibrated | 128 | 0 | 0 | 464 | 3,167 |
| Ordinary | 126 | 0 | 2 | 468 | 6,088 |
| Sparse | 98 | 0 | 30 | 501 | 3,638 |

These matched-model tests quantify the effect of evidence loss. They provide no field estimate of independent failure rates.

## Compute including discovery

Process CPU in milliseconds, median of nine trials after warmup on macOS ARM64 with CPython 3.13.15. Each trial starts from the scrambled panel. Strategy order rotates. Full polling uses the same robust final check as adaptive polling. Both construct the initial question and scope. A third baseline asks one representative of every group certified by calibration.

| History and reply work | All nine | Adaptive | One per certified group | Adaptive saving vs all |
|---|---:|---:|---:|---:|
| Passive, stored bit | 1.929 | 2.021 | — | −4.8% |
| Passive, reconstruct | 10.757 | 5.059 | — | 53.0% |
| Controlled, stored bit | 1.892 | 1.962 | 1.886 | −3.7% |
| Controlled, reconstruct | 10.807 | 4.976 | 4.834 | 54.0% |

Live calls fell from nine to three, or 66.7%. For reconstruction each contacted witness independently recomputes its local rule from 128 records, then tests the two possible completions. The timer includes the alignment proposal, reading history, graph construction, policy search, each invocation of the planner, witness computation, applying the resulting bit and recursive inference. It excludes fixture generation, historical data acquisition, independent assertions and network costs. No model tokens or energy were measured.

With inexpensive lookups the planner cost more CPU than full polling. With controlled history a simple batch of three representatives was slightly faster than adaptive selection on this case. The large saving came from avoiding redundant expensive work. Savings depend on how witnesses compute and whether they already share cached results.

## Reproduce

Download all three scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b9). Run them independently in a clean Python environment with assertions enabled.

```sh
python -m pip install "prism-tokens==0.21.0b9"
python verify-21j.py
python lineage-21j.py
python measure-21j.py
```

The feature is local and opt-in, with no new runtime dependencies. The exact search is exponential and limited to nine witnesses. Windows qualification remains open.
