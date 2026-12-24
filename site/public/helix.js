/* prismhz.dev/helix.html — Interactive Self-Healing 90° Corridors, Retrograde Loop & 19-Repo OSS Study */

const $ = (id) => document.getElementById(id);

const QUAD_COLORS = ["#00E5FF", "#BA72FF", "#34D399", "#FB923C"];
const PEAKS = [
  { az: 32, file: "prism/helix_recursive.py", label: "Code/AC Peak (32°)" },
  { az: 126, file: "prism/prompt_lint.py", label: "Prompt Peak (126°)" },
  { az: 218, file: "prism/spl_agent.py", label: "SPL Peak (218°)" },
  { az: 312, file: "prism/ac/continuation.py", label: "AC 0.20 Peak (312°)" },
];

const RETRO_STAGES = [
  {
    title: "1. Blind A / B Shadow Split (0° & 180°)",
    tag: "SPACE WITHOUT THINGS",
    detail: "Cut two isolated shadow branches off main (A at 0°, B at 180°). Each agent launches in its own airgapped SPL microVM with zero real API keys in guest env and blind skeletons (`prism skeleton --blind`) so names cannot bias topology.",
    diagram: `main (t) ──┬──► Branch A (0° · SPL VM #1 · Model M1)
           └──► Branch B (180° · SPL VM #2 · Model M2)
Rule: A and B cannot see each other's edits during pass 1.`,
  },
  {
    title: "2. 1-Round Disagreement Pipe (A ∩ B vs A △ B)",
    tag: "SIGNAL DIFF",
    detail: "Open a strictly bounded 1-round pipe comparing only the structural intersection A ∩ B (high-confidence consensus) against the symmetric difference A △ B (blind spots, conflicting assumptions, or diverging invariants).",
    diagram: `A ∩ B  ──► Shared structural support (keep / verify)
A △ B  ──► Unresolved disagreement packet
            └─► forwarded UP to t-1 skeptics (no narrative padding)`,
  },
  {
    title: "3. Retrograde Step t−1 & Rotate +90° (Zero .git Cone)",
    tag: "CAUSAL CONE",
    detail: "Walk back one commit to t−1 and rotate +90° (90° & 270°). Materialize a `.git`-free snapshot outside the repo containing strictly state at t−1 plus `.helix_future/` (diff > t−1) — mechanically blocking any leak of commits < t−1.",
    diagram: `Snapshot(t-1, NO .git dir) + .helix_future/(A/B diff > t-1)
  ├──► Skeptic S1 (90°  · SPL VM #3 · Model M3)
  └──► Skeptic S2 (270° · SPL VM #4 · Model M4)
Question: Should we LOCAL_RESOLVE at t or ALTER_HISTORY from t-1?`,
  },
  {
    title: "4. AC 0.20 Lyapunov Energy & Goalpost Gate",
    tag: "EXACT RATIONAL GATE",
    detail: "Every candidate is scored by exact AC 0.20 assessment (`ac_unknown`, `ac_predicted`, `ac_verified`), AST defects, and `prism.ac.extend()` goalpost integrity. Deleting an `.ac` file or loosening an earlier expectation triggers a hard veto.",
    diagram: `E(state) = (goalpost_drift, ac_unknown, ast_defects, -ac_verified)
Accept candidate iff E(next) <= E(current) AND no .ac goalpost loosened.`,
  },
  {
    title: "5. Self-Healing Fixed Point (`QUIESCENT`)",
    tag: "CONVERGENCE",
    detail: "Loop until all four quadrants emit `HOLDS` with zero desired history edits, or the pure `state_hash` cycle breaker halts oscillation. Meanwhile `--self-heal` keeps agents moving freely inside fixed 90° corridors without phase collapse.",
    diagram: `Loop:
  if all_verdicts == HOLDS and delta == 0  -> CONVERGED (QUIESCENT)
  if state_hash in seen_hashes             -> CYCLE_BREAK (halt cleanly)
  if slot dead or phase_collision          -> SELF_HEAL (migrate/respawn/120°)`,
  },
];

function announce(msg) {
  const el = $("status");
  if (el) el.textContent = msg;
}

function normDeg(a) {
  return ((a % 360) + 360) % 360;
}

function angDist(a, b) {
  const d = Math.abs(normDeg(a) - normDeg(b));
  return Math.min(d, 360 - d);
}

function evalField(azDeg) {
  const az = normDeg(azDeg);
  const scored = PEAKS.map((p) => ({ d: angDist(az, p.az), file: p.file, label: p.label }))
    .sort((x, y) => x.d - y.d);
  const best = scored[0];
  const active = scored.filter((s) => s.d <= 28).slice(0, 2).map((s) => s.file);
  const card = Math.max(0.12, Number((0.5 + 0.5 * Math.cos((best.d * 1.4 * Math.PI) / 180)).toFixed(4)));
  return { azimuth_deg: az, cardioid: card, active_files: active, nearest: best.label };
}

function computeKuramoto(angles) {
  if (!angles.length) return { r: 0, rx: 0, ry: 0 };
  let sx = 0, sy = 0;
  for (const a of angles) {
    const rad = (a * Math.PI) / 180;
    sx += Math.cos(rad);
    sy += Math.sin(rad);
  }
  const rx = sx / angles.length;
  const ry = sy / angles.length;
  return { r: Math.hypot(rx, ry), rx, ry };
}

function computeMinSep(angles) {
  if (angles.length < 2) return 360;
  let m = 360;
  for (let i = 0; i < angles.length; i++) {
    for (let j = i + 1; j < angles.length; j++) {
      m = Math.min(m, angDist(angles[i], angles[j]));
    }
  }
  return m;
}

function setupThemeAndCopy() {
  const themeBtn = $("theme");
  if (localStorage.getItem("prism_theme") === "light") {
    document.documentElement.classList.add("light");
    if (themeBtn) themeBtn.textContent = "☾";
  }
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const light = document.documentElement.classList.toggle("light");
      themeBtn.textContent = light ? "☾" : "☼";
      localStorage.setItem("prism_theme", light ? "light" : "dark");
    });
  }
  document.querySelectorAll("button.copy").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const code = btn.dataset.copyText || btn.querySelector("code")?.textContent || "";
      try {
        await navigator.clipboard.writeText(code);
        btn.classList.add("done");
        announce("Copied to clipboard.");
        setTimeout(() => btn.classList.remove("done"), 1500);
      } catch {
        announce("Clipboard unavailable — select and copy text directly.");
      }
    });
  });
}

function renderKpis(data) {
  const agg = data.oss_aggregate || {};
  const grid = $("kpiGrid");
  if (!grid) return;
  const items = [
    [`${agg.analyzed ?? 19} / ${agg.analyzed ?? 19}`, "Public OSS Repos (0 .git leaks)"],
    [`${agg.caught_t1_pct ?? 60.4}% / ${agg.blame_le_t3_pct ?? 88.5}%`, "t−1 Revisit / Blame ≤ t−3"],
    [`+${agg.avg_corner_90_lift_pct ?? 34.5}%`, `Avg 90° Lift (${agg.y_flip_count ?? 17}/${agg.analyzed ?? 19} Y-flips)`],
    [`${(data.roster || []).length || 7} Models`, "3 Cross-Family Pools (Random)"],
  ];
  grid.textContent = "";
  for (const [val, label] of items) {
    const card = document.createElement("div");
    card.className = "kpi";
    const strong = document.createElement("strong");
    strong.textContent = val;
    const sm = document.createElement("small");
    sm.textContent = label;
    card.append(strong, sm);
    grid.appendChild(card);
  }
}

function sampleCrossFamilyQuad(roster) {
  // Guarantees: 4 strictly distinct models, ALL 3 vendor families covered,
  // AND strictly cross-family across BOTH 180° diagonals (0°!=180° AND 90°!=270°)!
  const pool = (roster && roster.length >= 4 ? roster : [
    { alias: "astra", family: "openai", runner: "codex" },
    { alias: "sol", family: "openai", runner: "codex" },
    { alias: "opus", family: "anthropic", runner: "claude" },
    { alias: "sonnet", family: "anthropic", runner: "claude" },
    { alias: "neon", family: "google", runner: "gemini" },
    { alias: "carbon", family: "google", runner: "gemini" },
    { alias: "helium", family: "google", runner: "gemini" },
  ]).slice();
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  const m0 = pool[0];
  const m2 = pool.find((m) => m.family !== m0.family) || pool[1];
  const rem = pool.filter((m) => m.alias !== m0.alias && m.alias !== m2.alias);
  const allFams = new Set(pool.map((m) => m.family));
  const missing = [...allFams].filter((f) => f !== m0.family && f !== m2.family);
  const pairs = [];
  for (let i = 0; i < rem.length; i++) {
    for (let j = i + 1; j < rem.length; j++) {
      if (rem[i].family !== rem[j].family) pairs.push([rem[i], rem[j]]);
    }
  }
  const covering = missing.length
    ? pairs.filter(([a, b]) => missing.includes(a.family) || missing.includes(b.family))
    : pairs;
  const pickList = covering.length ? covering : (pairs.length ? pairs : [[rem[0], rem[1]]]);
  let [m1, m3] = pickList[Math.floor(Math.random() * pickList.length)];
  if (Math.random() < 0.5) [m1, m3] = [m3, m1];
  return [m0, m1, m2, m3]; // [0°, 90°, 180°, 270°]
}

// ------------------------------------------------ Viz 1: Self-Healing Polar Canvas
function initPolarLab(data) {
  const canvas = $("helixCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");

  let originOffset = 0;
  let activeScenario = "heal";
  // Strictly 4 distinct agents, 3 families, cross-family on BOTH 180° diagonals:
  // 0° astra (openai) <-> 180° neon (google)  AND  90° opus (anthropic) <-> 270° sol (openai)
  let ringAgents = [
    { alias: "astra", family: "openai" },
    { alias: "opus", family: "anthropic" },
    { alias: "neon", family: "google" },
    { alias: "sol", family: "openai" },
  ];
  let targetSlots = [];
  let displayAngles = [32, 126, 218, 312];
  let currentActions = [];
  let currentSummary = "";
  let currentTag = { text: "SELF-HEALED", cls: "tag ver push" };

  function pickRespawnPeer(deadSlotIdx) {
    const oppFam = ringAgents[(deadSlotIdx + 2) % 4].family;
    const used = new Set(ringAgents.map((a) => a.alias));
    const roster = data.roster || [];
    const cand = roster.find((m) => !used.has(m.alias) && m.family !== oppFam)
      || { alias: "carbon", family: "google" };
    return { alias: `${cand.alias} (respawn)`, family: cand.family };
  }

  function buildScenario(mode) {
    activeScenario = mode;
    const off = originOffset;
    if (mode === "rigid") {
      targetSlots = [0, 1, 2, 3].map((i) => {
        const az = normDeg(i * 90 + off);
        return { id: `Q${i}`, corridor: i, az, model: ringAgents[i].alias, family: ringAgents[i].family, alive: true };
      });
      currentActions = [{ kind: "RIGID_LOCK", detail: `Locked 4 distinct cross-family agents to fixed 90° corners from origin ${off}° (0°↔180° and 90°↔270° both cross-family).` }];
      currentSummary = "Rigid 90° mode keeps 4 distinct agents at exact orthogonal corners (min_sep = 90°) with cross-family antipodes across both 180° diagonals.";
      currentTag = { text: "RIGID 90°", cls: "tag push" };
    } else if (mode === "heal") {
      // Free movement inside fixed 90° intervals with ±5° margin & wrap-around separation >= 45°
      const healed = PEAKS.map((p, i) => {
        let rel = normDeg(p.az - (i * 90 + off));
        rel = Math.max(5, Math.min(85, rel));
        const az = normDeg(i * 90 + off + rel);
        return { id: `Q${i}`, corridor: i, az, model: ringAgents[i].alias, family: ringAgents[i].family, alive: true };
      });
      targetSlots = healed;
      currentActions = [
        { kind: "FREE_CORRIDOR_SEEK", detail: `Each of the 4 distinct agents glided freely inside its fixed 90° corridor (±5° margin) to peak VBAP signal.` },
        { kind: "CROSS_FAMILY_RING", detail: `0° ${ringAgents[0].alias} (${ringAgents[0].family}) ↔ 180° ${ringAgents[2].alias} (${ringAgents[2].family}) · 90° ${ringAgents[1].alias} (${ringAgents[1].family}) ↔ 270° ${ringAgents[3].alias} (${ringAgents[3].family}).` },
      ];
      currentSummary = "Self-Healing Free Corridors let all 4 distinct cross-family peers track local VBAP peaks inside fixed 90° intervals while preserving global quadrature and monotonic coverage.";
      currentTag = { text: "SELF-HEALED · FREE 90°", cls: "tag ver push" };
    } else if (mode === "collision") {
      targetSlots = [0, 1, 2, 3].map((i) => ({
        id: `Q${i}`,
        corridor: i,
        az: normDeg(PEAKS[i].az + off),
        model: ringAgents[i].alias,
        family: ringAgents[i].family,
        alive: true,
      }));
      if (displayAngles.length >= 2) displayAngles[1] = normDeg(24 + off);
      currentActions = [
        { kind: "COLLISION_DETECTED", detail: `Q1 (${ringAgents[1].alias}) drifted to ${normDeg(24 + off).toFixed(0)}° inside Q0's corridor (sep = 8° < 45° min).` },
        { kind: "QUADRANT_MIGRATE", detail: `Migrated Q1 into vacant corridor Q1 [${normDeg(90 + off).toFixed(0)}°–${normDeg(180 + off).toFixed(0)}°) and locked onto peak ${normDeg(126 + off).toFixed(0)}°.` },
      ];
      currentSummary = "Phase collapse prevented: Q1 collided inside Q0's quadrant, migrated to the empty Q1 corridor, and locked onto the Prompt/Vocoder peak.";
      currentTag = { text: "HEALED · MIGRATED", cls: "tag warn push" };
    } else if (mode === "timeout") {
      const rep = pickRespawnPeer(2);
      targetSlots = [
        { id: "Q0", corridor: 0, az: normDeg(32 + off), model: ringAgents[0].alias, family: ringAgents[0].family, alive: true },
        { id: "Q1", corridor: 1, az: normDeg(126 + off), model: ringAgents[1].alias, family: ringAgents[1].family, alive: true },
        { id: "Q2*", corridor: 2, az: normDeg(218 + off), model: rep.alias, family: rep.family, alive: true, respawned: true },
        { id: "Q3", corridor: 3, az: normDeg(312 + off), model: ringAgents[3].alias, family: ringAgents[3].family, alive: true },
      ];
      currentActions = [
        { kind: "SLOT_TIMEOUT", detail: `Q2 (${ringAgents[2].alias} / ${ringAgents[2].family}) timed out in SPL microVM after deadline.` },
        { kind: "RESPAWN_CROSS_FAMILY", detail: `Respawned Q2* with '${rep.alias}' (${rep.family}, opposite Q0's ${ringAgents[0].family}) in corridor Q2.` },
      ];
      currentSummary = "When an SPL slot times out or fails closed, SelfHealPolicy respawns a distinct peer preserving cross-family antipodal diversity.";
      currentTag = { text: "HEALED · RESPAWNED", cls: "tag pred push" };
    } else if (mode === "aperture") {
      // 3 distinct families rebalanced to 120° equilateral aperture
      const tri = [ringAgents[0], ringAgents[1], ringAgents[2]];
      targetSlots = tri.map((a, i) => ({
        id: `T${i}`,
        corridor: i,
        az: normDeg(32 + i * 120 + off),
        model: a.alias,
        family: a.family,
        alive: true,
      }));
      currentActions = [
        { kind: "NO_SPARE_QUOTA", detail: `Q3 (${ringAgents[3].alias}) unavailable and no spare quota remaining (4 -> 3 active peers).` },
        { kind: "APERTURE_REBALANCE", detail: `Rebalanced 3 surviving cross-family peers (${tri.map((a) => a.alias).join(", ")}) to 120° equilateral intervals (Kuramoto R = 0.000).` },
      ];
      currentSummary = "If respawning isn't possible (rate-limit or offline slot), the ring relaxes from 4×90° to 3×120° across all 3 families to keep Kuramoto R = 0.000.";
      currentTag = { text: "APERTURE 4→3 @ 120°", cls: "tag pred push" };
    }

    while (displayAngles.length < targetSlots.length) displayAngles.push(targetSlots[displayAngles.length].az);
    displayAngles.length = targetSlots.length;
    updateTelemetry();
    updateButtons();
  }

  function updateButtons() {
    const map = { rigid: "btnRigid", heal: "btnHeal", collision: "btnCollision", timeout: "btnTimeout", aperture: "btnAperture" };
    for (const [k, id] of Object.entries(map)) {
      const b = $(id);
      if (b) b.setAttribute("aria-pressed", String(activeScenario === k));
    }
  }

  function updateTelemetry() {
    const angles = targetSlots.map((s) => s.az);
    const kura = computeKuramoto(angles);
    const minSep = computeMinSep(angles);
    const evals = targetSlots.map((s) => ({ slot: s, ev: evalField(s.az) }));
    const uniqFiles = new Set(evals.flatMap((x) => x.ev.active_files));
    const avgCard = evals.reduce((acc, x) => acc + x.ev.cardioid, 0) / Math.max(1, evals.length);

    const tag = $("healModeTag");
    if (tag) { tag.textContent = currentTag.text; tag.className = currentTag.cls; }
    const sum = $("healSummary");
    if (sum) sum.textContent = currentSummary;

    const meters = $("polarMeters");
    if (meters) {
      meters.textContent = "";
      const items = [
        [`${minSep.toFixed(0)}°`, "Min Separation"],
        [kura.r.toFixed(3), "Kuramoto R (0=ideal)"],
        [`${(avgCard * 100).toFixed(0)}%`, "Mean Cardioid Lock"],
        [`${uniqFiles.size} / 4`, "Unique Targets"],
      ];
      for (const [v, lbl] of items) {
        const box = document.createElement("div");
        const st = document.createElement("strong");
        st.style.fontSize = "20px";
        st.textContent = v;
        const sm = document.createElement("small");
        sm.textContent = lbl;
        box.append(st, sm);
        meters.appendChild(box);
      }
    }

    const tbody = $("slotTable");
    if (tbody) {
      tbody.textContent = "";
      evals.forEach(({ slot, ev }, idx) => {
        const tr = document.createElement("tr");
        const spanDeg = targetSlots.length === 3 ? 120 : 90;
        const cLow = normDeg(idx * spanDeg + originOffset);
        const cHigh = normDeg((idx + 1) * spanDeg + originOffset);
        const cells = [
          `${slot.id} · ${slot.model} [${slot.family || ""}]`,
          `${slot.az.toFixed(1)}°`,
          `[${cLow.toFixed(0)}°–${cHigh.toFixed(0)}°)`,
          ev.cardioid.toFixed(2),
          ev.active_files[0] || ev.nearest,
        ];
        cells.forEach((txt, ci) => {
          const td = document.createElement("td");
          td.textContent = txt;
          if (ci === 0) td.style.color = QUAD_COLORS[idx % 4];
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
    }

    const logEl = $("actionLog");
    if (logEl) {
      logEl.textContent = "";
      for (const a of currentActions) {
        const div = document.createElement("div");
        div.className = "step-card active";
        div.style.cursor = "default";
        const sm = document.createElement("small");
        sm.style.color = "var(--accent)";
        sm.textContent = a.kind;
        const p = document.createElement("p");
        p.style.margin = "4px 0 0";
        p.textContent = a.detail;
        div.append(sm, p);
        logEl.appendChild(div);
      }
    }
  }

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(260, Math.floor(rect.width));
    const h = Math.max(260, Math.floor(rect.height));
    if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { w, h };
  }

  function toXY(cx, cy, r, deg) {
    // 0 deg = right (+X), 90 deg = top (+Y) in standard math convention
    const rad = (deg * Math.PI) / 180;
    return [cx + Math.cos(rad) * r, cy - Math.sin(rad) * r];
  }

  function draw() {
    // Smoothly interpolate displayAngles toward targetSlots
    for (let i = 0; i < targetSlots.length; i++) {
      const target = targetSlots[i].az;
      let diff = ((target - displayAngles[i] + 540) % 360) - 180;
      displayAngles[i] = normDeg(displayAngles[i] + diff * 0.14);
    }

    const { w: W, h: H } = resize();
    const light = document.documentElement.classList.contains("light");
    const cx = W / 2, cy = H / 2;
    const R = Math.min(W, H) * 0.39;

    ctx.clearRect(0, 0, W, H);

    // 1. Shaded fixed corridors (4x90 or 3x120)
    const nCor = targetSlots.length === 3 ? 3 : 4;
    const span = 360 / nCor;
    for (let i = 0; i < nCor; i++) {
      const a0 = -(i * span + originOffset) * (Math.PI / 180);
      const a1 = -((i + 1) * span + originOffset) * (Math.PI / 180);
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, R, a0, a1, true);
      ctx.closePath();
      ctx.fillStyle = QUAD_COLORS[i % 4];
      ctx.globalAlpha = light ? 0.08 : 0.07;
      ctx.fill();
      ctx.restore();

      // Corridor boundary ray
      const [bx, by] = toXY(cx, cy, R * 1.06, i * span + originOffset);
      ctx.save();
      ctx.strokeStyle = light ? "#c2cde6" : "#25304a";
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(bx, by); ctx.stroke();
      ctx.restore();
    }

    // 2. Concentric polar rings
    for (const frac of [0.33, 0.66, 1.0]) {
      ctx.beginPath();
      ctx.arc(cx, cy, R * frac, 0, Math.PI * 2);
      ctx.strokeStyle = light ? "#cbd5eb" : "#25304a";
      ctx.lineWidth = frac === 1.0 ? 1.5 : 1;
      ctx.stroke();
    }

    // 3. Signal field contour (cardioid energy around all 360 degrees)
    ctx.save();
    ctx.beginPath();
    for (let d = 0; d <= 360; d += 3) {
      const ev = evalField(d);
      const rr = R * (0.25 + 0.72 * ev.cardioid);
      const [px, py] = toXY(cx, cy, rr, d);
      if (d === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.strokeStyle = light ? "rgba(0,108,146,0.55)" : "rgba(0,229,255,0.45)";
    ctx.lineWidth = 1.6;
    ctx.fillStyle = light ? "rgba(0,108,146,0.08)" : "rgba(0,229,255,0.06)";
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // 4. VBAP Peak diamonds
    for (const p of PEAKS) {
      const [px, py] = toXY(cx, cy, R * 0.94, p.az);
      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(Math.PI / 4);
      ctx.fillStyle = light ? "#b5470b" : "#FACC15";
      ctx.fillRect(-4, -4, 8, 8);
      ctx.restore();
    }

    // 5. Polygon connecting live agents
    if (displayAngles.length >= 2) {
      ctx.save();
      ctx.beginPath();
      displayAngles.forEach((a, i) => {
        const [x, y] = toXY(cx, cy, R * 0.82, a);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.strokeStyle = light ? "rgba(82,148,255,0.55)" : "rgba(186,114,255,0.5)";
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.restore();
    }

    // 6. Agent nodes + cardioid beam
    displayAngles.forEach((a, i) => {
      const col = QUAD_COLORS[i % 4];
      const [ax, ay] = toXY(cx, cy, R * 0.82, a);
      ctx.save();
      ctx.strokeStyle = col;
      ctx.lineWidth = 2;
      ctx.globalAlpha = 0.7;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(ax, ay); ctx.stroke();

      ctx.globalAlpha = 1;
      ctx.fillStyle = col;
      ctx.beginPath(); ctx.arc(ax, ay, 8, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#FFFFFF";
      ctx.beginPath(); ctx.arc(ax, ay, 3.2, 0, Math.PI * 2); ctx.fill();

      // Label outside ring
      const [lx, ly] = toXY(cx, cy, R * 1.13, a);
      ctx.font = "600 11px ui-monospace, monospace";
      ctx.fillStyle = col;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(`${targetSlots[i].model.split(" ")[0]} ${a.toFixed(0)}°`, lx, ly);
      ctx.restore();
    });

    // 7. Kuramoto Center Vector (R)
    const kura = computeKuramoto(displayAngles);
    ctx.save();
    ctx.fillStyle = light ? "#0D1224" : "#F2F6FF";
    ctx.beginPath(); ctx.arc(cx, cy, 4, 0, Math.PI * 2); ctx.fill();
    if (kura.r > 0.02) {
      ctx.strokeStyle = "#FF5272";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + kura.rx * R * 0.7, cy - kura.ry * R * 0.7);
      ctx.stroke();
    }
    ctx.restore();

    // 8. Cardinal surface labels
    ctx.save();
    ctx.font = "600 10px ui-monospace, monospace";
    ctx.fillStyle = light ? "#495979" : "#98A6C8";
    ctx.textAlign = "center";
    ctx.fillText("+Y PROMPT (90°)", cx, 16);
    ctx.fillText("−Y AC 0.20 (270°)", cx, H - 10);
    ctx.textAlign = "left";
    ctx.fillText("−X SPL (180°)", 8, cy - 8);
    ctx.textAlign = "right";
    ctx.fillText("+X CODE (0°)", W - 8, cy - 8);
    ctx.restore();

    requestAnimationFrame(draw);
  }

  $("btnRigid")?.addEventListener("click", () => buildScenario("rigid"));
  $("btnHeal")?.addEventListener("click", () => buildScenario("heal"));
  $("btnCollision")?.addEventListener("click", () => buildScenario("collision"));
  $("btnTimeout")?.addEventListener("click", () => buildScenario("timeout"));
  $("btnAperture")?.addEventListener("click", () => buildScenario("aperture"));
  $("btnShuffleRing")?.addEventListener("click", () => {
    ringAgents = sampleCrossFamilyQuad(data.roster);
    buildScenario(activeScenario);
    announce(`Shuffled 4 distinct cross-family agents: ${ringAgents.map((a) => `${a.alias}(${a.family})`).join(" · ")}`);
  });
  $("btnStepBack")?.addEventListener("click", () => {
    originOffset = normDeg(originOffset - 1);
    buildScenario(activeScenario);
    announce(`Stepped corridor ring −1° (origin = ${originOffset}°).`);
  });
  $("btnStepFwd")?.addEventListener("click", () => {
    originOffset = normDeg(originOffset + 1);
    buildScenario(activeScenario);
    announce(`Stepped corridor ring +1° (origin = ${originOffset}°).`);
  });

  buildScenario("heal");
  requestAnimationFrame(draw);
}

// ------------------------------------------------ Viz 2: Retrograde Loop & Random Quad
function initRetrogradeAndQuad(data) {
  const stepsEl = $("retroSteps");
  const detailEl = $("retroDetail");
  const diagEl = $("retroDiagram");
  const tagEl = $("retroTag");
  let active = 0;

  function renderSteps() {
    if (!stepsEl) return;
    stepsEl.textContent = "";
    RETRO_STAGES.forEach((st, idx) => {
      const card = document.createElement("div");
      card.className = `step-card${idx === active ? " active" : ""}`;
      const strong = document.createElement("strong");
      strong.style.fontSize = "15px";
      strong.style.color = idx === active ? "var(--accent)" : "var(--ink)";
      strong.textContent = st.title;
      const sm = document.createElement("small");
      sm.textContent = st.tag;
      card.append(strong, sm);
      card.addEventListener("click", () => { active = idx; renderSteps(); });
      stepsEl.appendChild(card);
    });
    const cur = RETRO_STAGES[active];
    if (tagEl) tagEl.textContent = cur.tag;
    if (detailEl) detailEl.textContent = cur.detail;
    if (diagEl) diagEl.textContent = cur.diagram;
  }
  renderSteps();

  // Random cross-family quad drawer
  const roster = data.roster || [
    { alias: "astra", family: "openai", runner: "codex" },
    { alias: "sol", family: "openai", runner: "codex" },
    { alias: "opus", family: "anthropic", runner: "claude" },
    { alias: "sonnet", family: "anthropic", runner: "claude" },
    { alias: "neon", family: "google", runner: "gemini" },
    { alias: "carbon", family: "google", runner: "gemini" },
    { alias: "helium", family: "google", runner: "gemini" },
  ];

  function drawRandomQuad() {
    const [m0, m1, m2, m3] = sampleCrossFamilyQuad(roster);
    const quad = [
      { slot: "A (0° · t)", model: m0, surface: "Blind Branch A" },
      { slot: "S1 (90° · t−1)", model: m1, surface: "Retrograde Skeptic" },
      { slot: "B (180° · t)", model: m2, surface: "Antipodal Branch B" },
      { slot: "S2 (270° · t−1)", model: m3, surface: "AC Goalpost Skeptic" },
    ];
    const grid = $("quadGrid");
    if (!grid) return;
    grid.textContent = "";
    quad.forEach((q, idx) => {
      const card = document.createElement("div");
      card.className = "quad-card";
      const sm = document.createElement("small");
      sm.style.color = QUAD_COLORS[idx];
      sm.textContent = q.slot;
      const st = document.createElement("strong");
      st.textContent = q.model.alias;
      const fam = document.createElement("div");
      const famTag = document.createElement("span");
      famTag.className = "tag";
      famTag.textContent = q.model.family;
      fam.appendChild(famTag);
      const p = document.createElement("p");
      p.style.margin = "6px 0 0";
      p.textContent = q.surface;
      card.append(sm, st, fam, p);
      grid.appendChild(card);
    });
  }

  $("btnDrawQuad")?.addEventListener("click", drawRandomQuad);
  drawRandomQuad();
}

// ------------------------------------------------ Viz 3: 19-Repo OSS History
function initOssSection(data) {
  const agg = data.oss_aggregate || {};
  const repos = data.oss_repos || [];

  function renderBars(elId, rows, green = false) {
    const el = $(elId);
    if (!el) return;
    el.textContent = "";
    for (const [lbl, pct] of rows) {
      const row = document.createElement("div");
      row.className = "bar-row";
      const l = document.createElement("span"); l.textContent = lbl;
      const track = document.createElement("div"); track.className = "bar-track";
      const fill = document.createElement("div");
      fill.className = `bar-fill${green ? " green" : ""}`;
      fill.style.width = `${Math.min(100, Math.max(2, pct))}%`;
      track.appendChild(fill);
      const val = document.createElement("span");
      val.style.textAlign = "right";
      val.textContent = `${pct.toFixed(1)}%`;
      row.append(l, track, val);
      el.appendChild(row);
    }
  }

  renderBars("revisitBars", [
    ["At t−1", agg.caught_t1_pct ?? 60.4],
    ["Within ≤ t−2", agg.caught_le_t2_pct ?? 78.0],
    ["Within ≤ t−3", agg.caught_le_t3_pct ?? 83.6],
  ]);
  renderBars("blameBars", [
    ["Origin t−1", agg.blame_t1_pct ?? 65.4],
    ["Origin ≤ t−2", agg.blame_le_t2_pct ?? 84.6],
    ["Origin ≤ t−3", agg.blame_le_t3_pct ?? 88.5],
  ], true);

  let activeLang = "all";
  const langs = ["all", ...Array.from(new Set(repos.map((r) => r.lang).filter(Boolean))).sort()];
  const filterEl = $("langFilters");
  const sortEl = $("ossSort");
  const tbody = $("ossTable");

  function renderTable() {
    if (!tbody) return;
    const mode = sortEl ? sortEl.value : "lift";
    const list = repos
      .filter((r) => activeLang === "all" || r.lang === activeLang)
      .slice()
      .sort((a, b) => {
        if (mode === "revisit") return (b.revisit_pct || 0) - (a.revisit_pct || 0);
        if (mode === "twist") return (b.helical_twist || 0) - (a.helical_twist || 0);
        if (mode === "prec") return Math.abs(b.precession_bf || 0) - Math.abs(a.precession_bf || 0);
        return (b.corner_90_lift_pct || 0) - (a.corner_90_lift_pct || 0);
      });

    tbody.textContent = "";
    for (const r of list) {
      const tr = document.createElement("tr");
      const vals = [
        r.slug,
        r.lang || "—",
        String(r.commits ?? 0),
        `${Number(r.revisit_pct || 0).toFixed(1)}%`,
        `+${Number(r.corner_90_lift_pct || 0).toFixed(1)}%`,
        r.y_flip ? "Y-FLIP" : "—",
        `${Number(r.precession_bf || 0) >= 0 ? "+" : ""}${Number(r.precession_bf || 0).toFixed(1)}°`,
        Number(r.helical_twist || 0).toFixed(3),
        r.cone_git_free ? "0 .git ✓" : "WARN",
      ];
      vals.forEach((v, i) => {
        const td = document.createElement("td");
        td.textContent = v;
        if (i === 4) td.style.color = "var(--accent)";
        if (i === 5 && r.y_flip) td.style.color = "var(--green)";
        if (i === 8) td.style.color = r.cone_git_free ? "var(--green)" : "var(--warn)";
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    }

    if (filterEl) {
      for (const b of filterEl.querySelectorAll("button")) {
        b.setAttribute("aria-pressed", String(b.dataset.lang === activeLang));
      }
    }
  }

  if (filterEl) {
    filterEl.textContent = "";
    for (const lg of langs) {
      const b = document.createElement("button");
      b.dataset.lang = lg;
      b.textContent = lg === "all" ? `All (${repos.length})` : lg;
      b.addEventListener("click", () => { activeLang = lg; renderTable(); });
      filterEl.appendChild(b);
    }
  }
  sortEl?.addEventListener("change", renderTable);
  renderTable();

  const br = data.boundary_rules;
  const brGrid = $("boundaryRulesGrid");
  const brBadge = $("boundaryRulesBadge");
  if (br && brBadge) {
    brBadge.textContent = `${br.count} RULES · REVIEW REQUIRED`;
  }
  if (br && brGrid && Array.isArray(br.rules)) {
    brGrid.textContent = "";
    for (const rule of br.rules) {
      const card = document.createElement("div");
      card.className = "quad-card";
      const grp = document.createElement("small");
      grp.style.color = "var(--accent)";
      grp.textContent = String(rule.group || "invariant").toUpperCase();
      const title = document.createElement("code");
      title.style.display = "block";
      title.style.margin = "4px 0";
      title.style.fontSize = "12px";
      title.textContent = rule.id;
      const desc = document.createElement("p");
      desc.style.margin = "4px 0 0";
      desc.style.fontSize = "12px";
      desc.textContent = rule.summary;
      card.append(grp, title, desc);
      brGrid.appendChild(card);
    }
  }
}

// ------------------------------------------------ Section 4: Astra & Claude Prompts
function renderAgentPrompts(data) {
  const wrap = $("promptCards");
  if (!wrap) return;
  const prompts = data.agent_prompts || [];
  wrap.textContent = "";
  for (const item of prompts) {
    const panel = document.createElement("article");
    panel.className = "panel";

    const head = document.createElement("div");
    head.className = "row";
    const h3 = document.createElement("h3");
    h3.style.margin = "0";
    h3.textContent = item.title;
    const badge = document.createElement("span");
    badge.className = "tag ver push";
    badge.textContent = `prompt_lint ${item.score}/100 · ${item.grade} · ~${item.tokens} tok`;
    head.append(h3, badge);

    const p = document.createElement("p");
    p.textContent = item.summary;

    const pre = document.createElement("pre");
    pre.className = "prompt-pre";
    pre.textContent = item.prompt;

    const btn = document.createElement("button");
    btn.className = "copy";
    btn.style.width = "100%";
    btn.style.marginTop = "12px";
    const sm = document.createElement("small");
    sm.textContent = item.id.toUpperCase();
    const code = document.createElement("code");
    code.textContent = `Copy ${item.title} Prompt`;
    btn.append(sm, code);
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(item.prompt);
        btn.classList.add("done");
        announce(`Copied ${item.title} prompt to clipboard.`);
        setTimeout(() => btn.classList.remove("done"), 1500);
      } catch {
        announce("Select the prompt text above to copy.");
      }
    });

    panel.append(head, p, pre, btn);
    wrap.appendChild(panel);
  }
}

async function main() {
  setupThemeAndCopy();
  const data = await fetch("data/helix_ac_lab.json").then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  });
  renderKpis(data);
  initPolarLab(data);
  initRetrogradeAndQuad(data);
  initOssSection(data);
  renderAgentPrompts(data);
}

main().catch((err) => announce(`Failed to load Helix Lab data: ${err.message}`));
