# Prism Logo Tag-Team Design Brief (2D + 3D Rainbow Dispersion Mesh)

## 1. Anchor & Identity
Design an iconic **2D + 3D logo suite** for **Prism** (`github.com/seagrady22/prism`) — a zero-dependency code skeletonizer, token spectroscope, and multi-agent orchestrator that decomposes monolithic white-light token streams into structured spectral bands.

## 2. Visual Concept: White Light Transmuted Through a Faceted Rainbow Mesh
- **Core Motif:** A sculptural **faceted hexagonal / twisted crystalline polyhedral mesh** (nested inner luminous core + triangulated outer geodesic/rhombic crystal lattice) where **pure white light enters the luminous inner core/apex and transmutes radially/helically through the faceted mesh and glowing wireframe edges into Prism's rainbow spectrum**.
- **2D & 3D Cohesion:** Both the 2D vector mesh (`prism_logo_2d.py`) and 3D optical mesh (`prism_logo_3d.py`) share the same **hexagonal crystalline lattice silhouette**, **white-to-rainbow transmutation flow**, and exact **Prism optical spectrum palette**.

## 3. Official Prism Optical Palette (from `lab/fluid.py::OPTICAL_BAND_RGB`)
- **White Core (Incident Light):** `#F2F6FF` / `#FFFFFF`
- **Violet (Concepts):** `#BA72FF`
- **Blue (Actions):** `#5294FF`
- **Cyan (Types):** `#00E5FF`
- **Green (Literals):** `#34D399`
- **Amber (Keywords):** `#FACC15`
- **Orange (Ops):** `#FB923C`
- **Red (Layout):** `#FF5272`
- **Dark Studio Backdrop:** `#070913` (radial subtle vignette to `#0E1326`)
- **Light Studio Backdrop:** `#FAFBFF` (crisp archival gallery white)

## 4. Strict Anti-Pink-Floyd Boundary Invariants (NON-NEGOTIABLE)
1. **NEVER draw a flat equilateral triangle silhouette (`△`) on a black square.**
2. **NEVER draw a single straight white beam entering from the left and fanning into parallel horizontal rainbow stripes exiting to the right.**
3. **Transmutation MUST happen inside and across the geometric mesh itself** — white luminous core facets & wireframe filaments refracting smoothly across triangulated facets, struts, and vertices into the 7-band rainbow spectrum.
4. **Zero third-party Python dependencies** (`prism/` pure-stdlib ethos: `math`, `json`, `pathlib`, `xml.etree.ElementTree`, etc. only).
5. **Zero external CDN links** in HTML/SVG outputs (100% self-contained offline files).
6. **Stay strictly inside your OWNED FILES** (plus writing generated outputs inside your designated `out_2d/` or `out_3d/` directory during verification).

## 5. Worker Ownership & Done-When Oracles
- **2D Worker (`assets/logo/prism_logo_2d.py`):**
  - Generates `assets/logo/out_2d/`:
    - `prism-logo-2d-dark.svg` (`640x640`)
    - `prism-logo-2d-light.svg` (`640x640`)
    - `prism-logo-2d-mark.svg` (`512x512`, transparent background, clean favicon scalability)
    - `prism-logo-2d-wordmark.svg` (`960x280`, horizontal lockup with `PRISM` custom geometric vector wordmark)
  - Oracle: `python3 assets/logo/prism_logo_2d.py` exits `0`, produces all 4 valid XML SVGs with `>= 24` triangulated mesh facets, luminous white core (`#F2F6FF`), and all 7 `OPTICAL_BAND_RGB` hex colors present.
- **3D Worker (`assets/logo/prism_logo_3d.py`):**
  - Generates `assets/logo/out_3d/`:
    - `prism-logo-3d.obj` & `prism-logo-3d.mtl` (valid manifold Wavefront 3D polyhedral mesh with normals + white core + 7 spectral materials)
    - `prism-logo-3d-dark.svg` (`640x640`) & `prism-logo-3d-light.svg` (`640x640`) — mathematically perspective-projected, depth-sorted 3D renders with Fresnel wireframe highlights, luminous white core, and rainbow spectral dispersion
    - `prism-logo-3d.html` — self-contained zero-CDN interactive 3D studio viewer (Canvas/WebGL orbit + auto-spin + zoom + mesh/wireframe/caustic/exploded toggles + dark/light backdrop + PNG download)
  - Oracle: `python3 assets/logo/prism_logo_3d.py` exits `0`, verifies OBJ vertex/face indices, parses both SVGs via `xml.etree.ElementTree`, confirms zero external `http://`/`https://` `<script>` refs in HTML.
