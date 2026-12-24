# Glue in Prism 0.21.0

Glue is an experimental local planner. It helps a team find a question that separates competing interpretations of its acceptance criteria. Run it with Python 3.10 or later. It requires no model, credentials or network.


## Probe boundaries & scaffold AC guards

Use `prism.glue.probe_boundaries(predicates, ac_source=..., domain_cases=...)` to stress Python predicate adapters against adversarial `NaN`, `±Inf`, `bool`-as-`int`, CRLF/NUL/Unicode, and negative-`Decimal` vectors before trusting boolean `.ac` proofs.

Use `prism.glue.scaffold(traps_request, admin_name=..., admin_phone=..., module_name=...)` (or `prism glue scaffold request.json --out-dir DIR`) to emit a zero-dependency runtime guard module (`evaluate_or_halt`, `CallAdminHalt`, Mermaid call-stack graph, `render_red_banner_html`), an executable `pytest` suite (`xfail(strict=True)` on unsettled stubs), and an AC → Requirements Jump-Branch Map. See [0.21.0 release notes](release-0.21.0.md) and [21z2 beta notes](release-0.21.0b11.md).

## Cap recursion with Height-2 `step` and `traps` (`21z`)

Wrap any of the nine Glue methods (`plan`, `refine`, `memory`, `adapt`, `bridge`, `align`, `corroborate`, `recursive`, `delegate`) behind `prism.glue.step(request)` for one uniform return contract: `RESOLVED`, `ASK`, or `ESCALATE`, paired with an explicit `assumptions` ledger and hard `max_synthesis` cap (`halt_to_human=true` and `banner="RED_CALL_ADMIN"` on authoritative contradictions, unobservable cutoffs, fault-budget violations, or exhausted reframing budgets).

Run `prism.glue.traps(request)` (or `prism glue traps request.json`) over 1–32 `.ac` contracts before code generation to light up every `unsettled_ac_stub`, `contradiction_guard`, and `named_operational_escalation` with PII-safe diagnostic fields. See [21z release notes](release-0.21.0b10.md).

## Corroborate a reading across witnesses

A device, two dashboards and a colleague may all relay the same sensor. How many readings do you really have? The experimental `glue.corroborate` function plans one question at a time. It uses previous disagreements to distinguish sources. Only a caller-verified exclusive event lets it positively link witnesses from history.

```python
from prism import glue

# Each calibration event had at most one positive source.
# The instrument and dashboard both responded to the first event.
request = dict(family="meter", revision="run-4", question="event-42/high",
               history={"a": "100", "b": "100", "c": "010", "d": "001"},
               exclusive=[0, 1, 2], faults=1, evidence=[])
# This simulated lookup stands in for live observations obtained by the caller.
readings = {"a": 1, "b": 1, "c": 0, "d": 0}
report = glue.corroborate(request)
while report["status"] == "ask":
    q = report["next"]
    request["evidence"].append(dict(q, answer=readings[q["source"]]))
    report = glue.corroborate(request)
assert report["status"] == "resolved" and report["answer"] == 0
assert report["certificate"] == ["c", "d"]
assert report["rejected"] == ["a", "b"]
```

Use `prism glue corroborate request.json` or the `corroborate` action of the SPL guest tool `prism_glue` (response under `corroboration`). The calls are stateless. No message is sent automatically.

### Preconditions

* Each of 1 to 9 named witnesses faithfully relays one stable origin. All histories share the same ordered event axis, with 0 to 4,096 characters each. Use `0`, `1` or `?` for missing. Two witnesses that disagree on a common event must have different origins under this assumption.
* `exclusive` is an optional list of zero-based event positions. Supply only independently verified events at which **at most one origin could have emitted 1**. Witnesses positive together on such an event must share an origin. Links are transitive. Inconsistent linked histories raise a validation error. Ordinary matching histories can still come from distinct sources.
* `faults` bounds the number of distinct origins that could be wrong on this question. Set it using external knowledge. An underestimated bound, changed source or defective relay can produce a confident wrong result. Distinct origins can also share the same cause of failure. The procedure does not establish statistical independence.
* Bind `question` to a particular observation. For a question from `glue.align`, include its scope, event and leaf. Preserve the original alignment question separately. Append an independently obtained integer 0 or 1 to each returned packet as `answer`. The scope digest detects mismatched inputs. The caller must verify who responded and whether these premises hold.

### Reading a result

`groups` lists the components linked through exclusive events. Singletons may still share an origin. Each pair in `separated` identifies groups with incompatible histories by their first names. `ignored` counts stale, misaddressed or unknown-source records. Exact repeats add no support.

* `ask` gives the next source. `worst_case` counts remaining live readings in an optimal worst-case policy, including the next one. A value of zero can mean there is nothing more to learn from these witnesses.
* `resolved` includes the bit and a smallest supporting subset of the observed replies in `certificate`. `rejected` includes the witnesses who returned the other bit and their linked group members. The error applies to this one question.
* `unknown` means that even the remaining replies cannot establish the bit. Obtain different evidence or independent calibration.
* `conflict` means the supplied readings contradict a verified link or exceed the assumed fault bound under both bit values. Recheck the premises.

For 21i alignment, only after verifying the assumptions and receiving a resolved result, supply `dict(original_question, answer=report["answer"])` to the alignment caller as a new evidence row. The caller is responsible for authorizing that source. The two scopes are distinct. See [21j methods, exhaustive checks and timing](release-0.21.0b9.md).

## Align streams before combining them

Two devices can each predict every reading correctly while disagreeing about which event a reading belongs to. Pass a panel and candidate marker fields to `glue.align`. The first leaf supplies the reference event order. Each field contains a list of short, nonempty strings for each leaf, in that leaf's local order. Here the day repeats and the slot repeats. Only their combination identifies an event.

```python
from prism import glue

panel = dict(family="equipment", revision="A", events=["e0", "e1", "e2", "e3"],
             leaves=[dict(name="meter", observed="1100", predicted="1100"),
                     dict(name="relay", observed="1100", predicted="0100")])
markers = dict(day={"meter": list("aabb"), "relay": list("abab")},
               slot={"meter": list("0101"), "relay": list("1100")})
result = glue.align(dict(mode="markers", panel=panel, markers=markers))
assert result["status"] == "resolved"
assert result["keys"] == {"relay": [["day", "slot"]]}
assert result["panel"]["leaves"][1]["observed"] == "0101"
session = glue.RecursiveGlue(rotate="auto")
checked = session.observe(result["panel"])
assert checked["errors"]["relay"] == 1
assert session.observe(result["panel"])["work"]["reused"] == 3
```

Supply one to four fields. Glue searches combinations in increasing size, keeping one smallest key per distinct permutation for each leaf. A key must be unique on both sides with exactly the same values. An unmatched leaf gives `unmatched`. If every leaf has a match but legal keys disagree on order, the result is `ambiguous`. Both leave `panel` empty. Check that the markers actually refer to shared events. A consistent but mislabeled key can pass. Recheck each new snapshot before updating a session. Keep the session unchanged whenever alignment is unresolved.

### Controlled experiments without markers

Use `mode="coverage"` only for a known experimental design. Each projection omitting one leaf must contain all binary combinations exactly once, at most one leaf may be reordered, and local predictions and observations must agree. The event IDs describe the intended order. These assumptions are strong enough to infer possible value tables. Equal readings can still trade places.

```python
from prism import glue

bits = ["0011", "0101", "0011"]
panel = dict(family="calibration", revision="A", events=list("abcd"),
             leaves=[dict(name=str(i), observed=b, predicted=b) for i, b in enumerate(bits)])
request = dict(mode="coverage", panel=panel, authority="reference", evidence=[])
# This separate instrument is simulated for the example only.
instrument = {"0": "0011", "1": "0101", "2": "0110"}
report = glue.align(request)
while report["status"] == "ask":
    q = report["next"]
    bit = instrument[q["leaf"]][panel["events"].index(q["event"])]
    request["evidence"].append(dict(q, answer=int(bit)))
    report = glue.align(request)
assert report["status"] == "resolved"
assert report["panel"]["leaves"][2]["observed"] == "0110"
```

Each hypothesis identifies the changed leaf, its proposed bit string and the number of changed cells. An unchanged hypothesis uses null for the leaf and values. `ask` requests a cell that separates the surviving possibilities as evenly as possible. Append the returned fields and a verified integer answer of 0 or 1. Check the authority independently. The scope digest detects stale inputs and does not authenticate evidence. `ignored` counts rows with mismatched source or scope. `incompatible` means the design admits no repair. `conflict` means accepted readings eliminate every repair. Use only a `resolved` panel. Never use this mode to fill ordinary gaps in sampled data.

Run either request through `prism glue align request.json` or SPL guest action `align` on `prism_glue` (result under `alignment`). Both are stateless. The Python session option `rotate="auto"` tries exact reuse first and chooses a scan or an event index for each remaining join. Its `work` includes `scans` and `indexes`. The default remains `rotate=True`. See [21i assumptions, cost model and tests](release-0.21.0b8.md).

## Discover missing combinations recursively

A gate follows a switch during routine work. A second crew works in an alternate mode where the gate does the opposite. Each instrument predicts its own reading correctly. The first crew never sees evidence that the mode matters. The following example gives Glue the first crew's records and then the combined records.

```python
from prism import glue

def panel(switch, gate, mode):
    leaves = [dict(name=name, observed=bits, predicted=bits)
              for name, bits in [("switch", switch), ("gate", gate), ("mode", mode)]]
    return dict(family="controller", revision="policy1",
                events=[str(i) for i in range(len(mode))], leaves=leaves)

session = glue.RecursiveGlue()
home = session.observe(panel("01", "01", "00"))
combined = session.observe(panel("0101", "0110", "0011"))
assert not any(combined["errors"].values())
assert len(combined["candidates"]) == 4
assert any(item["values"] == {"switch": 0, "gate": 1} and item["event"] == "2"
           for item in combined["refuted"])
```

The original study and the new records use the same policy revision. The new observations refute two apparent constraints on the switch and gate, and the assumption that mode stays at zero. All four remaining gaps involve the mode. They suggest asking whether the gate should follow the switch in one mode and invert it in the other. Sampling alone can produce the same gaps. Confirm the proposed condition with the responsible authority.

### Inputs and interpretation

The example copies already checked readings into both strings for brevity. In a real test supply independent predictions. The discovery engine uses observations only. Each leaf's `errors` counts disagreements between its predicted and observed strings. High local accuracy cannot establish that two streams are correctly aligned.

* Supply a family, revision, one ordered list of 1 to 4,096 distinct event IDs and 2 to 12 uniquely named leaves. Each leaf has a name and two binary strings of exactly that length. Position i in every string must refer to event i. Join the sources before calling Glue. A missing observation is not a zero.
* Each `candidate` describes one combination of literal values that never occurred, although every version with any single literal removed occurred. The level is zero for a single leaf. Higher numbers give the height of the smallest subtree containing the combination. The implementation halves the input list recursively. Reordering the leaves can change the meeting level.
* `refuted` lists earlier candidates contradicted by the current records, with the first matching event ID. It compares only the immediately preceding observation in this session with the same family, revision and ordered leaf names. Losing minimality alone does not count as a refutation.
* `RecursiveGlue(rotate=True, memoize=True)` indexes the opposite side of each join and reuses unchanged subtrees. Set either flag to false to disable it. The cache uses exact observation masks and requires an unchanged ordered event list. New events trigger a rebuild. Predictions are scored afresh even when observations match. The index can cost more than a scan on small, dense inputs. Use a separate session per concurrent stream. Call `clear()` to forget both the cached masks and previous claims. Treat the masks as sensitive observations.
* `work` counts constructed and reused nodes, joins with an index, direction swaps and pairs passed to explicit comparison. The last count has different costs across strategies. It excludes index construction, summary formation and result assembly. Use timed comparisons for compute savings.

For a single snapshot use `glue.recursive(request)`, `prism glue recursive request.json` or the `recursive` action of the SPL guest tool `prism_glue`. These calls keep no history. A Python session is required for reuse and refutations.

See [21h methods, controls and timing](release-0.21.0b7.md) for the synthetic depth tests and what becomes invisible under lossy summaries.

## Delegate a measurement

An agent can receive an open question through `Seat("ask", ...)`. It needs an identifier and prompt, plus the usual family, authority and revision. The receiving application chooses its own tools. The optional Python function `glue.delegate` handles one concrete problem. It looks for a measurement whose threshold separates accepted from rejected events. This example keeps every callback in process.

```python
from itertools import product
import json
from prism import glue

fields = ["left", "right", "extra"]
rows = [list(r) for r in product(range(4), repeat=3)]
batch = dict(family="events", revision="batch1", authority="review",
             fields=fields, rows=rows, labels=[a+b >= 4 for a,b,_ in rows])

def instrument(fn):
    def answer(packet):
        if packet["kind"] == "profile":
            pairs = product(packet["axis"], repeat=2)
        else:
            if packet["revision"] != "batch1" or packet["count"] != len(rows):
                raise ValueError("unavailable batch")
            i,j = map(fields.index, packet["fields"])
            pairs = ((r[i],r[j]) for r in rows)
        return dict(ticket=packet["ticket"], values=[fn(a,b) for a,b in pairs])
    return answer

peers = {"lab1": instrument(max), "lab2": instrument(lambda a,b: a+b)}

def receive(packet):
    if packet["question"]["id"] != "explain":
        return "unknown"
    result = glue.delegate(batch, peers=peers)
    return json.dumps(result["rule"]) if result["rule"] else "unknown"

question = dict(family="client", authority="review", revision="batch1", id="explain",
                prompt="What distinguishes accepted events from rejected ones?")
seat = glue.Seat("ask", question, router=lambda p,n: ["events"],
                 peers={"events": receive}, budget=2)
advice = seat.consult(question)
rule = json.loads(advice["suggestions"]["events"])
assert rule == dict(source="lab2", fields=["left", "right"], operator=">=", threshold=4)
assert seat.consult(question)["calls"] == 0
```

The first hop goes to the host-selected receiver. Its handler maps the question to a task. Glue discovers the next hop using the observations and the registered instruments. No natural-language interpretation, model download, storage or network transport is built in. The existing SPL guest action `consult` can use an attached open seat. Its host decides whether to run a measurement search. Ask replies are short scalar suggestions. A repeated ticket is cached on the same seat. Use a new revision when the underlying information changes.

### Measurement contract

Supply one immutable ordered batch with 1 to 6 distinct field names, 1 to 8,192 rows of signed 64-bit integers and one Boolean label per row. Set `family`, `authority` and `revision`. Register up to eight distinct peer callbacks. Each represents a deterministic function of two integers and must have authorized access to the same revision in the same row order. A real host must enforce access, verify provenance, set timeouts and protect sensitive values.

1. If a single field separates both classes, return a local hypothesis without consulting peers. A single observed class yields `insufficient`.
2. Otherwise the default `probe` strategy visits peers by name. A `profile` request contains a ticket and the axis 0 through 7. Return the ticket and 64 integer values in row-major order, with the first input varying slowest. Glue tests ordered pairs of distinct fields against the overlapping part of the data. An absent or invalid profile rules out nothing.
3. A `measure` request contains a ticket, revision, count and two field names. Return the ticket and one integer per row in the original order. The outgoing packets contain no labels or raw event rows. Measurement replies can reveal data. Ticket matching detects stale replies and provides no authentication.
4. Return the first fully separating rule or abstain. `serial` skips profiling. `all` skips profiling and continues through the whole directory after a match, retaining the first fit. A budget from 0 to 248 limits instrument calls separately from the seat budget. With one remaining call Glue reserves it for a measurement. The report counts profiles, full measurements, failed replies and eliminated pairs. `budget` means the search ended early without a rule. `unknown` also covers unavailable tools. Inspect `failed` before interpreting the result.

The returned threshold is provisional. A proxy field can fit all past data and fail later. The family directory, input representation, threshold search and grid are supplied. See [21g experiments and limitations](release-0.21.0b6.md) for the proof of the filtering rule, timing comparisons and failed controls.

## Ask another family for one observation

A controller needs to know whether to continue. Two explanations say yes and disagree about a diagnostic detail. The third says no. Asking about the detail can waste a call. In this example one instrument can answer the useful question.

```python
from prism import glue

request = dict(
    family="controller", revision="v1", authority="host",
    goals={"stop": False, "run1": True, "run2": True},
    questions=[
        dict(id="mode", source="console", prompt="Is mode 2 selected?",
             answers={"stop": False, "run1": False, "run2": True}),
        dict(id="ready", source="meter", prompt="Is the ready signal on?",
             answers={"stop": False, "run1": True, "run2": True}),
    ])
plan = glue.bridge(request)
q = plan["next"]
assert q["source"] == "meter" and plan["worst_case"] == 1

seat = glue.Seat.for_bridge(request, peers={"meter": lambda packet: True})
advice = seat.consult(request)
assert advice["suggestions"] == {"meter": True}
assert glue.bridge(request)["status"] == "ask"

# Here the host supplies an independently checked meter observation.
row = dict(id=q["id"], source=q["source"], scope=q["scope"], answer=True)
done = glue.bridge(dict(request, evidence=[row]))
assert done["outcome"] is True and done["survivors"] == ["run1", "run2"]
```

Save the request dictionary as JSON for `prism glue bridge request.json`. The SPL guest action `bridge` on `prism_glue` returns the same report. An attached bridge seat can use the existing `consult` action for advice. The host owns any transport, timeouts, cost limits and source verification. No provider is contacted by default.

### How to read a bridge

* Supply 1 to 16 explanations that fit local evidence. Give each a scalar goal and its predicted answer for each of up to 16 observations. Use a Boolean, integer or short string. Each observation has a distinct ID, a prompt and a designated source separate from the local family and verifying authority.
* `fixed` lists a smallest batch. `worst_case` is the minimum worst-case number of remaining observations in an adaptive tree. Each question costs one. Ties prefer shorter prompts then ID. Submit verified observations in `evidence` and run again. The scoped input binds the goal, candidate predictions, sources and revision. Changing the order of questions has no effect. Keep the same request and seat within a run.
* `ask` includes a single `next` question. `resolved` means the surviving explanations agree on the requested goal. `unknown` means every reachable remaining answer pattern leaves the outcome ambiguous. Each entry of `conflicts` names a pair that no listed question separates despite different goals. Some branches may be undecidable even when others can resolve.
* An advisory seat spends one callback on routing and one on the named peer. A missing adapter yields silence. Repeated tickets on the same seat are cached. Only the ID, source, prompt, method and ticket reach the selected peer. The question itself can contain sensitive material. Approve its contents before dispatch. The caller must authenticate and check observations separately. A scope digest cannot establish their truth. Wrong-source or stale evidence is ignored and contradictory current evidence raises an error.

### Generate the question from a forecast

Given a trusted local [adaptive report](#challenge-a-memory-strategy) at depth seven, use `request = glue.horizon(report, through=9, sources={"early": [8], "late": [9]})` and then `glue.bridge(request)`. This supplies a particular rule family. Assume a positive forecast can expire permanently after any length from the observed depth to the requested horizon. Negative forecasts stay negative. The generator exhaustively checks the finite future words for an agreed local forecast. It chooses the first positive in alphabet order per length, with a JSON token array as the prompt. If several families cover that length, the first source by name wins.

The goal is the last enabled future length containing a positive, or the original depth if none is enabled. For a future word within this horizon, take the local forecast and require that the length is at most the resolved goal. Preserve observed words. If the goal is unresolved, only project a word when all surviving cutoffs give the same result. The generator accepts at most eight sources, 15 extra lengths, 100,000 possible future words and a 256-character prompt per question. It requires defined forecasts throughout. It cannot infer a different kind of exception from this assumption.

See [21f methods and counterexamples](release-0.21.0b5.md) for the exact scope of the minimum and the cost of discovery.

## Challenge a memory strategy

Suppose the question is whether two segments match. A machine can remember all the short matches it has seen and still reject the first long one. The following example trains on complete records through length five and asks about length seven.

```python
from itertools import product
from prism import glue

def observe(name, symbols, separator, invert):
    req = dict(family=name, revision="v1", authority="bench",
               alphabet=list(symbols), depth=5, evidence=[])
    scope = glue.memory(req)["scope"]
    for n in range(1, 6):
        for word in product(symbols, repeat=n):
            pair = "".join(word).split(separator)
            match = len(pair) == 2 and bool(pair[0]) and pair[0] == pair[1]
            req["evidence"].append(dict(scope=scope, source="bench",
                                        word=list(word), answer=match != invert))
    return req

profile = glue.experience(observe("remote", "rxy", "r", True))
target = observe("local", "AB|", "|", False)
request = dict(target=target, families=[profile], cases=[list("ABB|ABB")])
report = glue.adapt(request)
assert report["status"] == "replaced"
assert report["predictions"] == [{"basis": "hypothesis", "answer": True}]
assert glue.forecast(report, list("ABB|BBA"))["answer"] is False
```

Run the same objects through `prism glue experience donor.json` and `prism glue adapt request.json` or the `experience` and `adapt` actions of the SPL guest tool `prism_glue`. The files contain the input dictionaries as JSON. Use Python for inputs larger than the CLI limit of 256,000 bytes. The guest actions work locally with the supplied profiles. They do not automatically invoke an attached model.

### How a decision changes

1. Supply a complete scoped [memory experiment](#measure-the-memory-a-decision-needs) through depth D of at least three. Glue fits a second machine through D − 2. If it predicts the final two lengths perfectly, Glue keeps the full machine (`retained`) and asks nobody. A miss is a reason to search. It does not prove that a larger finite machine would fail.
2. If there is a miss, compare the short history with up to eight family profiles. At each length count the less common result and how many such words read the same backwards. Break frequency ties by the lower palindrome count. Use the sum of absolute differences over common training lengths. Only peers with the same alphabet size and enough history qualify. Ask the nearest tied peers in name order within budget.
3. A profile contains the family name, alphabet size, aggregate counts and compatible methods. Aggregates can reveal properties of the data. Share only approved profiles. The default seat reads their method names locally. Python hosts can pass `advisers={"remote": callback}` to `adapt`. The callback receives a ticket and an abstract strategy question and returns comma-separated method names. The host controls transport, timeouts and costs. The seat budget ranges from 0 to 9, defaults to 4 and charges one call for routing plus one per peer. Below 2, search stays local. Each adaptation starts a fresh seat.
4. Each token is a possible delimiter. Candidate measurements compare length, distinct tokens, token frequencies, original order, reversed order, first token or last token. Each measurement maps the input to one of five outcomes (absent delimiter, repeated delimiter, empty side, same or different). Glue learns the Boolean meaning of each observed outcome locally. It tries the recommended methods first. If none fits the short history and predicts every later observation, it tries all remaining methods.
5. The first successful group supplies the surviving rules (`replaced`). Untried alternatives might disagree on longer words. With no fit, the result is `unresolved`. The finite machine remains available in all three cases.

Use `forecast` only on a trusted local report. Inputs are lists of 1 to 256 known tokens. An adaptation accepts up to 256 optional cases. An observed answer always comes from the complete table. Longer inputs receive a hypothesis from the retained machine or from unanimous surviving rules. A missing decision, disagreement or unresolved search gives `unknown`. The memory minimum and witness describe only the finite experiment. These batch comparisons can read the entire word.

See the [21e experiment](release-0.21.0b4.md) for the test population, cost and a pair of policies that no amount of replay through length seven can distinguish.

## Measure the memory a decision needs

Assume a device starts from reset, receives one token at a time and emits a Boolean after each token. It has no free clock, position or access to earlier events. In this model a memoryless device always gives the same answer on the same current token.

Save this as `experiment.json` and run `prism glue memory experiment.json`.

```json
{"family":"alarm","authority":"bench","revision":"v1","alphabet":["A","B"],"depth":3}
```

Each `next` asks for the final answer after replaying one word from reset. Include the returned scope, source and word in an evidence row with a Boolean `answer`. Do not treat a model's suggestion as a measurement.

```python
from prism.glue import memory

req = dict(family="alarm", authority="bench", revision="v1",
           alphabet=["A", "B"], depth=3, evidence=[])
while (q := memory(req)["next"]) is not None:
    # A synthetic bench signals only when the last two tokens are A then B.
    req["evidence"].append(dict(q, answer=q["word"][-2:] == ["A", "B"]))

result = memory(req)
print(result["witness"])  # B alone and B following A give opposite answers
print(result["minimum_states"], result["minimum_bits"])  # 2 1
```

An early witness establishes that memory is required. Without a witness and with incomplete data the requirement is unknown. Only full coverage yields a minimum. A machine state lists its representative history and one edge per alphabet entry in the supplied order. Each edge emits a Boolean and specifies the next state by index. Start at `machine.initial`. Transitions beyond the experiment may be arbitrary.

### Why the finite minimum is exact

For each history shorter than the depth, list the output after every **nonempty** continuation in increasing length and then alphabet order. Stop at the depth bound. Shorter lists cover an initial segment of the same continuation space. Keep the distinct rows that are not strict prefixes of any other row.

1. Any two retained rows disagree on a shared continuation. They cannot share a state in a deterministic machine.
2. Give each retained row one state. Map a shorter row to a retained extension. For a token, emit the representative's answer and follow its child to any extending state. This works because restricting two compatible rows to continuations starting with that token preserves extension after the token. At the boundary no further answer is constrained.

These bounds coincide. For S states the minimum number of fixed-width binary storage bits is the ceiling of log base two of S. This counts logical memory. It excludes program storage, the transition table and the cost of collecting observations.

The alphabet has 1–8 distinct labels, depth is 1–12, and at most 4,096 nonempty words may be required. The table grows exponentially for alphabets with multiple symbols. Supply at most 8,192 evidence records. The CLI file limit of 256,000 bytes also applies. Use Python for larger tables. Scope covers family, revision, authority, alphabet in order and depth. A word must lie in the declared domain. Incompatible answers for the same in-scope word are an error. Repeated evidence counts once. The caller authenticates observations.

## Give a model a seat

A seat binds one `plan`, `refine` or `memory` experiment to a host-supplied router and 1–8 named peer callbacks. The example uses ordinary functions so it runs offline. Replace the router with a model adapter that returns a list of names. Return an empty list to abstain.

```python
from prism.glue import Seat, memory

req = dict(family="alarm", authority="bench", revision="v1",
           alphabet=["A", "B"], depth=3)
seat = Seat("memory", req, budget=3,
            router=lambda packet, names: list(names),
            peers={"timing": lambda packet: True,
                   "sequence": lambda packet: False})

advice = seat.consult(req)
assert advice["status"] == "disagreement"
assert seat.consult(req)["calls"] == 0
assert memory(req)["observed"] == 0
```

The router receives a packet and a tuple of allowed peer names. Each selected peer receives a separate copy of the packet with a ticket, method and the open question. Only the question is forwarded, including its actual prompt or token labels. Keep private information out of those fields. Peers receive no evidence log or candidate answers. A peer can return a Boolean or abstain with `None`. The `plan` method also allows a short string or an integer with up to 63 magnitude bits. Treat all advice as untrusted data. Only an independently confirmed observation should enter evidence.

The seat allows at most 64 callback invocations, with a default budget of four. Each router or peer invocation costs one unit, including failures. A model adapter must enforce its own timeouts, token limits, transport permissions and spend limits. The seat rejects other scopes, unknown peers, duplicate routes and nested or concurrent calls. It skips partially affordable peer lists. Results including errors and abstentions are memoized by scoped question for the life of the seat. Create a new seat to retry. There is no background service.

### SPL integration

The standard guest tool accepts `prism_glue` with `action="memory"` and the same request object. The host may supply `glue_seat=seat` to `SPLGuestToolbox` or `run_spl_agent_loop`. Only then is `action="consult"` available to the agent for that seat's experiment. It returns `advice`. Use local callbacks or an authorized transport provided by the environment. Glue adds no network access, automatically selected provider or embedded model weights. The existing `plan` action remains the default.

## Check what counting loses

Suppose a receiver changes one record and accepts another, although the item counts agree. Glue can use this contradiction to search for a better measurement.

Save the following as `experiment.json`.

```json
{"family":"sorter","revision":"r1","authority":"station"}
```

Run `prism glue refine experiment.json`. The first `next` asks about two copies of the same record. Obtain an independent response and append the question object to an `evidence` list with the Boolean field `changed`. Repeat with the updated request. Here is a runnable example with a simulated receiver that enforces order.

```python
from prism.glue import refine

request = dict(family="sorter", revision="r1", authority="station", evidence=[])
while True:
    report = refine(request)
    question = report["next"]
    if question is None:
        break
    # Only the simulator knows its own policy.
    corrected = question["left"] != question["right"]
    request["evidence"].append(dict(question, changed=corrected))

print(report["status"], len(report["classes"][0]))
case = dict(left=["red", "blue", "red"], right=["red", "red", "blue"])
print(refine(dict(request, case=case))["prediction"])
```

The two initial questions expose a difference between `AB → AB` and `AB → BA`. Four more questions leave six programs that agree on the probe domain. The example prints `agree_on_probes 6` and a provisional prediction of a change. One program counts pairs of token and running state, starting at zero and incrementing by one after each token. The pairs distinguish the records even though their item counts coincide.

### Interpretation

* `challenge` asks for one of two count-equivalent examples. `no_witness` means no count contradiction has been observed. Additional raw pairs can still be supplied. Two different observations for the identical raw pair are an error. Split the revision or investigate noise before proceeding.
* A witness consists of two input pairs with identical multiplicities on each side and opposite correction flags. The search models a correction as inequality of the two measured histograms. Each program counts either the current state alone or the token paired with it. State starts at zero per stream. After each token, the program sets state to a single value or a sum, difference or product of two values. Available values are the prior state, one, previous visits to that token, its multiplicity in the whole stream and the number of distinct tokens. These whole-stream quantities require a completed record.
* `classes` groups all fitting programs by their decisions on all 900 ordered pairs of binary streams of lengths 1–4. Glue keeps a separating subset of questions and calls the finite planner on that subset. `ask` returns the next test. Its optimality is limited to that subset. `agree_on_probes` is agreement on this finite domain. `unsupported` means no program fits. `planner_limit` means more than 16 classes remain. `evidence_limit` means another requested observation would exceed the budget.
* An optional `case` contains `left` and `right`. The prediction basis is `observed` for a recorded pair, `hypothesis` when all surviving programs agree on this case, or `unknown` with a null change flag. A system that requires order only on short inputs might give the same probe answers. Verify important decisions on representative inputs.
* Each stream contains 1–32 nonempty string labels of at most 256 characters. The optional `alphabet` sets the two distinct labels used in probes, defaulting to `["A","B"]`. Real records may contain other labels. Supply at most 128 evidence rows with exactly `scope`, `source`, `left`, `right` and `changed`. Exact duplicates count once. The scope covers the family, revision, authority, alphabet and measurement grammar version. Out-of-scope rows and other sources are counted and ignored. The caller must authenticate the source.
* In SPL, call `prism_glue` with `{"action":"refine","request":{"family":"sorter","revision":"r1","authority":"station"}}`. The report is returned under `refinement`. No measurement is taken automatically.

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
