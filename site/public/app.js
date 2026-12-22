/* prismhz.dev — Prism Interactive Web Lab (3D Crystal + 12-Band Mixer + X-Ray + Prompt-Lint) */

const BAND_COLORS = [
  "#5294FF", "#00E5FF", "#FB923C", "#FACC15", "#FF5272", "#BA72FF",
  "#34D399", "#00E5FF", "#BA72FF", "#5294FF", "#98A6C8", "#FF5272",
];

const SE_BAND_SHORT = {
  MODEL: "MODL", TYPES: "TYPE", CONTROLLER: "CTRL", CONTRACT: "CNTR",
  VIEW: "VIEW", INTERACTION: "UI/X", INTEGRATION: "INTG", UNIT: "UNIT",
  DOMAIN: "DOMN", ARCH: "ARCH", PROCESS: "PROC", DEVOPS: "DOPS",
};

const PROMPT_EXAMPLES = {
  "Scoped change": `Anchor: Edit \`prism/bands.py::multiband_compress_bands\` (L85-L120) and \`tests/test_skeleton.py\`.
Done when: \`pytest -q tests/test_zero_deps.py tests/test_skeleton.py\` exits 0 with 0 failures.
Bounds: Never add third-party imports inside \`prism/\`; preserve 100% lossless hydration and fail closed on invalid thresholds.
Output: Concise summary in <= 5 bullets.`,
  "Vague request": `Can you please clean up the compression code so it is faster and better? Thanks!`,
  "Multi-file change": `Anchor: Update \`prism/bands.py\`, \`prism/skeleton.py\`, \`prism/cli.py\`, and \`tests/test_skeleton.py\`.
Done when: \`pytest -q tests/test_zero_deps.py tests/test_skeleton.py\` exits 0.
Bounds: Never break zero-dep stdlib rules; keep hydration exact.
Output: Brief diff in <= 4 bullets.`,
};

const $ = (id) => document.getElementById(id);
const estTokens = (text) => Math.max(1, Math.round((text || "").length / 4));

function hexToRgb(h) {
  return [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
}
function rgbaHex(h, a) {
  const [r, g, b] = hexToRgb(h);
  return `rgba(${r},${g},${b},${a})`;
}
function mixHex(a, b, t) {
  const ca = hexToRgb(a), cb = hexToRgb(b);
  return `rgb(${Math.round(ca[0] + (cb[0] - ca[0]) * t)},${Math.round(ca[1] + (cb[1] - ca[1]) * t)},${Math.round(ca[2] + (cb[2] - ca[2]) * t)})`;
}

async function sha256Hex(text) {
  if (globalThis.crypto && crypto.subtle) {
    const buf = new TextEncoder().encode(text);
    const hash = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(hash)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, "0").repeat(8);
}

function announce(msg) {
  const el = $("status");
  if (el) el.textContent = msg;
}

// ------------------------------------------------------------ 3D Crystal Hero
function initCrystal(scene, getBandBoost) {
  const canvas = $("crystal");
  if (!canvas || !scene) return;
  const ctx = canvas.getContext("2d");

  let yaw = scene.yaw ?? 0.11;
  let pitch = scene.pitch ?? -0.26;
  let zoom = 1.0;
  let mode = "Glass + Mesh";
  let explodeTarget = 0.0;
  let explodeNow = 0.0;
  let dragging = false;
  let lastX = 0, lastY = 0;

  function rotate3(p, y, pt) {
    const cy = Math.cos(y), sy = Math.sin(y);
    const cp = Math.cos(pt), sp = Math.sin(pt);
    const x1 = p[0] * cy + p[2] * sy;
    const z1 = p[2] * cy - p[0] * sy;
    return [x1, p[1] * cp - z1 * sp, z1 * cp + p[1] * sp];
  }
  const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const norm3 = (a) => {
    const l = Math.hypot(a[0], a[1], a[2]) || 1;
    return [a[0] / l, a[1] / l, a[2] / l];
  };

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(240, Math.floor(rect.width));
    const h = Math.max(240, Math.floor(rect.height));
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { w, h };
  }

  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    yaw += (e.clientX - lastX) * 0.0085;
    pitch = Math.max(-1.42, Math.min(1.42, pitch + (e.clientY - lastY) * 0.0085));
    lastX = e.clientX;
    lastY = e.clientY;
  });
  const stopDrag = () => { dragging = false; };
  canvas.addEventListener("pointerup", stopDrag);
  canvas.addEventListener("pointercancel", stopDrag);
  canvas.addEventListener("lostpointercapture", stopDrag);
  canvas.addEventListener("wheel", (e) => {
    if (!e.deltaY) return;
    e.preventDefault();
    zoom = Math.max(0.65, Math.min(1.85, zoom * (e.deltaY > 0 ? 0.93 : 1.07)));
  }, { passive: false });
  canvas.addEventListener("dblclick", () => {
    yaw = scene.yaw ?? 0.11;
    pitch = scene.pitch ?? -0.26;
    zoom = 1.0;
  });
  canvas.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { yaw -= 0.14; e.preventDefault(); }
    else if (e.key === "ArrowRight") { yaw += 0.14; e.preventDefault(); }
    else if (e.key === "ArrowUp") { pitch = Math.max(-1.42, pitch - 0.12); e.preventDefault(); }
    else if (e.key === "ArrowDown") { pitch = Math.min(1.42, pitch + 0.12); e.preventDefault(); }
    else if (e.key === "+" || e.key === "=") { zoom = Math.min(1.85, zoom * 1.08); e.preventDefault(); }
    else if (e.key === "-") { zoom = Math.max(0.65, zoom * 0.92); e.preventDefault(); }
  });

  const explodeBtn = $("explode");
  if (explodeBtn) {
    explodeBtn.addEventListener("click", () => {
      const next = explodeBtn.getAttribute("aria-pressed") !== "true";
      explodeBtn.setAttribute("aria-pressed", String(next));
      explodeTarget = next ? 0.56 : 0.0;
    });
  }
  const modeSel = $("mode");
  if (modeSel) {
    modeSel.addEventListener("change", () => { mode = modeSel.value; });
  }

  let lastTs = performance.now();
  const lightDir = norm3([-0.35, 0.46, 1.0]);

  function draw(now) {
    const dt = Math.min(0.05, (now - lastTs) / 1000);
    lastTs = now;
    if (!dragging) yaw += dt * 0.34;
    explodeNow += (explodeTarget - explodeNow) * Math.min(1, dt * 8);

    const { w: W, h: H } = resize();
    const lightTheme = document.documentElement.classList.contains("light");
    const cx = W * 0.5, cy = H * 0.5;
    const baseScale = Math.min(W, H) * 0.38 * zoom;
    const dist = scene.distance ?? 4.6;
    const boosts = getBandBoost();

    ctx.clearRect(0, 0, W, H);

    const project = (v3) => {
      const s = (baseScale * dist) / (dist - v3[2]);
      return [cx + s * v3[0], cy - s * v3[1], v3[2]];
    };

    const rv = scene.vertices.map((v) => rotate3(v, yaw, pitch));
    const pv = rv.map(project);
    const origin = project([0, 0, 0]);

    // Spectral halo bloom across all 12 Platonic icosahedron vertices (1-to-1 with 12 SE bands)
    const nShell = scene.shell_vertex_count ?? 12;
    if (mode !== "Pure Wireframe") {
      ctx.save();
      ctx.globalCompositeOperation = lightTheme ? "multiply" : "lighter";
      for (let i = 0; i < nShell; i++) {
        const p = pv[i];
        const r = baseScale * (mode === "Caustics" ? 0.56 : 0.40);
        const col = scene.hues[i];
        const g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        g.addColorStop(0, col);
        g.addColorStop(1, rgbaHex(col, 0));
        const boost = 0.85 + 0.55 * (boosts[i % 12] || 0);
        ctx.globalAlpha = Math.min(1, (lightTheme ? 0.045 : (mode === "Caustics" ? 0.14 : 0.075)) * boost);
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(p[0], p[1], r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    const passes = [[], [], []];
    for (let idx = 0; idx < scene.faces.length; idx++) {
      const f = scene.faces[idx];
      const isCore = f.style === "core";
      const bandBoost = isCore ? 0 : (boosts[f.layer % 12] || 0);
      const shift = isCore ? 0 : explodeNow * 0.28 + bandBoost * 0.06;
      const fn = norm3(rotate3(f.n, yaw, pitch));
      const fpBase = rotate3(f.p, yaw, pitch);
      const fp = [fpBase[0] + fn[0] * shift, fpBase[1] + fn[1] * shift, fpBase[2] + fn[2] * shift];
      const eye = norm3([-fp[0], -fp[1], dist - fp[2]]);
      const facing = dot3(fn, eye);
      const fresnel = 0.04 + 0.96 * Math.pow(1 - Math.abs(facing), 5);
      if (isCore && facing <= 0) continue;
      const pts = f.ids.map((vi) => {
        const v = rv[vi];
        return project([v[0] + fn[0] * shift, v[1] + fn[1] * shift, v[2] + fn[2] * shift]);
      });
      passes[isCore ? 1 : (facing > 0 ? 2 : 0)].push({ z: fp[2], f, fn, fresnel, pts, isCore, bandBoost });
    }

    for (let layer = 0; layer < 3; layer++) {
      const group = passes[layer].sort((a, b) => a.z - b.z);

      if (layer === 1) {
        ctx.save();
        ctx.lineCap = "round";
        for (const [i, j] of scene.rays) {
          const fa = scene.faces[i], fb = scene.faces[j];
          const pa = project(rotate3(fa.p, yaw, pitch));
          const nb = norm3(rotate3(fb.n, yaw, pitch));
          const pb3 = rotate3(fb.p, yaw, pitch);
          const s = explodeNow * 0.28 + (boosts[fb.layer % 12] || 0) * 0.06;
          const pb = project([pb3[0] + nb[0] * s, pb3[1] + nb[1] * s, pb3[2] + nb[2] * s]);
          const col = scene.palette[fb.band ?? 0];
          const g = ctx.createLinearGradient(pa[0], pa[1], pb[0], pb[1]);
          g.addColorStop(0, "#FFFFFF");
          g.addColorStop(0.45, mixHex(col, "#FFFFFF", 0.55));
          g.addColorStop(1, col);
          ctx.strokeStyle = g;
          ctx.globalAlpha = 0.25;
          ctx.lineWidth = mode === "Caustics" ? 8.5 : 5.5;
          ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
          ctx.globalAlpha = 0.92;
          ctx.lineWidth = 1.9;
          ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
        }
        const hr = baseScale * 0.54;
        const hg = ctx.createRadialGradient(origin[0], origin[1], 0, origin[0], origin[1], hr);
        hg.addColorStop(0, lightTheme ? "rgba(82,148,255,0.44)" : "rgba(255,255,255,0.72)");
        hg.addColorStop(0.36, lightTheme ? "rgba(186,114,255,0.14)" : "rgba(242,246,255,0.20)");
        hg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = hg;
        ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(origin[0], origin[1], hr, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }

      for (const item of group) {
        const { f, fn, fresnel, pts, isCore, bandBoost } = item;
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        ctx.lineTo(pts[1][0], pts[1][1]);
        ctx.lineTo(pts[2][0], pts[2][1]);
        ctx.closePath();

        if (mode !== "Pure Wireframe" || isCore) {
          const sortedPts = pts.slice().sort(
            (a, b) => Math.hypot(a[0] - origin[0], a[1] - origin[1]) - Math.hypot(b[0] - origin[0], b[1] - origin[1])
          );
          const grad = ctx.createLinearGradient(sortedPts[0][0], sortedPts[0][1], sortedPts[2][0], sortedPts[2][1]);
          const cols = isCore ? f.colors : f.colors.slice().reverse();
          grad.addColorStop(0, cols[0]);
          grad.addColorStop(0.5, cols[1]);
          grad.addColorStop(1, cols[2]);
          let op = isCore ? 0.96 : ({ facet: 0.56, window: 0.42, belt: 0.78, kite: 0.62, table: 0.14 }[f.style] ?? 0.52);
          if (!isCore) {
            op = Math.min(0.94, op + 0.40 * fresnel + bandBoost * 0.16 + (lightTheme ? 0.08 : 0));
            if (mode === "Caustics") op *= 0.68;
            if (layer === 0) op *= 0.52;
          }
          ctx.fillStyle = grad;
          ctx.globalAlpha = Math.min(1, op);
          ctx.fill();

          const spec = Math.pow(Math.max(0, dot3(fn, lightDir)), 20);
          if (spec > 0.02) {
            ctx.fillStyle = "#FFFFFF";
            ctx.globalAlpha = Math.min(0.65, spec * (0.34 + 0.18 * bandBoost));
            ctx.fill();
          }
        }

        for (let e = 0; e < 3; e++) {
          const a = pts[e], b = pts[(e + 1) % 3];
          const ia = f.ids[e], ib = f.ids[(e + 1) % 3];
          let ca = ia < nShell ? scene.hues[ia] : "#FFFFFF";
          let cb = ib < nShell ? scene.hues[ib] : "#FFFFFF";
          if (lightTheme && !isCore) {
            ca = mixHex(ca, "#203178", 0.25);
            cb = mixHex(cb, "#203178", 0.25);
          }
          const eg = ctx.createLinearGradient(a[0], a[1], b[0], b[1]);
          eg.addColorStop(0, ca);
          eg.addColorStop(1, cb);
          const w = (layer === 0 ? 0.9 : 1.7) + 1.3 * fresnel + (mode === "Pure Wireframe" ? 0.55 : 0);
          ctx.strokeStyle = eg;
          ctx.lineWidth = w;
          ctx.globalAlpha = layer === 0 ? 0.35 : (isCore ? 0.95 : 0.92);
          ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();

          if (layer > 0) {
            ctx.strokeStyle = "#FFFFFF";
            ctx.lineWidth = w * 0.30;
            ctx.globalAlpha = 0.34 + 0.42 * fresnel;
            ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
          }
        }
      }
    }

    // Luminous 12-vertex spectral nodes on front shell (fade out while exploding)
    const nodeFade = Math.max(0, 1 - explodeNow * 2.5);
    if (nodeFade > 0.01) {
      for (let i = 0; i < nShell; i++) {
        const p = pv[i];
        if (p[2] < -0.22 && mode !== "Pure Wireframe") continue;
        const col = scene.hues[i];
        const b = boosts[i % 12] || 0;
        const glowR = 9.5 + 4.0 * b;
        ctx.save();
        const ng = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], glowR);
        ng.addColorStop(0, col);
        ng.addColorStop(1, rgbaHex(col, 0));
        ctx.fillStyle = ng;
        ctx.globalAlpha = Math.min(1, 0.72 + 0.25 * b) * nodeFade;
        ctx.beginPath(); ctx.arc(p[0], p[1], glowR, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = nodeFade;
        ctx.fillStyle = "#FFFFFF";
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.1;
        ctx.beginPath(); ctx.arc(p[0], p[1], 2.3 + 0.8 * b, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.restore();
      }
    }

    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
}

// ------------------------------------------------ JS Fallback Skeleton Preview
function jsPreviewAnalyze(source, path, bandKeys) {
  const lines = source.split("\n");
  const bands = Object.fromEntries(bandKeys.map((k) => [k, 0]));
  const events = [];
  const declRx = /^(?:\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|interface|type|pub\s+(?:fn|struct|enum)|fn|struct|void|double|int|bool|std::\S+)\s+([A-Za-z_][A-Za-z0-9_]*))/;

  const isTest = /test/i.test(path);
  const isUi = /\.(tsx?|jsx?)$/i.test(path);

  let current = null;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const m = line.match(declRx);
    if (m) {
      if (current) {
        current.end = i;
        events.push(current);
      }
      const sig = line.trim().slice(0, 72);
      const isType = /\b(?:class|interface|struct|type|enum)\b/.test(line);
      const band = isTest ? "UNIT" : (isType ? "TYPES" : (isUi ? "VIEW" : "MODEL"));
      current = { id: `${path}::${m[1]}`, start: i + 1, end: i + 1, band, signature: sig };
    }
  }
  if (current) {
    current.end = lines.length;
    events.push(current);
  }
  if (!events.length) {
    events.push({ id: `${path}::module`, start: 1, end: Math.max(1, lines.length), band: "MODEL", signature: path });
  }
  for (const ev of events) {
    const body = lines.slice(ev.start - 1, ev.end).join("\n");
    bands[ev.band] = (bands[ev.band] || 0) + estTokens(body);
  }
  return { source, path, bands, events };
}

function buildJsFrozenPrefix(analysis, focusId, blindMode = false) {
  const lines = analysis.source.split("\n");
  if (blindMode) {
    const ext = (analysis.path.includes(".") ? "." + analysis.path.split(".").pop() : "text");
    const out = [
      `# PRISM SKELETON (BLIND · JS PREVIEW) | sidechain=${focusId ? "on" : "off"} | addresses only`,
      `## @F0 (${ext})`,
    ];
    for (const ev of analysis.events) {
      if (focusId && ev.id === focusId) {
        out.push(`[${ev.band}:full] L${ev.start}-L${ev.end}`);
        out.push(lines.slice(ev.start - 1, ev.end).join("\n"));
      } else {
        out.push(`[${ev.band}:addr] L${ev.start}-L${ev.end}`);
      }
    }
    return out.join("\n");
  }
  const out = [
    `# PRISM SKELETON (JS PREVIEW) | ${analysis.path} | sidechain=${focusId || "off"}`,
    `## ${analysis.path}`,
  ];
  for (const ev of analysis.events) {
    const shortId = ev.id.startsWith(analysis.path) ? ev.id.slice(analysis.path.length) || ev.id : ev.id;
    if (focusId && ev.id === focusId) {
      out.push(`[${ev.band}:full] ${shortId} (L${ev.start}-L${ev.end})`);
      out.push(lines.slice(ev.start - 1, ev.end).join("\n"));
    } else {
      out.push(`[${ev.band}:stub] ${shortId} (L${ev.start}-L${ev.end}): ${ev.signature}`);
    }
  }
  return out.join("\n");
}

// ------------------------------------------------------ Lazy Pyodide Runtime
let pyodideInstance = null;
let pyodideLoading = false;

async function loadPyodideEngine(onReady) {
  if (pyodideInstance || pyodideLoading) return;
  const btn = $("wasm");
  pyodideLoading = true;
  btn.disabled = true;
  btn.textContent = "Loading Pyodide WASM (~6 MB)…";
  announce("Loading Pyodide Python WebAssembly runtime locally in your browser…");
  try {
    const mod = await import("https://cdn.jsdelivr.net/pyodide/v0.27.5/full/pyodide.mjs");
    const py = await mod.loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/" });
    const zipResp = await fetch("assets/prism_core.zip");
    if (!zipResp.ok) throw new Error(`prism_core.zip HTTP ${zipResp.status}`);
    const zipBytes = new Uint8Array(await zipResp.arrayBuffer());
    py.FS.writeFile("/prism_core.zip", zipBytes);
    await py.runPythonAsync(`
import sys, json
if "/prism_core.zip" not in sys.path:
    sys.path.insert(0, "/prism_core.zip")
import prism.skeleton, prism.bands, prism.prompt_lint
from lab import analyze as _prism_analyze

def _browser_analyze(src, path, focus):
    return json.dumps(_prism_analyze(src, path, focus=focus, presets=False))

def _browser_lint(prompt_text):
    rep = prism.prompt_lint.lint_prompt(prompt_text)
    if hasattr(rep, "__dict__"):
        d = dict(rep.__dict__)
    elif isinstance(rep, dict):
        d = rep
    else:
        d = {"raw": str(rep)}
    return json.dumps(d, default=str)
`);
    pyodideInstance = py;
    btn.textContent = "Live Python WASM Active ✓";
    announce("Pyodide WASM active — running real pure-stdlib Prism Python locally in your browser.");
    onReady();
  } catch (err) {
    pyodideLoading = false;
    btn.disabled = false;
    btn.textContent = "Retry Python WASM";
    announce(`Pyodide load failed (${err.message}); staying in instant local mode.`);
  }
}

// -------------------------------------------------------- Lab 2: Repo X-Ray
function initXRay(data) {
  const reportsEl = $("reports");
  const graphEl = $("graph");
  const cutEl = $("cut");
  const hubsEl = $("hubs");
  const hubNoteEl = $("hubNote");
  const sevEl = $("severity");
  const scarsEl = $("scars");

  const prismRepo = data.xray || {};
  const prismArch = prismRepo.architecture || {};
  const prismCycles = (prismArch.top_cycles || []).map((c) => {
    if (Array.isArray(c) && c.length >= 2) return [String(c[0]), String(c[1]), `${c.length} modules`];
    if (c && typeof c === "object") return [String(c.cut_from || c.nodes?.[0] || "a"), String(c.cut_to || c.nodes?.[1] || "b"), `${(c.nodes || []).length || 2} modules`];
    return [String(c), "", "cycle"];
  });
  const prismHubs = (prismArch.untested_hubs || []).map((h) => [h.file || String(h), h.degree ?? 0]);

  const catalog = {
    "allenai/dolma": {
      label: "allenai/dolma (200f · 4.36×)",
      cycles: data.profiles["allenai/dolma"]?.cycles || [],
      hubs: data.profiles["allenai/dolma"]?.hubs || [],
      hubCount: data.profiles["allenai/dolma"]?.hub_count ?? 0,
      scars: data.profiles["allenai/dolma"]?.scars || [],
    },
    "prism (live scan)": {
      label: `prism (${prismRepo.files || 0}f · ${prismRepo.compression?.multiband_ratio || prismRepo.compression?.stub_ratio || "—"}×)`,
      cycles: prismCycles,
      hubs: prismHubs.slice(0, 6),
      hubCount: prismArch.untested_hubs_count ?? prismHubs.length,
      scars: prismRepo.scars || [],
    },
    "allenai/OLMo": {
      label: "allenai/OLMo (4-node core cycle)",
      cycles: data.profiles["allenai/OLMo"]?.cycles || [],
      hubs: data.profiles["allenai/OLMo"]?.hubs || [],
      hubCount: 0,
      scars: data.profiles["allenai/OLMo"]?.scars || [],
    },
  };

  let activeKey = "allenai/dolma";
  let selectedCycle = 0;

  function renderGraph(cycles) {
    graphEl.textContent = "";
    const NS = "http://www.w3.org/2000/svg";
    const mk = (tag, attrs = {}, text = null) => {
      const el = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
      if (text !== null) el.textContent = text;
      return el;
    };

    if (!cycles.length) {
      graphEl.appendChild(mk("rect", { x: 16, y: 24, width: 408, height: 126, rx: 14, fill: "none", stroke: "#34D399", "stroke-dasharray": "5 5", opacity: 0.65 }));
      graphEl.appendChild(mk("text", { x: 220, y: 86, "text-anchor": "middle", fill: "#34D399", "font-size": 14 }, "0 dependency cycles detected (clean DAG)"));
      graphEl.appendChild(mk("text", { x: 220, y: 108, "text-anchor": "middle", fill: "#98A6C8", "font-size": 11 }, "Switch to allenai/dolma or OLMo to explore cycle edge cuts."));
      cutEl.textContent = "Zero import cycles in this scan — nothing to decouple.";
      return;
    }

    selectedCycle = Math.min(selectedCycle, cycles.length - 1);
    const rowH = cycles.length === 1 ? 140 : 76;
    cycles.forEach((cyc, idx) => {
      const [a, b, span] = cyc;
      const y = cycles.length === 1 ? 89 : 46 + idx * rowH;
      const isSel = idx === selectedCycle;
      const g = mk("g", { tabindex: "0", role: "button", "aria-label": `Cycle ${idx + 1}: ${a} to ${b}` });
      g.appendChild(mk("rect", {
        x: 10, y: y - 28, width: 420, height: 56, rx: 12,
        fill: isSel ? "rgba(0,229,255,0.08)" : "rgba(255,255,255,0.02)",
        stroke: isSel ? "#00E5FF" : "#25304a", "stroke-width": isSel ? 1.5 : 1,
      }));
      // Top return edge
      g.appendChild(mk("path", {
        d: `M 162 ${y - 8} Q 220 ${y - 24} 278 ${y - 8}`,
        fill: "none", stroke: isSel ? "#FF5272" : "#5294FF",
        "stroke-width": isSel ? 2.4 : 1.4, "stroke-dasharray": isSel ? "4 3" : "none",
      }));
      // Bottom edge
      g.appendChild(mk("path", {
        d: `M 278 ${y + 8} Q 220 ${y + 24} 162 ${y + 8}`,
        fill: "none", stroke: "#5294FF", "stroke-width": 1.4, opacity: 0.75,
      }));
      // Node A & Node B pills
      g.appendChild(mk("rect", { x: 20, y: y - 16, width: 142, height: 32, rx: 8, fill: "#121933", stroke: isSel ? "#BA72FF" : "#25304a" }));
      g.appendChild(mk("text", { x: 91, y: y + 4, "text-anchor": "middle", "font-size": 10.5 }, a.slice(0, 20)));
      g.appendChild(mk("rect", { x: 278, y: y - 16, width: 142, height: 32, rx: 8, fill: "#121933", stroke: isSel ? "#00E5FF" : "#25304a" }));
      g.appendChild(mk("text", { x: 349, y: y + 4, "text-anchor": "middle", "font-size": 10.5 }, b.slice(0, 20)));
      g.appendChild(mk("text", { x: 220, y: y + 4, "text-anchor": "middle", fill: isSel ? "#FF5272" : "#98A6C8", "font-size": 9.5 }, isSel ? "✂ CUT" : span));

      const pick = () => { selectedCycle = idx; renderGraph(cycles); };
      g.addEventListener("click", pick);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      graphEl.appendChild(g);
    });

    const [a, b, span] = cycles[selectedCycle];
    cutEl.textContent = `Weakest edge to cut (${span}): ${a}  →  ${b}`;
  }

  function renderScars(scars) {
    scarsEl.textContent = "";
    const filter = (sevEl.value || "All severities").toLowerCase();
    const list = scars.filter((s) => filter === "all severities" || (s.severity || "").toLowerCase() === filter);
    if (!list.length) {
      const p = document.createElement("p");
      p.textContent = scars.length ? `No ${sevEl.value.toLowerCase()}-severity scars in this report.` : "Zero deterministic eval/security scars flagged in this report.";
      scarsEl.appendChild(p);
      return;
    }
    for (const s of list) {
      const art = document.createElement("article");
      const sm = document.createElement("small");
      sm.textContent = `[${(s.severity || "high").toUpperCase()}] ${s.scar_type || "scar"} · ${s.file || ""}`;
      const p = document.createElement("p");
      p.textContent = s.detail || s.evidence || "";
      art.append(sm, p);
      scarsEl.appendChild(art);
    }
  }

  function renderReport() {
    const rec = catalog[activeKey];
    for (const btn of reportsEl.querySelectorAll("button")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.key === activeKey));
    }
    renderGraph(rec.cycles);
    hubsEl.textContent = "";
    if (!rec.hubs.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 2;
      td.textContent = "No untested hubs listed for this excerpt.";
      tr.appendChild(td);
      hubsEl.appendChild(tr);
    } else {
      for (const [mod, deg] of rec.hubs) {
        const tr = document.createElement("tr");
        const td1 = document.createElement("td"); td1.textContent = mod;
        const td2 = document.createElement("td"); td2.textContent = String(deg);
        tr.append(td1, td2);
        hubsEl.appendChild(tr);
      }
    }
    hubNoteEl.textContent = rec.hubCount > rec.hubs.length
      ? `Showing top ${rec.hubs.length} of ${rec.hubCount} high-coupling modules with 0 test reachability.`
      : `${rec.hubCount} high-coupling module(s) with 0 test reachability.`;
    renderScars(rec.scars);
  }

  reportsEl.textContent = "";
  for (const [key, rec] of Object.entries(catalog)) {
    const b = document.createElement("button");
    b.dataset.key = key;
    b.textContent = rec.label;
    b.addEventListener("click", () => { activeKey = key; selectedCycle = 0; renderReport(); });
    reportsEl.appendChild(b);
  }
  sevEl.addEventListener("change", () => renderScars(catalog[activeKey].scars));
  renderReport();
}

// ------------------------------------------------------ Lab 3: Prompt-Lint
function initPromptLint(patterns) {
  const exSel = $("examples");
  const ta = $("prompt");
  const scoreEl = $("score");
  const slotsEl = $("slots");
  const floorEl = $("floor");
  const riskEl = $("risk");

  const rx = (key, fallback, flags = "i") => {
    try {
      if (!patterns || !patterns[key]) return fallback;
      // Strip Python inline flags like (?i) / (?m) that JS RegExp rejects
      const clean = patterns[key].replace(/^\(\?[a-zA-Z]+\)/, "");
      return new RegExp(clean, flags);
    } catch { return fallback; }
  };
  const rSurface = rx("_SURFACE_RX", /\b(?:worktree|branch|repo(?:sitory)?|cli|mcp)\b/i);
  const rPath = rx("_PROSE_PATH_RX", /([A-Za-z0-9_.-]+\/[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)/gi, "gi");
  const rFile = rx("_PROSE_FILE_RX", /\b([A-Za-z0-9_.-]+\.(?:py|ts|tsx|js|jsx|rs|go|cpp|c|h|md|jsonc?|toml|sql|sh))\b/gi, "gi");
  const rBacktick = rx("_PROSE_BACKTICK_RX", /`([^`\n]{2,120})`/g, "g");
  const rPassband = rx("_PASSBAND_RX", /\b(?:done\s+when|pytest|exit\s+(?:code\s+)?0|tests?\s+pass|verify\s+with|assert)\b/i);
  const rNeg = rx("_PROSE_NEG_BOUND_RX", /\b(?:never|must\s+not|do\s+not|don't|fail[- ]closed|only)\b/gi, "gi");
  const rPos = rx("_POS_BOUND_RX", /\b(?:preserve|keep\s+.{1,40}\s+unchanged|strictly|invariant|unchanged)\b/gi, "gi");
  const rDeesser = rx("_DEESSER_RX", /(?:(?:<=|≤)\s*\d+\s*(?:lines?|bullets?|words?|tokens?)\b|\b(?:concise|succinct|brief|bullets?\s+only|one[- ]line)\b)/i);

  function scorePrompt() {
    const text = (ta.value || "").trim();
    const tok = text ? estTokens(text) : 0;

    if (pyodideInstance) {
      try {
        const rep = JSON.parse(pyodideInstance.globals.get("_browser_lint")(text));
        const sl = rep.slots || {};
        const pyChecks = [
          ["1. Anchor (30 pts)", Boolean(sl.anchor?.present), (sl.anchor?.anchors?.length ? `${sl.anchor.anchors.length} exact anchor(s)` : (sl.anchor?.surface ? "Surface only" : "Missing file/symbol anchor"))],
          ["2. Passband / Done-When (25 pts)", Boolean(sl.passband?.present), (sl.passband?.signals?.length ? sl.passband.signals.slice(0, 2).join(", ") : "Missing Done-When / test oracle")],
          ["3. Boundary Invariants (30 pts)", Boolean(sl.stopband?.present), (sl.stopband?.count ? `${sl.stopband.count} explicit bound(s)` : "Add explicit invariant (never / preserve)")],
          ["4. De-Esser Output Cap (15 pts)", Boolean(sl.deesser?.present), (sl.deesser?.signals?.length ? sl.deesser.signals.slice(0, 2).join(", ") : "Add concise / capped output contract")],
        ];
        const fileSet = new Set([...text.matchAll(rPath), ...text.matchAll(rFile)].map((m) => (m[1] || m[0]).split("/").pop().toLowerCase()));
        renderScore(rep.score ?? 0, rep.tokens ?? tok, pyChecks, fileSet.size, `Pyodide Python · Grade ${rep.grade || ""}`.trim());
        return;
      } catch { /* fall through to exact JS parity scorer */ }
    }

    const paths = [...text.matchAll(rPath)].map((m) => m[1] || m[0]);
    const files = [...text.matchAll(rFile)].map((m) => m[1] || m[0]);
    const syms = [...text.matchAll(rBacktick)].map((m) => m[1] || m[0]);
    const anchorHits = new Set([...paths, ...files, ...syms]);
    const hasSurface = rSurface.test(text);
    const hasAnchor = anchorHits.size > 0 || hasSurface;

    const hasPassband = rPassband.test(text);
    const negHits = [...text.matchAll(rNeg)].length + [...text.matchAll(rPos)].length;
    const negPer100 = tok ? (100 * negHits) / tok : 0;
    const hasStopband = negHits >= 1;
    const hasDeesser = rDeesser.test(text);

    // Exact prism/prompt_lint.py weighting (Anchor 30, Passband 25, Stopband 30, De-Esser 15)
    let score = 0;
    if (anchorHits.size > 0) score += 30;
    else if (hasSurface) score += 18;
    if (hasPassband) score += 25;
    if (negHits >= 2 || (negHits >= 1 && negPer100 >= 1.0)) score += 30;
    else if (negHits === 1) score += 20;
    if (hasDeesser) score += 15;
    if (!hasPassband) score = Math.min(score, 64);

    const fileSet = new Set([...paths, ...files].map((f) => f.split("/").pop().toLowerCase()));
    const checks = [
      ["1. Anchor (30 pts)", hasAnchor, anchorHits.size ? `${anchorHits.size} exact file/symbol anchor(s)` : (hasSurface ? "Repo/surface only — name exact file/symbol" : "Missing concrete file path or symbol anchor")],
      ["2. Passband / Done-When (25 pts)", hasPassband, hasPassband ? "Concrete Done-When / test oracle present" : "Missing Done-When or runnable verification command"],
      ["3. Boundary Invariants (30 pts)", hasStopband, hasStopband ? `${negHits} explicit bound(s) guarding edge cases` : "Add explicit invariant (never / preserve / fail-closed)"],
      ["4. De-Esser Output Cap (15 pts)", hasDeesser, hasDeesser ? "Concise / capped output contract set" : "Add output cap (e.g. concise / <= 5 bullets)"],
    ];
    renderScore(score, tok, checks, fileSet.size, "Exact JS parity");
  }

  function renderScore(score, tok, checks, fileCount, engineLabel) {
    const passed = Array.isArray(checks) ? checks.filter((c) => c[1]).length : 0;
    scoreEl.textContent = `${score}/100 (${passed}/4 slots) · ~${tok} tok`;
    scoreEl.className = score >= 80 ? "push ok" : "push warn";

    slotsEl.textContent = "";
    if (Array.isArray(checks)) {
      for (const [label, ok, note] of checks) {
        const row = document.createElement("div");
        const left = document.createElement("span");
        left.textContent = `${ok ? "✓" : "✗"} ${label}`;
        left.className = ok ? "ok" : "warn";
        const right = document.createElement("small");
        right.textContent = note;
        row.append(left, right);
        slotsEl.appendChild(row);
      }
    }

    floorEl.value = Math.min(190, tok);
    if (fileCount >= 4 && tok < 190) {
      riskEl.textContent = `Kolmogorov floor warning: ${fileCount} files in ~${tok} tok (< 190 tok floor) risks multi-turn rework thrash. (${engineLabel})`;
      riskEl.className = "warn";
    } else if (tok < 35) {
      riskEl.textContent = `Under-specified (~${tok} tok): add Anchor + Done-When + Bounds. (${engineLabel})`;
      riskEl.className = "warn";
    } else {
      riskEl.textContent = `Healthy signal density (~${tok} tok across ${fileCount} file ref${fileCount === 1 ? "" : "s"}). (${engineLabel})`;
      riskEl.className = "ok";
    }
  }

  exSel.addEventListener("change", () => {
    ta.value = PROMPT_EXAMPLES[exSel.value] || "";
    scorePrompt();
  });
  ta.addEventListener("input", scorePrompt);
  ta.value = PROMPT_EXAMPLES[exSel.value] || PROMPT_EXAMPLES["Scoped change"];
  scorePrompt();
  return scorePrompt;
}

// --------------------------------- Pure-JS Platonic 4-Shell & 1D FFT Parity
function jsPlatonicTransform(vals12, adjacency) {
  const x = vals12.map((v) => Math.log1p(Math.max(0, Number(v) || 0)));
  const xEven = new Array(12).fill(0);
  const xOdd = new Array(12).fill(0);
  for (let k = 0; k < 6; k++) {
    const e = 0.5 * (x[2 * k] + x[2 * k + 1]);
    const o = 0.5 * (x[2 * k] - x[2 * k + 1]);
    xEven[2 * k] = e; xEven[2 * k + 1] = e;
    xOdd[2 * k] = o;  xOdd[2 * k + 1] = -o;
  }
  const mean = x.reduce((s, v) => s + v, 0) / 12;
  const pDc = new Array(12).fill(mean);
  const pQuad = xEven.map((v) => v - mean);
  const invSqrt5 = 1 / Math.sqrt(5);
  const axOdd = adjacency.map((nbrs) => nbrs.reduce((s, j) => s + xOdd[j], 0));
  const pDip = xOdd.map((v, i) => 0.5 * (v + invSqrt5 * axOdd[i]));
  const pOct = xOdd.map((v, i) => 0.5 * (v - invSqrt5 * axOdd[i]));
  const sq = (arr) => arr.reduce((s, v) => s + v * v, 0);
  const tot = sq(x) || 1;
  return {
    shell_shares: {
      dc: sq(pDc) / tot,
      dipole: sq(pDip) / tot,
      quadrupole: sq(pQuad) / tot,
      octupole: sq(pOct) / tot,
    },
    shell_projections: { dc: pDc, dipole: pDip, quadrupole: pQuad, octupole: pOct },
  };
}

function jsSourceFFT(source) {
  const lines = (source || "").split("\n");
  const sig = lines.map((raw) => {
    const t = raw.trim();
    if (!t) return 0;
    const indent = raw.length - raw.replace(/^[ \t]+/, "").length;
    const slew = (t.match(/[({[\]:?=]|->|=>/g) || []).length;
    return t.length / 4 + 0.35 * slew + 0.15 * indent;
  });
  const n = sig.length;
  if (n < 2) return { spectral_centroid_hz: 0, low_hz_share: 0, mid_hz_share: 0, high_hz_share: 0 };
  const mean = sig.reduce((s, v) => s + v, 0) / n;
  let fftN = 32;
  while (fftN < n) fftN <<= 1;
  const re = new Float64Array(fftN);
  const im = new Float64Array(fftN);
  for (let i = 0; i < n; i++) {
    re[i] = (sig[i] - mean) * 0.5 * (1 - Math.cos((2 * Math.PI * i) / (n - 1)));
  }
  for (let i = 1, j = 0; i < fftN; i++) {
    let bit = fftN >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; }
  }
  for (let len = 2; len <= fftN; len <<= 1) {
    const half = len >> 1;
    const ang = (-2 * Math.PI) / len;
    const wRe = Math.cos(ang), wIm = Math.sin(ang);
    for (let s = 0; s < fftN; s += len) {
      let cRe = 1, cIm = 0;
      for (let k = 0; k < half; k++) {
        const tRe = cRe * re[s + k + half] - cIm * im[s + k + half];
        const tIm = cRe * im[s + k + half] + cIm * re[s + k + half];
        re[s + k + half] = re[s + k] - tRe;
        im[s + k + half] = im[s + k] - tIm;
        re[s + k] += tRe;
        im[s + k] += tIm;
        const nRe = cRe * wRe - cIm * wIm;
        cIm = cRe * wIm + cIm * wRe;
        cRe = nRe;
      }
    }
  }
  let tot = 0, cent = 0, lo = 0, mid = 0, hi = 0;
  for (let k = 1; k <= fftN / 2; k++) {
    const f = k / fftN;
    const p = re[k] * re[k] + im[k] * im[k];
    tot += p; cent += f * p;
    if (f <= 0.08) lo += p;
    else if (f <= 0.25) mid += p;
    else hi += p;
  }
  if (tot <= 1e-12) return { spectral_centroid_hz: 0, low_hz_share: 0, mid_hz_share: 0, high_hz_share: 0 };
  return { spectral_centroid_hz: cent / tot, low_hz_share: lo / tot, mid_hz_share: mid / tot, high_hz_share: hi / tot };
}

// ---------------------------------------------------------------- Bootstrap
async function main() {
  // Theme toggle (persisted across index, helix, and ac pages)
  const themeBtn = $("theme");
  if (localStorage.getItem("prism_theme") === "light") {
    document.documentElement.classList.add("light");
    themeBtn.textContent = "☾";
  }
  themeBtn.addEventListener("click", () => {
    const light = document.documentElement.classList.toggle("light");
    themeBtn.textContent = light ? "☾" : "☼";
    localStorage.setItem("prism_theme", light ? "light" : "dark");
  });

  // Copy buttons
  document.querySelectorAll("button.copy").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const code = btn.querySelector("code")?.textContent || "";
      try {
        await navigator.clipboard.writeText(code);
        btn.classList.add("done");
        announce(`Copied: ${code}`);
        setTimeout(() => btn.classList.remove("done"), 1500);
      } catch {
        announce(`Select & copy: ${code}`);
      }
    });
  });

  const [crystalData, labData, helixAcData] = await Promise.all([
    fetch("data/crystal_3d.json").then((r) => r.json()),
    fetch("data/lab_presets.json").then((r) => r.json()),
    fetch("data/helix_ac_lab.json").then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);

  const bandKeys = labData.bands || [];
  const presets = labData.presets || [];
  const icoAdj = crystalData.adjacency || Array.from({ length: 12 }, () => []);
  let activeBandBoosts = new Array(12).fill(0);
  let activePlatonic = null;
  let shellMode = "auto";

  const shellSel = $("shell");
  if (shellSel) {
    shellSel.addEventListener("change", () => {
      shellMode = shellSel.value;
      updateCrystalBoosts();
    });
  }

  function updateCrystalBoosts() {
    if (!currentAnalysis) return;
    if (shellMode !== "auto" && activePlatonic && activePlatonic.shell_projections && activePlatonic.shell_projections[shellMode]) {
      const proj = activePlatonic.shell_projections[shellMode];
      const maxAbs = Math.max(1e-6, ...proj.map((v) => Math.abs(v)));
      activeBandBoosts = proj.map((v) => Math.abs(v) / maxAbs);
      return;
    }
    const vals = bandKeys.map((k) => currentAnalysis.bands[k] || 0);
    const maxV = Math.max(1, ...vals);
    activeBandBoosts = vals.map((v) => v / maxV);
  }

  initCrystal(crystalData, () => activeBandBoosts);
  initXRay(labData);
  const refreshLint = initPromptLint(labData.patterns || {});
  initHomeIsomers(helixAcData?.isomorphism_map);

  // Lab 1: 12-Band Skeleton, Sidechain Duck & Exact Hydration Mixer
  const langsEl = $("languages");
  const bandsEl = $("bands");
  const hzStripEl = $("hz-strip");
  const srcEl = $("source");
  const fileEl = $("filename");
  const engineEl = $("engine");
  const eventsEl = $("events");
  const prefixEl = $("prefix");
  const hashEl = $("hash");
  const tailEl = $("tail");
  const metersEl = $("meters");

  let activeIdx = 0;
  let focusId = "";
  let blindMode = false;
  let hydratedIds = [];
  let currentAnalysis = null;
  let frozenPrefix = "";
  let frozenHash = "";

  async function recomputeTurn1() {
    const preset = presets[activeIdx];
    const src = srcEl.value;
    const isExactPreset = src === preset.source;
    const t0 = performance.now();

    if (pyodideInstance) {
      const rawJson = pyodideInstance.globals.get("_browser_analyze")(src, preset.path, focusId);
      currentAnalysis = JSON.parse(rawJson);
      const mix = currentAnalysis.mixes[focusId] || Object.values(currentAnalysis.mixes)[0];
      frozenPrefix = (blindMode && mix.blind_prefix) ? mix.blind_prefix : mix.prefix;
      frozenHash = (blindMode && mix.blind_sha256) ? mix.blind_sha256 : mix.prefix_sha256;
      engineEl.textContent = `${(performance.now() - t0).toFixed(1)} ms · PYODIDE PYTHON${blindMode ? " · BLIND" : ""}`;
    } else if (isExactPreset && preset.mixes[focusId]) {
      currentAnalysis = preset;
      const mix = preset.mixes[focusId];
      frozenPrefix = (blindMode && mix.blind_prefix) ? mix.blind_prefix : mix.prefix;
      frozenHash = (blindMode && mix.blind_sha256) ? mix.blind_sha256 : mix.prefix_sha256;
      engineEl.textContent = `0 ms · PRESET (REAL PRISM)${blindMode ? " · BLIND" : ""}`;
    } else {
      currentAnalysis = jsPreviewAnalyze(src, preset.path, bandKeys);
      frozenPrefix = buildJsFrozenPrefix(currentAnalysis, focusId, blindMode);
      frozenHash = await sha256Hex(frozenPrefix);
      engineEl.textContent = `${(performance.now() - t0).toFixed(1)} ms · JS PREVIEW${blindMode ? " · BLIND" : ""}`;
    }

    hydratedIds = hydratedIds.filter((id) => currentAnalysis.events.some((e) => e.id === id));
    renderMixer();
  }

  function renderMixer() {
    const preset = presets[activeIdx];
    fileEl.textContent = preset.path;
    for (const b of langsEl.querySelectorAll("button")) {
      b.setAttribute("aria-pressed", String(Number(b.dataset.idx) === activeIdx));
    }

    // 12-Band EQ bars + Platonic 4-Shell Laplacian + 1D Source FFT telemetry
    const vals = bandKeys.map((k) => currentAnalysis.bands[k] || 0);
    const maxV = Math.max(1, ...vals);
    activePlatonic = currentAnalysis.platonic || jsPlatonicTransform(vals, icoAdj);
    const fftSpec = currentAnalysis.fft || jsSourceFFT(srcEl.value);
    updateCrystalBoosts();

    bandsEl.textContent = "";
    bandKeys.forEach((k, i) => {
      const col = document.createElement("div");
      const bar = document.createElement("b");
      const pct = Math.max(4, Math.round((vals[i] / maxV) * 100));
      bar.style.height = `${pct}%`;
      bar.style.color = BAND_COLORS[i % BAND_COLORS.length];
      bar.title = `${k}: ${vals[i]} tok`;
      const lbl = document.createElement("span");
      lbl.textContent = SE_BAND_SHORT[k] || k.slice(0, 4);
      col.append(bar, lbl);
      bandsEl.appendChild(col);
    });

    if (hzStripEl && activePlatonic) {
      const sh = activePlatonic.shell_shares || {};
      const pctStr = (v) => `${Math.round((v || 0) * 100)}%`;
      hzStripEl.textContent = "";
      const left = document.createElement("span");
      left.innerHTML = `Platonic 4-Shell (log dB): <b>DC ${pctStr(sh.dc)}</b> · Dipole ${pctStr(sh.dipole)} · Quad ${pctStr(sh.quadrupole)} · Nyq ${pctStr(sh.octupole)}`;
      const right = document.createElement("span");
      right.innerHTML = `1D Source FFT: <b>${(fftSpec.spectral_centroid_hz || 0).toFixed(2)} cyc/line</b> (Lo ${pctStr(fftSpec.low_hz_share)} · Mid ${pctStr(fftSpec.mid_hz_share)} · Hi ${pctStr(fftSpec.high_hz_share)})`;
      hzStripEl.append(left, right);
      if (Array.isArray(currentAnalysis.phase_delta) && currentAnalysis.phase_delta.length) {
        const pd = currentAnalysis.phase_delta;
        const lies = pd.filter((f) => f.severity === "critical_lie" || f.severity === "mismatch");
        const top = pd[0];
        const pdEl = document.createElement("span");
        pdEl.innerHTML = lies.length
          ? `Name-vs-Prime Δφ: <b>${lies.length} flagged</b> (${top.symbol_name} ${top.phase_degrees.toFixed(0)}°)`
          : `Name-vs-Prime Δφ: <b>${pd.length} aligned</b> (max ${top.phase_degrees.toFixed(1)}°)`;
        hzStripEl.append(pdEl);
      }
    }

    // Events list (Focus = Sidechain Duck, Hydrate = append verbatim lines to Turn 2)
    eventsEl.textContent = "";
    for (const ev of currentAnalysis.events) {
      const row = document.createElement("div");
      const focusBtn = document.createElement("button");
      focusBtn.textContent = `[${ev.band}] ${ev.id.split("::").pop()} (L${ev.start}-${ev.end})`;
      focusBtn.setAttribute("aria-pressed", String(focusId === ev.id));
      focusBtn.title = "Sidechain focus: keep this symbol [full] in Turn 1";
      focusBtn.addEventListener("click", () => {
        focusId = focusId === ev.id ? "" : ev.id;
        recomputeTurn1();
      });

      const hydBtn = document.createElement("button");
      const isHyd = hydratedIds.includes(ev.id);
      hydBtn.textContent = isHyd ? "Hydrated ✓" : "+ Hydrate exact";
      hydBtn.setAttribute("aria-pressed", String(isHyd));
      hydBtn.addEventListener("click", () => {
        if (isHyd) hydratedIds = hydratedIds.filter((x) => x !== ev.id);
        else hydratedIds.push(ev.id);
        renderTailAndMeters();
        renderMixer();
      });
      row.append(focusBtn, hydBtn);
      eventsEl.appendChild(row);
    }

    renderTailAndMeters();
  }

  function renderTailAndMeters() {
    prefixEl.textContent = frozenPrefix;
    hashEl.textContent = `prefix_sha256: ${frozenHash.slice(0, 16)}… · BYTE-STABLE PREFIX (append-only)`;

    const srcLines = srcEl.value.split("\n");
    const chunks = hydratedIds.map((id) => {
      const ev = currentAnalysis.events.find((e) => e.id === id);
      if (!ev) return "";
      const body = srcLines.slice(ev.start - 1, ev.end).join("\n");
      return `+HYDRATE ${ev.id} (L${ev.start}-${ev.end})\n${body}`;
    }).filter(Boolean);
    const tailText = chunks.length ? chunks.join("\n\n") : "# Click '+ Hydrate exact' on any symbol above to append verbatim high-Hz lines.";
    tailEl.textContent = tailText;

    const rawTok = estTokens(srcEl.value);
    const t1Tok = estTokens(frozenPrefix);
    const deltaTok = chunks.length ? estTokens(tailText) : 0;
    const totalOut = t1Tok + deltaTok;
    const ratio = (rawTok / Math.max(1, t1Tok)).toFixed(2);
    const netRatio = (rawTok / Math.max(1, totalOut)).toFixed(2);

    metersEl.textContent = "";
    const stats = [
      ["Raw source", `${rawTok} tok`],
      ["Low-Hz map", `${t1Tok} tok`],
      ["High-Hz span", `+${deltaTok} tok`],
      ["Skeleton ratio", `${ratio}×`],
      ["Net bandwidth", `${netRatio}×`],
    ];
    for (const [label, val] of stats) {
      const box = document.createElement("div");
      const s = document.createElement("strong");
      s.textContent = val;
      const sm = document.createElement("small");
      sm.textContent = label;
      box.append(s, sm);
      metersEl.appendChild(box);
    }
  }

  langsEl.textContent = "";
  presets.forEach((p, idx) => {
    const b = document.createElement("button");
    b.dataset.idx = String(idx);
    b.textContent = p.path;
    b.addEventListener("click", () => {
      activeIdx = idx;
      focusId = "";
      hydratedIds = [];
      srcEl.value = presets[idx].source;
      recomputeTurn1();
    });
    langsEl.appendChild(b);
  });

  $("reset").addEventListener("click", () => {
    srcEl.value = presets[activeIdx].source;
    focusId = "";
    hydratedIds = [];
    recomputeTurn1();
  });
  const blindBtn = $("blind");
  if (blindBtn) {
    blindBtn.addEventListener("click", () => {
      blindMode = !blindMode;
      blindBtn.setAttribute("aria-pressed", String(blindMode));
      recomputeTurn1();
    });
  }
  $("clear").addEventListener("click", () => {
    focusId = "";
    recomputeTurn1();
  });
  let editTimer = null;
  srcEl.addEventListener("input", () => {
    clearTimeout(editTimer);
    editTimer = setTimeout(recomputeTurn1, 140);
  });
  $("wasm").addEventListener("click", () => loadPyodideEngine(() => { recomputeTurn1(); refreshLint(); }));

  srcEl.value = presets[0].source;
  await recomputeTurn1();
}

// ------------------------------------------------------------ Lab 4: Space Without Things Isomorphism Web
function initHomeIsomers(isoMap) {
  if (!isoMap || !isoMap.clusters || !isoMap.clusters.length) return;
  const svgEl = $("idxIsoSvg");
  const pillsEl = $("idxIsoPills");
  const detailEl = $("idxIsoDetail");
  const statsEl = $("idxIsoStats");
  const blindBtn = $("idxIsoBlind");
  const ns = "http://www.w3.org/2000/svg";

  const featuredCanon = [
    "(u0 * u1) / (u0 + u1)",
    "(u0) / (u0 + u1)",
    "|u0| < u1",
    "(1 - 1 * u0 * u0) / (1 + u0 * u0)",
    "(-1 * u0 + 2 * u1) <= 0",
    "max(0, -1 * u0 + u1)",
  ];
  const featured = [];
  for (const fc of featuredCanon) {
    const hit = isoMap.clusters.find((c) => c.canonical === fc);
    if (hit) featured.push(hit);
  }
  const pool = featured.length ? featured : isoMap.clusters.slice(0, 6);
  let active = pool[0];
  let blind = false;

  if (statsEl) {
    statsEl.textContent = `${isoMap.cluster_count} CLUSTERS · ${isoMap.domains_connected} DOMAINS`;
  }

  function mk(tag, attrs = {}) {
    const el = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
  }

  function render() {
    if (!svgEl || !active) return;
    svgEl.textContent = "";
    const cx = 210, cy = 122, rx = 148, ry = 84;
    const shown = active.members.slice(0, 8);
    const col = active.form === "rational" ? "#38bdf8" : (active.form === "minmax" ? "#f59e0b" : (active.form === "predicate" ? "#a855f7" : "#22c55e"));

    svgEl.appendChild(mk("ellipse", { cx, cy, rx, ry, fill: "none", stroke: col, "stroke-opacity": 0.22, "stroke-dasharray": "4 4" }));
    shown.forEach((m, i) => {
      const ang = -Math.PI / 2 + (2 * Math.PI * i) / Math.max(1, shown.length);
      const x = cx + Math.cos(ang) * rx;
      const y = cy + Math.sin(ang) * ry;
      svgEl.appendChild(mk("line", { x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1), stroke: col, "stroke-opacity": 0.55, "stroke-width": 1.5 }));
      svgEl.appendChild(mk("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: 5.5, fill: blind ? "#22c55e" : col, stroke: "#0b1220", "stroke-width": 1.4 }));
      const anchor = Math.cos(ang) > 0.25 ? "start" : (Math.cos(ang) < -0.25 ? "end" : "middle");
      const tx = x + Math.cos(ang) * 10;
      const ty = y + (Math.sin(ang) > 0.7 ? 14 : (Math.sin(ang) < -0.7 ? -9 : 4));
      const t = mk("text", { x: tx.toFixed(1), y: ty.toFixed(1), "text-anchor": anchor, fill: "currentColor", "font-size": 9.5, "font-family": "monospace" });
      t.textContent = blind ? `addr#${String(i + 1).padStart(2, "0")}` : `${m.domain.split("_")[0]}.${m.output}`;
      svgEl.appendChild(t);
    });

    svgEl.appendChild(mk("rect", { x: cx - 94, y: cy - 20, width: 188, height: 40, rx: 9, fill: "var(--panel, #111827)", stroke: col, "stroke-width": 2 }));
    const h1 = mk("text", { x: cx, y: cy - 4, "text-anchor": "middle", fill: col, "font-size": 9, "font-family": "monospace", "font-weight": "bold" });
    h1.textContent = `${active.form.toUpperCase()} · ${active.domain_count} DOMAINS`;
    const h2 = mk("text", { x: cx, y: cy + 11, "text-anchor": "middle", fill: "currentColor", "font-size": active.canonical.length > 26 ? 8.8 : 10.5, "font-family": "monospace" });
    h2.textContent = active.canonical.slice(0, 34);
    svgEl.append(h1, h2);

    if (detailEl) {
      detailEl.textContent = "";
      for (const m of active.members) {
        const row = document.createElement("div");
        row.className = "row";
        row.style.padding = "5px 6px";
        row.style.borderBottom = "1px solid var(--line)";
        const tag = document.createElement("span");
        tag.className = blind ? "tag ver" : "tag pred";
        tag.textContent = blind ? `SLOT:${m.file.slice(0, 6)}` : m.domain;
        const code = document.createElement("code");
        code.textContent = blind ? m.blind_slot : `${m.output} = ${m.formula}`;
        row.append(tag, code);
        detailEl.appendChild(row);
      }
    }
    if (pillsEl) {
      for (const b of pillsEl.querySelectorAll("button")) {
        b.setAttribute("aria-pressed", String(b.dataset.cid === active.id));
      }
    }
  }

  if (pillsEl) {
    pillsEl.textContent = "";
    for (const c of pool) {
      const b = document.createElement("button");
      b.dataset.cid = c.id;
      b.textContent = `${c.canonical.slice(0, 22)} (${c.domain_count})`;
      b.addEventListener("click", () => { active = c; render(); });
      pillsEl.appendChild(b);
    }
  }
  blindBtn?.addEventListener("click", () => {
    blind = !blind;
    blindBtn.setAttribute("aria-pressed", String(blind));
    render();
  });
  render();
}

main().catch((err) => announce(`Failed to initialize lab: ${err.message}`));
