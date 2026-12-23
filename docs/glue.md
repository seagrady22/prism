# Glue in Prism 0.21.0b1

Glue is an experimental local planner. It helps a team find a question that separates competing interpretations of its acceptance criteria. Run it with Python 3.10 or later. It requires no model, credentials or network.

## Let Glue propose a question from a partial history

Save these observations as `history.ac`. So far the sensors have always agreed.

```text
domain sensors
law past
    for a in [false, true]
    for b in [false, true]
    where a == b
    expect accept = a
```

```sh
prism glue ac history.ac --discover --family receiver --revision v1 --authority bench > request.json
prism glue plan request.json
```

Four policies fit. Accept the first reading, the second, either, or both. The first question is whether to accept when A is false and B is true. The second reverses the readings. No measurement of another matching pair will separate the four.

In Python the caller can supply a scoped answer and replan.

```python
from pathlib import Path
from prism.glue import discover, plan

request = discover(Path("history.ac").read_text(encoding="utf-8"),
                   family="receiver", revision="v1", authority="bench")
before = plan(request)
question = before["next"]
assert question["id"] == "q2"
# Simulated independent observation. The caller must establish its origin.
answer = dict(scope=question["scope"], source="bench", id=question["id"], answer=True)
after = plan(dict(request, evidence=[answer]))
assert after["survivors"] == ["a or b", "b"]
assert after["next"]["id"] == "q3"
```

Discovery accepts one to four Boolean inputs and one Boolean output. It fits input projections and pairwise AND/OR functions. It neither searches arbitrary programs nor guarantees the desired policy lies in this class. With `--discover` omitted, each output column is a named candidate and each declared input is a question. Supply the complete candidate table yourself in this mode. Exact numeric values must be integral. A proposed answer never becomes a verified AC automatically.

## Supply your own hypotheses

```json
{
  "family": "dispatch",
  "revision": "v1",
  "authority": "reference",
  "questions": [
    {"id":"lost","prompt":"One of two items is missing. Did delivery succeed?",
     "answers":{"sent":true,"received":false}}
  ]
}
```

Use `prism glue plan` on this JSON or pass it as `request` to the SPL guest tool `prism_glue`. The guest tool runs the same finite planner in memory. It sends no messages and accesses no external sources.

- Supply 1–16 named questions and 1–16 policies, with identical policy names on every row. Answers are strings, integers or booleans. Zero and false are distinct. Labels must be nonempty and at most 256 characters. The CLI accepts regular input files up to 256,000 bytes. AC input is limited to 64,000 characters.
- The caller owns authentication, consent and the meaning of an answer. The scope digest identifies the family, revision, authority and canonical table. It cannot authenticate a sender. Increment the revision when the meaning of data, coordinates or instruments changes.
- Append records with `scope`, `source`, `id` and `answer` to the optional `evidence` list. Duplicates count once. Other sources or scopes are ignored and counted. Contradictory in-scope answers and an empty surviving set raise errors. Up to 256 records are accepted.
- A peer may suggest question IDs via `suggestions` (up to 16). This changes only tie order. Reusing an answer from a different family cannot eliminate a local candidate.
- `fixed` is a minimum batch of unit-cost questions. `worst_case` is the optimal adaptive depth. Ask `next`, append its independently established answer and plan again. Equal signatures remain in the same `classes` entry. A status of `agree_on_table` means all remaining policies agree on the supplied rows. Untested rows remain open. Scope the cache to the evidence as well as the request.
- Both optimization problems can grow exponentially. The implementation bounds the finite table and memoizes the adaptive subproblems during a call. It has no persistent state.

## Check a temporal guarantee

```sh
prism glue witness 1
prism glue window 11 5 --runs 2 --zeros 3 7
```

The witness command returns a shortest history separating at most k runs from at most k+1. In the second example a recording has 11 integer positions, indexed from zero. Positions 3 and 7 were measured at baseline. A change must occupy at least five ticks in at most two uninterrupted runs. A compatible event can still occupy six ticks. Two additional zero readings, for instance at 1 and 5, exclude every qualifying event. If only one run counts, zero extra readings suffice. If any number of runs counts, omit `--runs` and the cost rises to five.

The Python call is `window(11, 5, [3, 7], runs=2)`. Each plan entry means `start + j * step` for `0 <= j < count`. Each witness interval includes its start and excludes its end. Repeated zero positions are deduplicated. Use positive integers up to 2^63−1 and at most 100,000 zero positions. Intermediate run budgets have a 2,000,000 threshold-gap work limit. The endpoints have direct formulas.

These bounds assume exact point readings from a single unchanged finite recording. The plan applies along the all-zero path. On a hit, stop using it. A single hit establishes a change and may leave its duration unresolved. Noise, unknown baselines and probabilistic objectives require a new model.

See the [mathematical report](https://github.com/seagrady22/prism/blob/v0.21.0b1/lab/glue/PAPER.md) and [reproduction](https://github.com/seagrady22/prism/tree/v0.21.0b1/lab/glue).
