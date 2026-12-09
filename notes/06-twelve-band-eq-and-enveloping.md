# Note 06 — The 12-Band SE Spectrum, L-Shape Attenuation & Cross-Bin Enveloping

*Date: 2026-12-09 · Code: `lab/envelope.py` · Tests: `lab/tests/test_envelope.py`.*

## 1. Why Coarse Folder Bins Are Still Bounding Boxes

Splitting a multi-layer task into 3 or 4 coarse folder buckets (`core`, `api`, `ui`, `gate`) cuts peak context by roughly `2×`, yet real measurements show those buckets are still **rectangular bounding boxes wrapped around an L-shaped problem**:
- A single controller file might take `10k` tokens while its surrounding monolithic infrastructure notes take `100k+` tokens (`80–91%` empty box!).
- Scanning a whole interface when you only need its contract shape is like drawing a square around an L-shape—doubling (or quintupling) the area.

## 2. The 12-Band Chromatic SE Spectrum (6 Majors ↔ 6 Minors)

Software engineering decomposes naturally into **six Major implementation bands**, each paired with its **Minor interface / boundary principle**:

| # | Major (Implementation) | Minor (Interface / Boundary Principle) |
|---|---|---|
| 1 | **Model / Core Logic** | **Data Schema / Pure Types** |
| 2 | **Controller / API** | **Wire Contract / Routes** |
| 3 | **View / UI** | **Design System / Interaction State** |
| 4 | **Integration & E2E Tests** | **Unit Tests & Metests** *(the interfacing principle of integration testing)* |
| 5 | **Problem Domain** | **Domain Architecture & Custom Interfaces** |
| 6 | **Process / Team Workflow** | **DevOps, Hooks & Mechanical Walls** *(executable interface to process)* |

Instead of binary in/out folders, each band carries a continuous **attenuation knob**:
- **`1.0` (Full body):** only the exact files and doc sections actively being changed.
- **`0.2` (Interface stub only):** AST signatures, route shapes, and type contracts across seams—assuming the interface holds unless a test breaks.
- **`0.0` (Notched out):** unrelated domains and every rule already enforced silently by mechanical walls.

## 3. Temporal Envelopes (ADSR Across a Node's Lifetime)

Static attenuation is only half the instrument. A node's optimal 12-band mix **moves over its lifetime** like an **Attack → Decay → Sustain → Release** synthesizer curve:
- **Attack (Explore):** `DOMAIN` + `ARCH` open wide (`1.0`), while `PROCESS` and `DEVOPS` stay near `0.0` so compliance anxiety never flattens early shape-finding.
- **Sustain (Build):** `MODEL`, `CONTRACT`, and `UNIT` hold steady while implementation locks cleanly against the seam.
- **Release (Ship):** `INTEGRATION` and `DEVOPS` swell to `1.0` at the boundary to verify outcomes and gates.

## 4. Cross-Bin Enveloping (`Env(A) ⊙ B`) — Beyond Muting

Sometimes muting a neighboring bin (`0.0`) leaves a node stuck, while dumping both raw bins flat (`A + B`) floods the context with mud and doubles the token area.

**Cross-bin enveloping** resolves that impasse by using the **low-frequency contour (envelope) of Bin A** to sculpt **Bin B's carrier expression**:
- Instead of `A + B` (additive clutter), you transmit `Env(A) ⊙ B` (a few behavioral invariants/contours from `A` shaping how `B` expresses itself).
- In signal processing, multiplying a carrier by a slow envelope drops `A`'s high-frequency noise while generating **emergent sidebands** (`f_carrier ± f_envelope`)—meaning that neither raw `A` nor raw `B` could articulate alone, at a fraction of the token weight.
- Between autonomous nodes, automated prompt curves can wrap one node's distilled behavioral contour into the next node's carrier frame—evoking rich expression without ever dragging full raw histories across the seam.
