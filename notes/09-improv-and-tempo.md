# Note 09 — Improvisation, Tempo & Bounded Freedom

*Date: 2026-12-10 · Status: Design note / unmeasured lead (see `notes/README.md`) · Touches: `prism/skeleton.py` (`FrozenPrefixSession`), `prism/hub.py`, `lab/envelope.py`, `lab/knobs.py`, `lab/spectrum.py`, `lab/fluid.py`, and Note 08 (`POST /cue`).*

> *"A key signature and a tempo look like restrictions on paper, yet they are the exact external structure that makes real improvisation possible. Without them, freedom collapses into noise."*

---

## 1. The Missing Axis in Prism

Across Notes 00–08, Prism has developed four musical axes for LLM and multi-agent work:

| Musical Axis | Prism Primitive | What It Controls |
|---|---|---|
| **Harmony / Pitch** | 12-band chromatic SE spectrum (6 Majors ↔ 6 Minors) | *What* is in play |
| **Dynamics** | Multiband limiting + sidechain ducking (`Duck(B \| Key=A)`) | *How loud* each band sits in the mix |
| **Contour / Timbre** | ADSR lifetime sweeps + cross-bin enveloping (`Env(A) ⊙ B`) | *How* one band shapes another over a task |
| **Spatial Feedback** | Bi-directional `VisualCue` / bias-free pointers (Note 08) | *Where* attention locks without prose bias |
| **Tempo & Improv *(missing)*** | **Meter, bar cadence, and bounded solo space** | ***When* to move, *when* to hold, and *what* stays fixed vs. free** |

Right now, Prism knows how to **shape a single packet** and **route a phase transition** (`Attack -> Sustain -> Release`), and `FrozenPrefixSession` already enforces an implicit rhythmic rule (never mutate the frozen prefix mid-phase). What is missing is an explicit model of **bounded improvisation** and **tempo regulation** across turns and across parallel agents.

---

## 2. Bounded Improvisation: `Minor` Is the Form, `Major` Is the Solo

Most coding-agent setups treat freedom and discipline as opposite ends of one slider:
- **Too little structure ("free-jazz chaos"):** agents invent new abstractions, drift off-contract, rewrite unrelated modules, and burn context recovering from their own tangents.
- **Too much prose structure ("sheet-music paralysis"):** giant prompt preambles and micromanaged step lists drown early exploration in compliance overhead, flattening discovery before the real shape of the problem appears.

Improvisation solves this by splitting **what is bound** from **what is free**—and that split already mirrors Prism's **6 Major ↔ 6 Minor** pairs (`Note 06`):

- **The Form / Key Signature (`Minor` bands + Mechanical Walls):**
  `TYPES`, `CONTRACT`, `INTERACTION`, `UNIT`, `ARCH`, and executable `DEVOPS` gates.
  These are **non-negotiable external boundaries**. They belong in `FrozenPrefixSession`'s frozen prefix (kept crisp at `1.15:1`–`1.5:1` compression) and in deterministic hooks/tests underneath the model. Because the external grid holds the key signature, the agent doesn't spend willpower—or prompt tokens—trying to remember the rules.
- **The Solo Space (`Major` bands inside the form):**
  `MODEL`, `CONTROLLER`, `VIEW`, `DOMAIN`.
  Inside the frozen boundaries, the agent has genuine room to improvise: explore paths, hydrate unexpected spans, and find idiomatic implementations—especially during `Attack`, where `PROCESS` prose stays notched near `0.0` so compliance anxiety doesn't flatten shape-finding.
- **Comping / Call-and-Response (Note 08 §3a):**
  A bias-free `VisualCue` (`action: "focus_only"`, `hypothesis: null`) is musical comping: the human points to the bar where something sticks out without dictating the melody, letting the soloist hear the raw hydrated span cold.

**Core principle:** You restrict *literal* freedom at the seam (frozen contracts, mechanical walls, immutable prefix) in order to create *creative* freedom inside the phrase.

---

## 3. Tempo & Meter: Beats, Bars, and Phrases

Without an explicit tempo, LLM sessions default to two failure modes that mirror human stimulant overshoot:
1. **Rushing (over-clocking / thrash):** rapid-fire edits and blind retries after a failing test, mutating prompts mid-stream (breaking KV cache), or fanning out parallel workers before the key signature (`DOMAIN`/`CONTRACT`) has settled.
2. **Dragging (over-gating / stall):** running slow end-to-end suites on every line edit, re-hydrating already-seen spans, or pausing for human sign-off on trivial reversible moves.

Prism naturally decomposes time into four nested rhythmic layers:

```mermaid
flowchart LR
    S["Subdivision (ms, 0 LLM)<br/>AST skeleton, static walls,<br/>flux onset check"] --> B["Beat (1 Turn)<br/>Append-only FrozenPrefixSession;<br/>hydrate 1-3 spans, keep prefix locked"]
    B --> R["Bar (Verify Pulse)<br/>Fast local UNIT / type check;<br/>snaps soloist back onto grid"]
    R --> P["Phrase (Phase / Handoff)<br/>reset_prefix + ADSR shift +<br/>U-curve model switch"]
```

| Musical Unit | Prism Equivalent | Tempo Rule |
|---|---|---|
| **Subdivision** | Local CPU pass (`skeleton`, `spectrum`, hooks) | Continuous, zero-LLM; keeps the pulse without waking a model |
| **Beat** | One append-only turn in `FrozenPrefixSession` | Never rewrite `prefix_sha256` mid-bar; keep the KV groove intact |
| **Bar** | Fast deterministic verification (`UNIT`, static check) | Every 1–3 edits; acts as the snare on 2 and 4 |
| **Phrase** | `Attack -> Sustain -> Release` (`reset_prefix` + `recommend_expert`) | Intentional tempo shift: **Rubato/Slow** in `Attack` (high-tier exploration) → **Steady Pocket** in `Sustain` (fast execution) → **Tight Cadence** in `Release` (cross-family skeptic + `INTEGRATION`/`DEVOPS`) |

---

## 4. Rhythmic Pumping: Moving Between Dynamics & Tempo

In Note 07, sidechain compression acts mainly as a defensive brake (*failing test hits → duck pads until green*). The moment you move **in between** the axes—coupling a **dynamic compressor** (`sidechain_compress_signal`, `multiband_compress_bands`) to a **rhythmic key source** and tuning its **release time** to the tempo—compression stops being just protection and starts **generating rhythms of attention ("pumping")**:

| Pumping Pattern | Sidechain Key Source | Release Curve | What It Does in Prism |
|---|---|---|---|
| **Bar-Synced Breathing** | Active edit / `UNIT` check pulse | Medium (`1–2` beats) | Ducks wide `DOMAIN`/`ARCH` pads on the edit beat so the exact symbol hits clean (`0 dB`), then lets architectural context swell back in after a green bar—alternating surgical zoom-in with big-picture sanity checks |
| **Ghost-Key Pumping** | Silent zero-token metric (`turn_idx`, `onsetEnv`, budget pressure) | Periodic (set meter) | Like a muted ghost kick driving a synth pad: the key never enters the prompt, yet context rhythmically contracts and expands on a deliberate cadence even when nothing is failing |
| **Fast-Release Triage** | Lint / type / single unit error | Short (`1` beat) | Tight, choppy groove—carves instant space for the error trace and snaps straight back to the full map on the next turn |
| **Slow-Release Refactor** | Major seam change or human steer (`VisualCue` / `ASK`) | Long (`2–4` beats) | Keeps noisy peripheral bands held down across several beats while a core architectural shift settles, then lets secondary modules swell back gradually |
| **Polyrhythmic Interlock** | *Another agent's* contract/seam events (`prism.hub`) | Independent per node | Worker A (`MODEL`) touching `CONTRACT` ducks Worker B (`VIEW`)'s local clutter and brings the updated seam into focus, then releases B back into its own pocket—interlocking without stalling in a flat queue |

**KV-cache boundary (honest implementation note):** Pumping must not mutate bytes `0..len(prefix)` of `FrozenPrefixSession` on every beat or it will cause the prefix churn trap. Keep the frozen prefix stable as the steady rhythm bed, and drive beat-to-beat pumping through **append-only tail hydrations / focus cues** (or align full multiband re-mixes to **phrase downbeats** via `reset_prefix`). In `lab/fluid.py`, the exact same coupled key-and-release curves can also be inspected live as oscillating wave patterns across the 12 liquid chambers.

---

## 5. Ensemble Sync: Solo Rubato vs. Band Clock (`prism.hub`)

A single agent exploring a problem can play **rubato**—stretching and compressing time freely. The moment `prism.hub` runs multiple worker nodes (or a human + multiple harnesses), isolation without a shared clock turns into phase mud: two capable workers solving adjacent pieces at different tempos and drifting out of key.

- **Between downbeats (local improv):** each worker node runs freely inside its own minimal L-shaped packet (`build_minimal_node_packet`), worktree, and `FrozenPrefixSession`.
- **On the downbeat (ensemble lock):** contract updates, `POST /complete`, gate runs, and human `ASK` / `POST /cue` events re-synchronize the band against shared truth (`origin/main`, seam contracts, broker state).
- **Rule of thumb for fan-out:** never start the band in `Sustain` until `Attack` has named the key signature (shared `TYPES` / `CONTRACT` / `Done when`). Parallelism *inside* a settled form multiplies output; parallelism *before* the form multiplies rework.

---

## 6. Adaptive Tempo Control (The Anti-Rush Governor)

Prism already computes the raw signals needed to detect tempo drift locally—zero LLM required:
- **`onsetEnv` / spectral flux (`Note 08`):** spikes when consecutive turns keep injecting fresh error tokens or touching new unplanned bands.
- **Hydration-miss streak & gate failures (`knobs.py`):** reveals when an agent is guessing instead of seeing.
- **Prefix churn & turn rate (`FrozenPrefixSession`):** reveals when the groove is breaking.

This gives a minimal 3-state **Tempo Health** readout for `lab/knobs.py` / `prism/hub.py` / `monitor`:

1. **`pocket` (in the groove):** stable `prefix_sha256`, low hydration-miss rate, green bar checks, clean progression along the ADSR phrase. *Action: stay out of the way.*
2. **`rushing` (thrashing / overcompensating):** e.g., `>= 2` consecutive failing bar checks with flat or rising error flux, or `>= 3` repeated misses in the same band. *Action: **cut tempo in half**—freeze blind edits, fire a sidechain duck onto the failing trace (`sidechain_key_ids`), and either escalate one tier via `recommend_expert` or emit `ASK`.*
3. **`dragging` (stalled / circular):** multiple turns with near-zero structural delta and no verification movement. *Action: inject a crisp `VisualCue` downbeat (`focus_only`) or close the phrase (`reset_prefix` + fresh node handoff).*

On the human side (`POST /cue`, Note 08), this adds just two transport gestures alongside `sidechain_duck` and `focus_only`:
- **`half_time`:** pull back a rushing worker, duck noise, re-anchor on the failing bar.
- **`next_phrase`:** advance `Attack -> Sustain -> Release` and trigger `reset_prefix` + U-curve handoff on the human's downbeat.

---

## 7. How to Test (and Falsify) This Note

In keeping with `Note 02`, this is a design hypothesis until measured on real trajectories in `knobs.jsonl`:

1. **Anti-Rush Test:** Replay multi-turn error/retry sessions from `knobs.jsonl` and compare unconstrained retry loops against a **bar-level anti-rush governor** (auto sidechain-duck + tier escalation or pause after 2 unimproved failing bars). *Falsified if:* halting early burns more total compute units or reduces final gate pass rate compared to letting the fast model keep retrying.
2. **Form-vs-Solo Test:** Compare sessions where `Minor` seam bands stay locked in `FrozenPrefixSession` while `PROCESS` prose is attenuated during `Attack`, versus flat all-band prompting. *Falsified if:* hydration-miss rates on seam contracts rise or review defect rates increase.
3. **Ensemble Downbeat Test:** Measure merge conflicts and duplicate-code rework when `prism.hub` gates parallel worker dispatch behind a settled `CONTRACT`/`TYPES` stub versus immediate fan-out.
4. **Rhythmic Pumping Test:** Compare a static multiband mix against bar-synced or ghost-key pumping (implemented append-only or at phrase downbeats so KV-cache hit rate stays intact) on multi-file refactors. *Falsified if:* pumping increases prefix churn or fails to beat a static mix on missed seam defects per token.
