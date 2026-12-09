# Note 08 — Synthesthesia & Bi-Directional Visual Cueing ("The Reverse Prism")

> *"The data draws the visualization—but when the human eye notices a pattern or something sticking out, what if the user can use the binned data to cue anything back?"*

## 1. The Missing Half of the Circle

Almost every observability tool, profiler, spectrogram, and audio visualizer is **one-way**:

$$\text{Raw Stream} \xrightarrow{\;\text{Bin / Transform}\;} \text{Binned Spectrum} \xrightarrow{\;\text{Render}\;} \text{Visual Field (Pixels / Glyphs)}$$

The human visual cortex is a massively parallel pattern detector—spotting an outlier spike, a phase drift, or an unexpected cross-module coupling in under 200 milliseconds where an LLM reading raw text would burn tens of thousands of tokens. Yet in a one-way visualizer, the moment the human eye catches that anomaly, the loop breaks: the human has to leave the visual, translate what they saw back into prose, hunt down file paths, and re-prompt an agent from scratch (introducing fresh translation phase error $\Delta\phi$).

**Bi-directional visual cueing** closes the loop by making the visualization **invertible**:

$$\text{Raw Stream} \xrightarrow{\;\text{Forward Prism}\;} \text{Binned Skeleton} \xrightleftharpoons[\;\text{Reverse Cue (Hit-Test $\to$ Operator)}\;]{\;\text{Forward Render (Bin $\to$ Geometry)}\;} \text{Human Visual Field}$$

Because every rendered element (pixel, arc, spoke, ribbon, or ASCII bar) is computed deterministically from a known bin coordinate, any human gesture on the visual maps back into exact bin addresses and triggers downstream systems with **zero prose translation**.

---

## 2. Six Concrete DSP-to-Prism Primitives From Visual-Synth Architecture

Inspecting real-time audio-to-GPU visual synth architecture (a C++/JUCE + OpenGL GLSL synth paired with complex-plane Fourier transforms) surfaces **six concrete primitives** that transfer directly to Prism's token and software-engineering visualizations:

### Primitive 1 — Phase-Preserving Complex Bins Beside Magnitude (`dftReal`, `dftImag`)
A magnitude-only FFT (`performFrequencyOnlyForwardTransform`) tells you *how loud* a band is, but erases *when* and *in what relation* two bands move. Keeping complex coordinates `(Re[k], Im[k])` alongside smoothed magnitude `mag[k]` allows computing instantaneous **phase** $\phi_k = \operatorname{atan2}(\text{Im}_k, \text{Re}_k)$ and **pairwise phase coherence** between any two bins $i$ and $j$:

$$\text{coherence}(i, j) = 1 - \frac{\left|\operatorname{atan2}\!\big(\sin(\phi_i - \phi_j),\,\cos(\phi_i - \phi_j)\big)\right|}{\pi} \in [0, 1]$$

- **In audio visuals (*Orbit Ink*):** when two distant frequency bins lock in phase ($\text{coherence} \to 1$), the shader draws a glowing topological arc between them.
- **In Prism token/repo views:** when two supposedly separate architectural bands (e.g., `MODEL` and `UI`, or `API` and `DEVOPS`) move in lockstep phase across commits or prompt turns, an *Orbit Ink* arc lights up **before** anyone reads a single diff—exposing hidden coupling or boundary leaks at a glance.

### Primitive 2 — Power-Law / Log-Space Non-Uniform Binning
Mapping raw bins through a power curve ($\text{src} = \lfloor u^{2.35} \cdot N \rfloor$) allocates **dense visual resolution to low-frequency foundational bands** while compressing high-frequency chatter into fewer, coarser bins.
- **In Prism:** foundational contracts (`DOMAIN`, `MODEL`, `API`, `UNIT_TEST`) deserve fine-grained bin resolution; noisy repetitive detail (`BOILERPLATE`, `LOGS`, `UI_STYLING`) collapses cleanly into compressed upper bins until hydrated.

### Primitive 3 — Asymmetric Attack / Release Envelope Followers Per Bin
Smoothing each bin with a fast attack coefficient ($\alpha_{\text{rise}} \approx 0.16\text{–}0.24$) and slow release ($\alpha_{\text{fall}} \approx 0.87\text{–}0.92$) prevents visual flicker while ensuring sudden spikes pop out immediately and leave a readable decay trail.
- **In Prism:** sudden token bloat, a newly failing test, or a surprise file edit punches through immediately (fast attack) and stays visible long enough for the human eye to grab it (slow release), rather than vanishing in a single refresh tick.

### Primitive 4 — Spectral Flux Onset Detector & Topology State
Tracking positive bin-over-bin energy deltas weighted by a focus bell (`flux += max(0, cur - prev) * weight`) gives a zero-LLM **transient trigger (`onsetEnv`)**. When `fluxNorm` crosses a threshold, a topology phase counter advances—marking a genuine structural transition rather than steady-state hum.
- **In Prism:** `onsetEnv` automatically flags the exact turn or commit where a session shifted regimes (e.g., from clean implementation into a failing-gate thrash loop)—and acts as the **sidechain key trigger** for `prism.envelope.sidechain_compress_signal`.

### Primitive 5 — Dedicated Meta-Feature Channels Packed Into Top Bins
Packing scalar health signals directly into reserved trailing bins of the same uniform vector (`[lowBand, midBand, highBand, phaseLockEnv, midBassBand, onsetEnv, topologyState, globalPulse]`) lets any renderer—whether a 60fps GLSL shader, an HTML Canvas, or an 80×24 ASCII monitor—drive layout, thickness, and alert brightness from one flat array with zero custom schema plumbing.
- **In Prism:** reserve top telemetry slots in the 12-band + meta vector for `[compressionRatio, phaseLock, fluxOnset, budgetPressure, openAskPulse]`.

### Primitive 6 — Invertible Screen-to-Domain Coordinate Mapping (`reverseRenderPos`)
In complex-plane visualization, `a = reverseRenderPos(mouseX, mouseY)` maps the cursor's screen pixel **back** into the exact complex coordinate $z$, evaluating $f(z)$ live. Pairing that inverse map with a live modulation deck (rotary EQ/shape/drift/echo controls + `u_mouseNorm`) turns a passive monitor into a **playable bidirectional instrument**.

---

## 3. The Reverse Prism Protocol: Turning Visual Patterns Into Actionable Cues

Because every visual mark is painted from a `BinAddress`, clicking, hovering, lassoing, or dragging a fader produces a **typed, harness-agnostic `VisualCue`** (JSON payload):

```json
{
  "cue_id": "CUE-014",
  "gesture": "click_arc",
  "source_bins": ["MODEL:14", "UI:41"],
  "event_ids": ["src/billing/core.py::recalc", "ui/src/CreditBadge.tsx::render"],
  "metrics": {
    "coherence": 0.94,
    "flux_onset": 0.61,
    "phase_delta_rad": 0.19
  },
  "action": "sidechain_duck",
  "eq_override": {"MODEL": 1.0, "UI": 0.6, "DEVOPS": 0.0}
}
```

### The Four Human-Eye-to-Action Reverse Cues

| What the Human Eye Notices | Gesture on the Binned Visual | Reverse Prism Operation | Target Effect (Zero Prose Needed) |
|---|---|---|---|
| **A single outlier spike** (flux flash in one bin) | **Click / Solo** the spike | `POST /duck` (`sidechain_key_ids=[event_id]`) | Hydrates that exact symbol losslessly (`[full]`) and ducks all surrounding context to 1-line addresses |
| **An unexpected phase-locked arc** (two distant bins moving together) | **Lasso** the *Orbit Ink* arc (`i <-> j`) | `POST /nodes` + `POST /dispatch` | Spawns a fresh minimal agent node containing **only** those two coupled bins + their 1-hop contract seam |
| **Noisy bands drowning out the core** | **Pull EQ faders** (L-shape attenuation mask) | Update `EQProfile` on active node | Visually dials down low-signal bands and previews the live token count drop *before* dispatching |
| **Phase drift / orthogonal chatter** ($\Delta\phi \to \pi$) | **Pin marker** on the drift turn | `POST /answer` (Sidechain Priority) | Injects a crisp human steering correction right at the drift point, snapping the next worker turn back in phase |

### 3a. Bias-Free Attention Pointers (Spatial Impulse vs. Hypothesis Priming)

There is an even cleaner—and arguably more powerful—mode of visual cueing: **sending ONLY the coordinate, with zero prose hypothesis attached.**

When a human notices something off and explains it in English (*"I think there is a caching race in `foo`..."*), the prompt injects **perception bias and hypothesis priming**. LLMs naturally bend attention to confirm the user's narrative—even when the human saw a real anomaly for the wrong guessed reason.

A **pure positional `VisualCue`** (`action: "focus_only"`, `hypothesis: null`) acts as a **spatial impulse** ($\delta(x - x_0)$) rather than an opinionated waveform:
- **Human visual cortex** supplies unbiased, 200ms anomaly localization (*"something stands out right here at `bin_i ↔ bin_j`"*).
- **Prism broker** opens the sidechain gate to lossless `[full]` resolution at that exact address and ducks the surrounding noise—without telling the agent *what* to conclude.
- **Agent** inspects the raw hydrated spans cold, free of confirmation bias and translation phase error ($\Delta\phi = 0$).

---

## 4. Cueing *Anything* Back (Beyond LLMs)

Because `VisualCue` is just a structured event emitted over the same local HTTP/JSON broker (`prism/hub.py`), the visual does not care *what* consumes the cue on the other end. The exact same click-on-bin gesture can route to:

1. **Agent Nodes (`prism.hub` → Claude / Antigravity):** sidechain-duck, hydrate exact spans, or spawn a targeted minimal worker node.
2. **Test Isolation Runners:** execute *only* the unit/integration tests mapped into the clicked bin's phase-coherent neighborhood.
3. **Interactive Data Exploration / Queries:** hydrate the raw rows, commits, or log lines aggregated inside an outlier bin without scanning the full dataset.
4. **Live Audio / Creative Instruments (Closing `Synthesthesia`):** send OSC/MIDI or shader modulation parameters back into the synth engine—letting a visual performer "play the spectrogram" by clicking coherent arcs to solo, freeze, echo, or filter the corresponding audio frequency bins in real time.

---

## 5. Design Rules for Every Prism Visualizer

Whether rendering in **80×24 terminal ASCII** (`PRISM-001`), **HTML/SVG/Canvas**, or **OpenGL/WebGL shaders**:

1. **Every pixel or glyph traces back to a bin ID.** Never render purely decorative strokes that cannot be hit-tested back to `event_ids` / `band_keys`.
2. **Show phase coherence and flux onset, not just volume.** Volume tells you what is *big*; flux tells you what *just changed*; phase coherence tells you what is *secretly coupled*.
3. **One gesture = one reversible broker call.** Clicking an anomaly should immediately preview the compressed packet delta (`raw -> pkt`) before spending a single LLM token.
4. **Keep the forward math deterministic and local (CPU/GPU, zero LLM).** The human eye does the high-bandwidth pattern recognition for free; the LLM only wakes up *after* the visual cue has narrowed the signal to its minimal skeleton.
