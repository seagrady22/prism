# prismhz.dev — Prism Interactive Web Lab Design & Engineering Brief

## 1. Anchor & Identity
Build the launch web site & interactive labs for **Prism** at **`https://prismhz.dev`** (with `prismhz.com` redirecting to `prismhz.dev`), deployed on **Cloudflare Workers Static Assets** (`site/wrangler.jsonc` + `site/worker.js`) with a pure-stdlib build script (`site/build_site.py`).

## 2. Visual Identity (Crystal Dispersion — Official Prism Palette)
- **Dark Studio Default:** `#070913` background, `#0D1224` elevated cards, `#121933` interactive controls, `#F2F6FF` primary ink, `#98A6C8` muted ink.
- **Light Mode Toggle:** `#FAFBFF` paper, `#FFFFFF` cards, `#0D1224` obsidian ink.
- **Official 7-Band Optical Spectrum (`OPTICAL_BAND_RGB`):**
  - White Core: `#F2F6FF`
  - Violet: `#BA72FF` · Blue: `#5294FF` · Cyan: `#00E5FF` · Green: `#34D399` · Amber: `#FACC15` · Orange: `#FB923C` · Red: `#FF5272`
- **Brand Assets (copied by `build_site.py` into `site/public/assets/`):**
  - `prism-logo-2d-mark.svg` (favicon + navbar mark)
  - `prism-logo-2d-wordmark.svg` & `prism-logo-2d-wordmark-light.svg`
  - `prism-logo-3d.obj` & `prism-logo-3d.mtl` (downloadable watertight 2-manifold 3D mesh)

## 3. Deliverables Inside `site/`
1. **`site/wrangler.jsonc`**:
   - Name: `"prismhz-web"`, `main: "worker.js"`, `compatibility_date: "2026-12-15"`
   - Static Assets binding: `"assets": { "directory": "./public", "binding": "ASSETS", "html_handling": "auto-trailing-slash" }`
   - Observability: `"observability": { "enabled": true, "traces": { "enabled": true } }`
   - Routes for custom domain `prismhz.dev` (and `www.prismhz.dev`) commented cleanly or configured via `routes` with `custom_domain: true`
2. **`site/worker.js`**:
   - Clean ES-module Worker (`export default { async fetch(request, env) { ... } }`)
   - `/api/health` -> JSON `{ ok: true, service: "prismhz.dev", zero_server_llm: true }`
   - Redirects `prismhz.com` / `www.prismhz.com` / `www.prismhz.dev` -> `https://prismhz.dev` (`301`)
   - Serves static assets via `env.ASSETS.fetch(request)` and adds strict security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `X-Frame-Options: DENY`).
   - Zero hardcoded secrets, zero unbounded `await response.text()` buffering, zero module-level mutable state.
3. **`site/build_site.py`** (100% pure Python stdlib!):
   - Copies brand SVGs + `.obj`/`.mtl` from `assets/logo/` into `site/public/assets/`
   - Bundles the minimal pure-stdlib Prism browser core (`prism/__init__.py`, `prism/skeleton.py`, `prism/skeleton_types.py`, `prism/bands.py`, `prism/prompt_lint.py`, `prism/log_filter.py`, `prism/watchdog.py`, `prism/eidophone.py`, plus `prism/lang_*.py` needed by `skeleton.py` — verify cleanly by importing `prism.skeleton`, `prism.bands`, `prism.prompt_lint` from the zip!) into `site/public/assets/prism_core.zip` (keep zip lean so browser Pyodide loads fast!)
   - Extracts real 3D scene JSON from `assets/logo/prism_logo_3d.py::crystal()` into `site/public/data/crystal_3d.json`
   - Runs **REAL** `prism.cli.run_repo_xray` on the Prism repo itself (or curated sample modules) + builds real preset code samples (Python, TypeScript, Rust, C++) with precomputed real Prism skeletons & band distributions into `site/public/data/lab_presets.json` so the entire site works **instantly at 0ms** even before Pyodide finishes warming up!
   - Self-verifies all generated JSON/zip/asset files exist and are valid, exiting `0`.
4. **`site/public/index.html`, `site/public/styles.css`, `site/public/app.js`**:
   - **Hero Section:**
     - Split hero: Left = Crystal Dispersion tagline (*"Give your coding agent the whole repo without paying for the whole repo"*), 1-click copy `uvx --from prism-tokens prism xray .` & `claude mcp add prism -- prism-mcp --root .` pills, quick links (`GitHub`, `Labs`, `3D OBJ`).
     - Right = **Live Interactive 3D Crystal Dispersion Canvas** (drag to orbit, scroll zoom, Explode 12-Band toggle, Glass/Wireframe/Caustic toggle, AND **live spectral coupling**: its 12 crystal facet intensities dynamically pulse to match the active file's 12-band token distribution in Lab 1!).
   - **Lab 1 — Live 12-Band Skeleton, Sidechain & Exact Hydration Mixer:**
     - Privacy badge: *"Runs locally in your browser — your code never leaves this tab."*
     - Optional lazy-load **Pyodide WASM engine** button ("Enable Live Python Engine (Pyodide)") that loads `assets/prism_core.zip` and runs real `prism.skeleton` + `prism.bands` + `FrozenPrefixSession` on arbitrary pasted code — PLUS instant 0ms precomputed/JS-engine mode on preset Python/TS/Rust/C++ files right on page load!
     - Interactive controls: file preset switcher + editable code input, **Sidechain Focus** (click any symbol to lock `[full]` and duck surrounding bands), **Click-to-Hydrate** (appends verbatim source lines to Turn 2 tail while keeping Turn-1 `prefix_sha256` **LOCKED**, displaying live `Raw → Skeleton → Turn 2` token counts, compression ratio `Nx`, and `0.10x` KV-cache savings!), and copyable local CLI command.
   - **Lab 2 — Interactive Repo X-Ray Explorer (`prism xray .`):**
     - Displays real measured X-Ray telemetry from `data/lab_presets.json` (Prism self-X-Ray + flagship OSS repo profiles like `allenai/dolma` & `allenai/OLMo` from `README.md`), interactive SVG **Dependency Cycle & Untested Hub Graph** (click a cycle to highlight the single weakest import edge to cut!), and filterable LLM Scar cards.
   - **Lab 3 — Prompt-Lint 4-Part Signal Contract Studio (`prism.prompt_lint`):**
     - Paste or pick a coding-agent prompt -> live 4-slot scorecard (**Anchor**, **Passband**, **Boundary Invariants**, **De-Esser**) + Kolmogorov floor gauge + copyable `python3 -m prism.prompt_lint` command (runs instant deterministic JS scorer mirroring `prism/prompt_lint.py` AND upgrades to real Python `prism.prompt_lint` when Pyodide is active!).
   - **Dark / Light Theme Toggle**, responsive layout, zero broken links, touch-safe canvas (`touch-action: none`, `pointercancel`).

## 4. Boundary Invariants
- Never modify anything under `prism/` or `tests/` in this worktree (keep `tests/test_zero_deps.py` 100% green).
- Stay strictly inside `site/`.
- Oracle: `python3 site/build_site.py` exits `0`, `node --check site/public/app.js` and `node --check site/worker.js` exit `0`, and `site/public/index.html` parses cleanly with all local asset paths present.
