# The Truecolor ASCII Fluid Generator (`lab/fluid.py` & `PRISM-001`)

> **Navigation:** [Docs Hub](README.md) · [How Prism Works](how-prism-works.md) · [Operator Runbook](running-and-working-with-prism.md) · [Agents & MCP](agents-and-mcp-architecture.md) · [Math & Binning](binning-and-mathematics.md) · [Why C++ & Benchmarks](cpp-and-benchmarks.md) · [Glossary](glossary.md) · [Roadmap](ROADMAP.md)

Prism's **ASCII Fluid Generator** ([`lab/fluid.py`](../lab/fluid.py)) turns live repository telemetry — real source lines, 12-band token loads, multiband compression pistons, soft-knee warmth saturation, sidechain ducking kicks, and ADSR envelope lifecycles — into a real-time **24-bit truecolor ANSI terminal fluid simulation**.

It runs in any modern terminal (Hyper, iTerm2, Ghostty, Kitty, tmux, macOS Terminal) with **zero browser, zero GPU, and zero external TUI framework** — only pure NumPy physics and raw ANSI escape codes.

---

## 1. Why Build a Fluid Visualizer for Token Compression?

Numbers in JSON logs (`raw=143,281 -> pkt=18,400`) tell you *how much* you compressed, but humans have far higher bandwidth for **spatial motion, pressure balance, and color contrast** than for scrolling tables ([Note 08](../notes/08-synthesthesia-and-bidirectional-visual-cueing.md)).

When you watch a live codebase flow through `lab/fluid.py`:
- **Overloaded boilerplate bands (`PROCESS`, `DEVOPS`)** slam visibly against their hard pistons while **`TYPES`, `CONTRACT`, and `UNIT`** stay tall, bright, and buoyant.
- **Sidechain kicks (`Space`)** physically depress competing fluid basins while the focused seam surges upward.
- **Soft-knee warmth (`t`)** replaces harsh clipping with a glowing golden pillow around each piston ceiling.
- **Band resolution switching (`b`: `4 → 7 → 12`)** lets you see the exact same repository disperse into 4 Optical bands, 7 ROYGBIV bands, or 12 Prime Semantic Poles (`p2..p37`) in real time.

---

## 2. Physics & Rendering Architecture

```mermaid
flowchart LR
    REPO["Live Repo Files<br/>(prism.skeleton + lab.spectrum)"] --> TEL["RepoTelemetry<br/>(4/7/12-band energies,<br/>12 SE band loads,<br/>classified source lines)"]
    TEL --> PHYS1["FluidField (Prism Scene)<br/>2D Eulerian Navier-Stokes<br/>(Jos Stam Stable Fluids)"]
    TEL --> PHYS2["Shallow-Water Tanks<br/>(Mixer & Sidechain Scenes)<br/>12-Band Pistons + Pump + Warmth"]
    TEL --> PHYS3["ADSR & Cross-Bin Engine<br/>(Envelope Scene)<br/>Attack/Decay/Sustain/Release"]
    TEL --> TRACERS["Endoh Melting Tokens<br/>(TokenTracer particles)"]
    PHYS1 & PHYS2 & PHYS3 & TRACERS --> CV["_CellCanvas<br/>(24-bit RGB ANSI Half-Blocks<br/>& Flow/Chamber Glyphs)"]
    CV --> TTY["Terminal / Hyper Window<br/>(24+ FPS or --once snapshot)"]
```

### A. 2D Incompressible Navier–Stokes Eulerian Solver (`FluidField`)

In the `prism` scene, `FluidField` solves the [2D incompressible Navier–Stokes equations](https://en.wikipedia.org/wiki/Navier%E2%80%93Stokes_equations) on an Eulerian velocity grid $\mathbf{u} = (u, v)$ plus an RGB dye field $\mathbf{C} = (R, G, B)$ using [Jos Stam's unconditionally stable *Stable Fluids* method](https://en.wikipedia.org/wiki/Fluid_animation#Eulerian_methods) in vectorized NumPy:

$$\frac{\partial \mathbf{u}}{\partial t} + (\mathbf{u} \cdot \nabla)\mathbf{u} = -\nabla p + \nu \nabla^2 \mathbf{u} + \mathbf{f}_{\text{vort}}, \qquad \nabla \cdot \mathbf{u} = 0$$

Each simulation tick executes four clean stages:
1. **Vorticity Confinement (`_apply_vorticity_confinement`):** Computes scalar [curl / vorticity](https://en.wikipedia.org/wiki/Vorticity) $\omega = \frac{\partial v}{\partial x} - \frac{\partial u}{\partial y}$, normalizes its magnitude gradient $\mathbf{N} = \nabla|\omega| / (|\nabla|\omega|| + \varepsilon)$, and injects curling force $\mathbf{f}_{\text{vort}} = \epsilon_{\text{vort}} (\mathbf{N} \times \omega)$ so small eddies stay lively instead of numerically dissipating.
2. **[Semi-Lagrangian Advection](https://en.wikipedia.org/wiki/Semi-Lagrangian_scheme) (`_advect`):** Backtraces each cell along $-\mathbf{u}\,\Delta t$ and [bilinearly interpolates](https://en.wikipedia.org/wiki/Bilinear_interpolation) both velocity and RGB dye across the grid, remaining stable at any time step.
3. **[Helmholtz–Hodge Pressure Projection](https://en.wikipedia.org/wiki/Helmholtz_decomposition) (`_project`):** Computes velocity divergence $\nabla \cdot \mathbf{u}$, solves the discrete [Poisson pressure equation](https://en.wikipedia.org/wiki/Poisson%27s_equation) $\nabla^2 p = \nabla \cdot \mathbf{u}$ via iterative [Jacobi relaxation](https://en.wikipedia.org/wiki/Jacobi_method), and subtracts $\nabla p$ so the flow stays divergence-free ($\nabla \cdot \mathbf{u} = 0$).
4. **Prism Crystal Refraction & Dispersion:** Incoming white/gray source streams strike a triangular glass prism obstacle; each spectral band refracts at its own wavelength angle (4-band Optical, 7-band ROYGBIV, or 12-Pole Prime spectrum) and exits into colored fluid plumes.

### B. Shallow-Water Multiband Mixer Tanks (`mixer` & `sidechain`)

In `mixer` and `sidechain` scenes, each of the **12 Software-Engineering bands** (`TYPES`, `CONTRACT`, `UNIT`, `DOMAIN`, `MODEL`, `CONTROLLER`, `VIEW`, `ARCH`, `INTERACTION`, `INTEGRATION`, `DEVOPS`, `PROCESS`) renders as a physical fluid chamber driven by a 1D damped [shallow-water wave equation](https://en.wikipedia.org/wiki/Shallow_water_equations):
- **Piston height** tracks the live compressed token target from `multiband_compress_bands`, `soft_saturate_bands` (`--warmth`), and the selected `REWORK_KNOB_PRESETS` multiplier (`w` key).
- **Note-09 Rhythmic Pumping (`v` key)** pulses Major implementation tanks on a 16th-note bar grid while pinning `FORM_MINOR_BANDS` (`TYPES`, `CONTRACT`, `UNIT`) warm when Form Pinning (`f` key) is enabled.
- **Harmonic Glow** renders a warm amber/gold halo whenever a tank presses into its soft-knee $\tanh$ ceiling.

### C. Endoh-Style Melting Source Tokens (`TokenTracer`)

Inspired by Yusuke Endoh's classic ASCII fluid art, real classified lines from your repository stream horizontally into the prism as readable `TokenTracer` characters, then break apart and melt into colored velocity-advected fluid particles colored by their live spectral band.

### D. 24-Bit Truecolor Rendering (`_CellCanvas`)

`_CellCanvas` composites background dye fields, glass borders, pistons, and foreground token glyphs using 24-bit ANSI escape sequences (`\x1b[38;2;R;G;Bm` / `\x1b[48;2;R;G;Bm`), with three selectable glyph styles (`--glyph`):
- **`chamber`** *(default)* — Crisp glass tank borders, liquid fill levels, surface ripples, and clear labels.
- **`flow`** — Velocity-aligned directional ASCII/Unicode flow glyphs showing vorticity curl vectors.
- **`halfblock`** — Uses Unicode upper/lower half-blocks (`▀` / `▄`) to double effective vertical pixel resolution in standard terminals.

---

## 3. Scenes, Resolutions, Phases & Pumping Grooves

### 4 Interactive Scenes (`--scene` or keys `1`–`4`)

| Key | Scene | What It Visualizes |
|---|---|---|
| `1` | `prism` | White repository code entering a refractive glass prism, melting into a 2D Navier–Stokes dispersion rainbow across `4`, `7`, or `12` bands. |
| `2` | `mixer` | 12-band Software-Engineering multiband rack with live pistons, rework preset multipliers, soft-knee warmth glow, and Note-09 pumping grooves. |
| `3` | `sidechain` | Live sidechain-ducking lab: fire a failing-test / seam transient (`Space`) and watch competing bands duck smoothly while the key band surges. |
| `4` | `envelope` | ADSR context lifetime curves (`Attack → Decay → Sustain → Release`) and cross-bin modulation contours from `lab/envelope.py`. |

### 3 Band Resolutions (`--bands` or key `b`)

| Resolution | Scheme | Bands Shown |
|---|---|---|
| `4` | Optical (Classic) | `IR` (scaffolding/punctuation) · `RED` (glue/operators) · `GREEN` (structure/verbs) · `VIOLET` (rare domain concepts) |
| `7` | ROYGBIV | 7 continuous rainbow spectral bins across self-information density |
| `12` | 12-Pole Semantic Primes | All 12 prime-indexed semantic poles (`p2..p37`: `BND`, `SEP`, `ORD`, `END`, `MAG`, `TRU`, etc.) |

### 3 Matter Phases (`--phase` or key `m`)

| Phase | Visual / Physical Analogy |
|---|---|
| `cloud` *(default)* | Soft swirling dye plumes — balanced structured + exploratory context |
| `crystal` | Tight, coherent, low-dispersion crystalline beams — rigid typed contracts / fixed Form |
| `gas` | High-dispersion diffusive vapor — high-entropy prose / shuffled white gas |

### 6 Rhythmic Pumping Patterns (`--pump` or key `v`)

| Pattern | Musical Feel | Practical Context Analogy |
|---|---|---|
| `none` | Static rack | Steady-state inspection |
| `bar_breathing` | 4-beat downbeat pulse (`0,4,8,12`) | Normal steady turn cadence |
| `ghost_key` | Silent downbeat metronome | Breathing space without injecting loud error blocks |
| `fast_triage` | Snappy 8th-note pulse (`0,2,4,6,8,10,12,14`) | Urgent hotfix debugging |
| `slow_refactor` | Deep half-note exhale (`0,8`) | Spacious architectural refactoring with locked Form |
| `polyrhythmic` | 3-against-4 cross-pulse | Major pads on 4-grid while `ARCH`/`DEVOPS` breathe on 3-grid |

---

## 4. CLI Flags & Interactive Hotkey Reference

### CLI Invocations

```bash
# Live interactive 12-band Navier-Stokes dispersion prism on current repo
python3 -m lab.fluid --repo . --scene prism --bands 12

# Multiband mixer with soft-knee warmth + Note-09 breathing groove
python3 -m lab.fluid --repo . --scene mixer --pump bar_breathing --warmth 0.55

# High-resolution half-block crystal flow
python3 -m lab.fluid --repo . --scene prism --bands 12 --glyph halfblock --phase crystal

# Headless deterministic 1-frame snapshot (plain ASCII, safe for CI / logs / pipes)
python3 -m lab.fluid --repo . --scene mixer --once --no-color

# Render exactly 30 frames then exit cleanly
python3 -m lab.fluid --repo . --scene sidechain --frames 30

# Launch a dedicated Hyper terminal window alongside your prism.hub Control Deck
python3 -m prism.hub hyper-monitor --repo . --scene mixer --pump bar_breathing --warmth 0.55
# Equivalent direct launcher:
python3 -m lab.fluid --hyper --scene mixer --pump bar_breathing --warmth 0.55
```

### Interactive Keyboard Controls (Exact bindings in [`lab/fluid.py::run_interactive`](../lab/fluid.py#L1586-L1630))

| Key | Action |
|---|---|
| `1` / `2` / `3` / `4` | Switch scene: `prism` / `mixer` / `sidechain` / `envelope` |
| `b` | Cycle band resolution: `4 → 7 → 12` |
| `w` | Cycle tank compression preset: `raw → lean_pocket → seam_shield → warm_contour → decompressed_focus → surgical_duck → adsr` |
| `v` | Cycle Note-09 rhythmic pumping groove (`none` → 5 grooves) |
| `t` | Cycle soft-knee warmth level: `0.00 → 0.55 → 0.90` |
| `f` | Toggle **Form Pinning** (`exempt_form`: locks `TYPES`/`CONTRACT`/`UNIT` warm during pumps) |
| `Space` or `k` | Fire an **error burst** (`prism` scene) or **sidechain kick** (`mixer`/`sidechain`/`envelope` scenes) |
| `+` | Trigger a simulated **exact-span hydration surge** |
| `m` | Cycle matter phase (`cloud → crystal → gas`) and reset prism plume |
| `p` | Pause / resume physics stepping |
| `r` | Reset fluid field, hydration extra, and sidechain envelope |
| `q` or `Ctrl+C` | Exit cleanly and restore terminal cursor & screen buffer |

---

## 5. How `lab/fluid.py` Connects to the Roadmap (`PRISM-001` & `PRISM-003`)

Keep these three layers distinct:

1. **Shipped Today — `lab/fluid.py` (Research Visualizer, requires NumPy):**
   Full 2D Navier–Stokes fluid physics, 4/7/12-band dispersion prism, Endoh melting tokens, and interactive mix console launched directly or via `python3 -m prism.hub hyper-monitor`.
2. **Planned (`PRISM-001`) — `prism/monitor.py` (Zero-Dep Stdlib 2-Pane Broker Monitor):**
   A pure-stdlib ANSI/ASCII companion pane inside `prism.hub hyper --layout 2pane` polling `GET /status` to render live broker node graphs, 12-band compression bars, `ASK:` inbox alerts, and harness health with zero NumPy requirement.
3. **Planned (`PRISM-003`) — Bi-Directional Reverse-Prism (`POST /cue`):**
   Upgrades visualizers from read-only telemetry into **playable control surfaces**: clicking a spectral flux spike or phase-coherent band pair sends a typed `VisualCue` to `prism.hub` (`sidechain_duck`, `hydrate`, `spawn_node`, `eq_override`) so human visual intuition steers agents directly without prose translation.
