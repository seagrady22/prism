/* prismhz.dev/ac.html — Prism .AC 0.20 Observatory (CODATA SI Space Without Things + PubChem + Corpus) */

const $ = (id) => document.getElementById(id);

function announce(msg) {
  const el = $("status");
  if (el) el.textContent = msg;
}

function setupTheme() {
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
}

function formatHalfInt(num2) {
  // Exact rational formatting for integer halves: num2 / 2
  if (num2 % 2 === 0) return String(num2 / 2);
  return `${num2}/2`;
}

function formatSup(sym, exp) {
  if (exp === 0) return "";
  if (exp === 1) return sym;
  return `${sym}^(${exp})`;
}

function fmtVal(v) {
  if (v && typeof v === "object" && "$rational" in v) return String(v.$rational);
  return String(v);
}

function renderAutoProbes(containerId, emptyProbes, diffProbes, onApply) {
  const el = $(containerId);
  if (!el) return;
  el.textContent = "";
  const all = [
    ...(diffProbes || []).slice(0, 2).map((p) => ({ ...p, mode: "DISTINGUISHING" })),
    ...(emptyProbes || []).slice(0, 4).map((p) => {
      if (p.unknown_holes && p.unknown_holes.length) return { ...p, mode: "POLE (UNKNOWN)" };
      if (p.sign_inversions && p.sign_inversions.length) return { ...p, mode: "SIGN INVERSION" };
      if (p.rank_raisers && p.rank_raisers.length) return { ...p, mode: "RANK+ GHOST" };
      return { ...p, mode: "EMPTY SPACE" };
    }),
  ];
  for (const pr of all) {
    const card = document.createElement("div");
    card.className = `step-card${pr.mode !== "EMPTY SPACE" ? " active" : ""}`;
    const row = document.createElement("div");
    row.className = "row";
    row.style.minHeight = "0";
    const inpStr = Object.entries(pr.inputs || {}).map(([k, v]) => `${k}=${fmtVal(v)}`).join(", ");
    const predStr = Object.entries(pr.predicted || {}).map(([k, v]) => `${k}=${fmtVal(v)}`).join(", ");
    const title = document.createElement("code");
    title.style.fontSize = "12px";
    title.textContent = `{${inpStr}} -> ${predStr ? `{${predStr}}` : "∅ (pole)"}`;
    const badge = document.createElement("span");
    badge.className = (pr.mode === "DISTINGUISHING" || pr.mode === "POLE (UNKNOWN)" || pr.mode === "SIGN INVERSION")
      ? "tag warn push"
      : "tag pred push";
    badge.textContent = `${pr.mode} · ${pr.kind}`;
    row.append(title, badge);
    card.appendChild(row);
    if (pr.unknown_holes && pr.unknown_holes.length) {
      const sm = document.createElement("small");
      sm.style.display = "block";
      sm.style.marginTop = "4px";
      sm.style.color = "var(--warn)";
      sm.textContent = `Singularity pole / unknown hole on: ${pr.unknown_holes.join(", ")}`;
      card.appendChild(sm);
    } else if (pr.sign_inversions && pr.sign_inversions.length) {
      const sm = document.createElement("small");
      sm.style.display = "block";
      sm.style.marginTop = "4px";
      sm.style.color = "var(--warn)";
      sm.textContent = `Sign inversion (regime crossing) on: ${pr.sign_inversions.join(", ")}`;
      card.appendChild(sm);
    } else if (pr.divergent && Object.keys(pr.divergent).length) {
      const sm = document.createElement("small");
      sm.style.display = "block";
      sm.style.marginTop = "4px";
      const diffTxt = Object.entries(pr.divergent)
        .map(([k, d]) => `${k}: prior=${fmtVal(d.prior)} vs now=${fmtVal(d.current)}`)
        .join(" · ");
      sm.textContent = `Prior vs Current divergence: ${diffTxt}`;
      card.appendChild(sm);
    }
    card.addEventListener("click", () => onApply(pr.inputs));
    el.appendChild(card);
  }
}

function renderAcKpis(data) {
  const s = data.ac_summary || {};
  const grid = $("acKpiGrid");
  if (!grid) return;
  const items = [
    [String(s.files ?? 43), "Executable .ac Law Files"],
    [String(s.laws ?? 177), "Compiled Symbolic Laws"],
    [Number(s.records ?? 2751).toLocaleString(), "Verified Expectation Records"],
    [String(s.invariants ?? 44), "Conservation Laws (ℚ & ℤ)"],
  ];
  const compTag = $("platonicCorpusTag");
  if (compTag && s.files) {
    compTag.textContent = `${s.compressing_files ?? s.files}/${s.files} COMPRESSING · 9 ENGINES`;
  }
  grid.textContent = "";
  for (const [val, lbl] of items) {
    const card = document.createElement("div");
    card.className = "kpi";
    const strong = document.createElement("strong");
    strong.textContent = val;
    const sm = document.createElement("small");
    sm.textContent = lbl;
    card.append(strong, sm);
    grid.appendChild(card);
  }
}

// -------------------------------------------- Domain A: CODATA 2022 SI Empty Space
function initCodata(codata) {
  const stepsEl = $("codataSteps");
  const detailEl = $("codataStepDetail");
  const presetsEl = $("codataPresets");
  const outEl = $("codataFormulaOut");
  const tagEl = $("codataProbeTag");
  const steps = codata?.steps || [];
  const probes = codata?.probes || [];
  let activeStep = Math.max(0, steps.length - 1);

  const verifiedMap = new Map();
  for (const p of probes) {
    if (p.status === "verified") {
      const k = `${p.inputs.m},${p.inputs.l},${p.inputs.t},${p.inputs.i}`;
      verifiedMap.set(k, p.label);
    }
  }

  function renderSteps() {
    if (!stepsEl) return;
    stepsEl.textContent = "";
    steps.forEach((st, idx) => {
      const decVals = Object.values(st.decisions || {});
      const allPreserved = decVals.length > 0 && decVals.every((d) => d.status === "preserved");
      const card = document.createElement("div");
      card.className = `step-card${idx === activeStep ? " active" : ""}${allPreserved ? " preserved" : ""}`;
      const row = document.createElement("div");
      row.className = "row";
      row.style.minHeight = "0";
      const title = document.createElement("strong");
      title.style.fontSize = "14px";
      title.style.color = idx === activeStep ? "var(--accent)" : "var(--ink)";
      title.textContent = `L${st.index} · ${st.law}`;
      const badge = document.createElement("span");
      badge.className = allPreserved ? "tag ver push" : (idx === 0 ? "tag push" : "tag warn push");
      badge.textContent = allPreserved ? "ALL 4 PRESERVED" : (idx === 0 ? "ORIGIN" : "DISCOVERED");
      row.append(title, badge);
      card.appendChild(row);
      card.addEventListener("click", () => { activeStep = idx; renderSteps(); });
      stepsEl.appendChild(card);
    });

    const cur = steps[activeStep];
    if (detailEl && cur) {
      const lines = [`# Step L${cur.index}: ${cur.law}`];
      for (const [k, f] of Object.entries(cur.formulas || {})) {
        const dec = cur.decisions?.[k]?.status;
        lines.push(`  ${k.padEnd(7)} = ${f}${dec ? `   [${dec.toUpperCase()}]` : ""}`);
      }
      detailEl.textContent = lines.join("\n");
    }
  }

  function updateProbe(customLabel = null) {
    const m = Number($("slM").value);
    const l = Number($("slL").value);
    const t = Number($("slT").value);
    const i = Number($("slI").value);
    $("valM").textContent = String(m);
    $("valL").textContent = String(l);
    $("valT").textContent = String(t);
    $("valI").textContent = String(i);

    const hExp = m;
    const cExp = l - 2 * m;
    const eExp = i;
    const csExp = m - l - t + i;

    const key = `${m},${l},${t},${i}`;
    const verName = verifiedMap.get(key);
    const matchPreset = probes.find((p) => `${p.inputs.m},${p.inputs.l},${p.inputs.t},${p.inputs.i}` === key);
    const isVer = Boolean(verName);
    if (tagEl) {
      tagEl.textContent = isVer ? `VERIFIED · ${verName}` : `PREDICTED IN EMPTY SPACE${customLabel ? ` · ${customLabel}` : (matchPreset ? ` · ${matchPreset.label}` : "")}`;
      tagEl.className = isVer ? "tag ver push" : "tag pred push";
    }

    const terms = [
      formatSup("h", hExp),
      formatSup("c", cExp),
      formatSup("e", eExp),
      formatSup("Δν_Cs", csExp),
    ].filter(Boolean);
    const expr = terms.length ? terms.join(" · ") : "1 (dimensionless vacuum)";
    const dimTerms = [
      formatSup("M", m),
      formatSup("L", l),
      formatSup("T", t),
      formatSup("I", i),
    ].filter(Boolean);
    const dimExpr = dimTerms.length ? `[${dimTerms.join(" ")}]` : "[1]";

    if (outEl) {
      outEl.textContent = "";
      const s1 = document.createElement("span");
      s1.textContent = `Classical: `;
      const b1 = document.createElement("b"); b1.textContent = dimExpr;
      s1.appendChild(b1);

      const s2 = document.createElement("span");
      s2.textContent = `Empty-Space Invariants: `;
      const b2 = document.createElement("b");
      b2.style.color = isVer ? "var(--green)" : "var(--accent)";
      b2.textContent = expr;
      s2.appendChild(b2);

      const s3 = document.createElement("span");
      s3.textContent = `Exponents (h, c, e, Δν_Cs): `;
      const b3 = document.createElement("b");
      b3.textContent = `(${hExp}, ${cExp}, ${eExp}, ${csExp})`;
      s3.appendChild(b3);

      outEl.append(s1, s2, s3);
    }
  }

  if (presetsEl) {
    presetsEl.textContent = "";
    for (const p of probes) {
      const b = document.createElement("button");
      b.textContent = `${p.label} [${p.unit}] · ${p.status === "verified" ? "✓" : "?"}`;
      b.title = p.status === "verified" ? "Verified observation in codata_si.ac" : "Unseen empty-space prediction";
      b.addEventListener("click", () => {
        $("slM").value = String(p.inputs.m);
        $("slL").value = String(p.inputs.l);
        $("slT").value = String(p.inputs.t);
        $("slI").value = String(p.inputs.i);
        updateProbe(p.label);
      });
      presetsEl.appendChild(b);
    }
  }

  ["slM", "slL", "slT", "slI"].forEach((id) => $(id)?.addEventListener("input", () => updateProbe()));
  renderAutoProbes("codataAutoProbes", codata?.empty_space_probes, codata?.distinguishing_probes, (inp) => {
    $("slM").value = String(Math.max(-2, Math.min(2, Number(fmtVal(inp.m)))));
    $("slL").value = String(Math.max(-3, Math.min(3, Number(fmtVal(inp.l)))));
    $("slT").value = String(Math.max(-4, Math.min(4, Number(fmtVal(inp.t)))));
    $("slI").value = String(Math.max(-2, Math.min(2, Number(fmtVal(inp.i)))));
    updateProbe("Auto Empty-Space Probe");
  });
  renderSteps();
  updateProbe("von Klitzing R_K");
}

// -------------------------------------------- Domain B: PubChem Stoichiometry
function initPubchem(pubchem) {
  const stepsEl = $("pubchemSteps");
  const detailEl = $("pubchemStepDetail");
  const presetsEl = $("pubchemPresets");
  const outEl = $("pubchemFormulaOut");
  const tagEl = $("pubchemProbeTag");
  const steps = pubchem?.steps || [];
  const probes = pubchem?.probes || [];
  let activeStep = Math.max(0, steps.length - 1);

  const verifiedSet = new Map();
  // All 7 verified molecules from pubchem_stoich.ac
  [
    ["0,2,0,1", "Water (H2O)"],
    ["2,6,0,1", "Ethanol (C2H6O)"],
    ["1,4,0,0", "Methane (CH4)"],
    ["6,6,0,0", "Benzene (C6H6)"],
    ["9,8,0,4", "Aspirin (C9H8O4)"],
    ["0,3,1,0", "Ammonia (NH3)"],
    ["8,10,4,2", "Caffeine (C8H10N4O2)"],
  ].forEach(([k, v]) => verifiedSet.set(k, v));

  function renderSteps() {
    if (!stepsEl) return;
    stepsEl.textContent = "";
    steps.forEach((st, idx) => {
      const decVals = Object.values(st.decisions || {});
      const allPreserved = decVals.length > 0 && decVals.every((d) => d.status === "preserved");
      const card = document.createElement("div");
      card.className = `step-card${idx === activeStep ? " active" : ""}${allPreserved ? " preserved" : ""}`;
      const row = document.createElement("div");
      row.className = "row";
      row.style.minHeight = "0";
      const title = document.createElement("strong");
      title.style.fontSize = "14px";
      title.style.color = idx === activeStep ? "var(--accent)" : "var(--ink)";
      title.textContent = `L${st.index} · ${st.law}`;
      const badge = document.createElement("span");
      badge.className = allPreserved ? "tag ver push" : (idx === 0 ? "tag push" : "tag warn push");
      badge.textContent = allPreserved ? "PRESERVED" : (idx === 0 ? "SEED" : "UPDATED");
      row.append(title, badge);
      card.appendChild(row);
      card.addEventListener("click", () => { activeStep = idx; renderSteps(); });
      stepsEl.appendChild(card);
    });

    const cur = steps[activeStep];
    if (detailEl && cur) {
      const lines = [`# Step L${cur.index}: ${cur.law}`];
      for (const [k, f] of Object.entries(cur.formulas || {})) {
        const dec = cur.decisions?.[k]?.status;
        lines.push(`  ${k.padEnd(13)} = ${f}${dec ? `   [${dec.toUpperCase()}]` : ""}`);
      }
      detailEl.textContent = lines.join("\n");
    }
  }

  function updateProbe(customLabel = null) {
    const c = Number($("slC").value);
    const h = Number($("slH").value);
    const n = Number($("slN").value);
    const o = Number($("slO").value);
    $("valC").textContent = String(c);
    $("valH").textContent = String(h);
    $("valN").textContent = String(n);
    $("valO").textContent = String(o);

    // Exact integer numerator for 2 * DBE = 2 + 2c - h + n
    const dbeNum2 = 2 + 2 * c - h + n;
    const dbeStr = formatHalfInt(dbeNum2);
    const mass = 12 * c + h + 14 * n + 16 * o;
    const key = `${c},${h},${n},${o}`;
    const verName = verifiedSet.get(key);
    const matchPreset = probes.find((p) => `${p.inputs.c},${p.inputs.h},${p.inputs.n},${p.inputs.o}` === key);
    const isVer = Boolean(verName);

    if (tagEl) {
      tagEl.textContent = isVer ? `VERIFIED · ${verName}` : `PREDICTED IN EMPTY SPACE${customLabel ? ` · ${customLabel}` : (matchPreset ? ` · ${matchPreset.label}` : "")}`;
      tagEl.className = isVer ? "tag ver push" : "tag pred push";
    }

    const formulaStr = [
      c ? `C${c === 1 ? "" : c}` : "",
      h ? `H${h === 1 ? "" : h}` : "",
      n ? `N${n === 1 ? "" : n}` : "",
      o ? `O${o === 1 ? "" : o}` : "",
    ].filter(Boolean).join("") || "∅";

    if (outEl) {
      outEl.textContent = "";
      const s1 = document.createElement("span");
      s1.textContent = `Formula: `;
      const b1 = document.createElement("b"); b1.textContent = formulaStr;
      s1.appendChild(b1);

      const s2 = document.createElement("span");
      s2.textContent = `Exact DBE (ℚ): `;
      const b2 = document.createElement("b");
      b2.style.color = isVer ? "var(--green)" : "var(--accent)";
      b2.textContent = `${dbeStr}${dbeNum2 % 2 !== 0 ? " (radical / half-integer)" : ""}`;
      s2.appendChild(b2);

      const s3 = document.createElement("span");
      s3.textContent = `Nominal Mass: `;
      const b3 = document.createElement("b"); b3.textContent = `${mass} Da`;
      s3.appendChild(b3);

      outEl.append(s1, s2, s3);
    }
  }

  if (presetsEl) {
    presetsEl.textContent = "";
    for (const p of probes) {
      const b = document.createElement("button");
      b.textContent = `${p.label} (${p.formula}) · ${p.status === "verified" ? "✓" : "?"}`;
      b.addEventListener("click", () => {
        $("slC").value = String(p.inputs.c);
        $("slH").value = String(p.inputs.h);
        $("slN").value = String(p.inputs.n);
        $("slO").value = String(p.inputs.o);
        updateProbe(p.label);
      });
      presetsEl.appendChild(b);
    }
  }

  ["slC", "slH", "slN", "slO"].forEach((id) => $(id)?.addEventListener("input", () => updateProbe()));
  renderAutoProbes("pubchemAutoProbes", pubchem?.empty_space_probes, pubchem?.distinguishing_probes, (inp) => {
    $("slC").value = String(Math.max(0, Math.min(16, Number(fmtVal(inp.c)))));
    $("slH").value = String(Math.max(0, Math.min(24, Number(fmtVal(inp.h)))));
    $("slN").value = String(Math.max(0, Math.min(8, Number(fmtVal(inp.n)))));
    $("slO").value = String(Math.max(0, Math.min(10, Number(fmtVal(inp.o)))));
    updateProbe("Auto Empty-Space Probe");
  });
  renderSteps();
  updateProbe("Caffeine");
}

function gcdInt(a, b) {
  let x = Math.abs(a), y = Math.abs(b);
  while (y) { const t = x % y; x = y; y = t; }
  return x || 1;
}

function fmtExactFrac(num, den) {
  if (den === 0) return "∞ (pole)";
  if (den < 0) { num = -num; den = -den; }
  const g = gcdInt(num, den);
  const n = num / g, d = den / g;
  return d === 1 ? String(n) : `${n}/${d}`;
}

// -------------------------------------------- Domain C: Platonic Solids -> Poles -> Hyperbolic
function initPlatonic(platonic) {
  const formEl = $("platonicFormulas");
  const presetsEl = $("platonicPresets");
  const outEl = $("platonicFormulaOut");
  const tagEl = $("platonicProbeTag");
  const noteEl = $("platonicRegimeNote");
  const probes = platonic?.probes || [];

  if (formEl && platonic?.final_formulas) {
    formEl.textContent = Object.entries(platonic.final_formulas)
      .map(([k, f]) => `${k.padEnd(13)} = ${f}`)
      .join("\n");
  }

  const verifiedMap = new Map([
    ["3,3", "Tetrahedron"], ["3,4", "Cube"], ["4,3", "Octahedron"],
    ["3,5", "Dodecahedron"], ["5,3", "Icosahedron (Prism 12)"],
    ["2,3", "Triangular Dihedron"], ["2,4", "Square Dihedron"], ["2,5", "Pentagonal Dihedron"],
    ["3,2", "Triangular Hosohedron"], ["4,2", "Square Hosohedron"], ["5,2", "Pentagonal Hosohedron"],
  ]);

  function updateProbe(customLabel = null) {
    const d = Number($("slD").value);
    const s = Number($("slS").value);
    $("valD").textContent = String(d);
    $("valS").textContent = String(s);

    const denom = 2 * d + 2 * s - d * s;
    const key = `${d},${s}`;
    const verName = verifiedMap.get(key);

    if (tagEl) {
      if (verName) {
        tagEl.textContent = `VERIFIED SPHERICAL · ${verName}`;
        tagEl.className = "tag ver push";
      } else if (denom === 0) {
        tagEl.textContent = `EUCLIDEAN PLANE POLE (2d+2s−ds = 0)`;
        tagEl.className = "tag warn push";
      } else if (denom < 0) {
        tagEl.textContent = `HYPERBOLIC SIGN INVERSION (V < 0)`;
        tagEl.className = "tag warn push";
      } else {
        tagEl.textContent = `PREDICTED SPHERICAL${customLabel ? ` · ${customLabel}` : ""}`;
        tagEl.className = "tag pred push";
      }
    }

    if (outEl) {
      outEl.textContent = "";
      const s1 = document.createElement("span");
      s1.textContent = `Denominator (2d+2s−ds): `;
      const b1 = document.createElement("b");
      b1.style.color = denom > 0 ? "var(--green)" : "var(--warn)";
      b1.textContent = String(denom);
      s1.appendChild(b1);

      const s2 = document.createElement("span");
      s2.textContent = `Vertices V: `;
      const b2 = document.createElement("b");
      b2.textContent = denom === 0 ? "unknown (pole)" : fmtExactFrac(4 * s, denom);
      s2.appendChild(b2);

      const s3 = document.createElement("span");
      s3.textContent = `Faces F: `;
      const b3 = document.createElement("b");
      b3.textContent = denom === 0 ? "unknown (pole)" : fmtExactFrac(4 * d, denom);
      s3.appendChild(b3);

      const s4 = document.createElement("span");
      s4.textContent = `Edges E: `;
      const b4 = document.createElement("b");
      b4.textContent = denom === 0 ? "unknown (pole)" : fmtExactFrac(2 * d * s, denom);
      s4.appendChild(b4);

      outEl.append(s1, s2, s3, s4);
    }

    if (noteEl) {
      if (denom > 0) {
        noteEl.textContent = `Positive Gaussian curvature (2d + 2s − ds = ${denom} > 0): closes into a finite sphere with Euler characteristic V − E + F = 2.`;
      } else if (denom === 0) {
        noteEl.textContent = `Zero curvature (2d + 2s − ds = 0): exact singularity pole where finite Platonic solids flatten into an infinite Euclidean plane tiling — assess() fails closed to unknown.`;
      } else {
        noteEl.textContent = `Negative curvature (2d + 2s − ds = ${denom} < 0): crossing the Euclidean pole flips V and F negative — probe_empty_space flags sign_inversions automatically.`;
      }
    }
  }

  if (presetsEl) {
    presetsEl.textContent = "";
    for (const p of probes) {
      const b = document.createElement("button");
      const sym = p.status === "verified" ? "✓" : (p.status === "pole" ? "∞" : (p.status === "hyperbolic" ? "−" : "?"));
      b.textContent = `${p.label} · ${sym}`;
      b.addEventListener("click", () => {
        $("slD").value = String(p.inputs.d);
        $("slS").value = String(p.inputs.s);
        updateProbe(p.label);
      });
      presetsEl.appendChild(b);
    }
  }

  ["slD", "slS"].forEach((id) => $(id)?.addEventListener("input", () => updateProbe()));
  renderAutoProbes("platonicAutoProbes", platonic?.empty_space_probes, [], (inp) => {
    if (inp.d !== undefined) $("slD").value = String(Math.max(2, Math.min(7, Number(fmtVal(inp.d)))));
    if (inp.s !== undefined) $("slS").value = String(Math.max(2, Math.min(7, Number(fmtVal(inp.s)))));
    updateProbe("Auto Empty-Space Probe");
  });
  updateProbe("Icosahedron (Prism 12)");
}

// -------------------------------------------- Domain D: Planck Hyperplanes + RANK+ Ghosts
function initPlanck(planck) {
  const formEl = $("planckFormulas");
  const presetsEl = $("planckPresets");
  const outEl = $("planckFormulaOut");
  const badgesEl = $("planckHyperBadges");
  const tagEl = $("planckProbeTag");
  const ghostsEl = $("rankGhostCards");
  const probes = planck?.probes || [];

  if (formEl) {
    const lines = ["# planck_thermo_bridge.ac — 6/6 COMPRESSING_LAW (CODATA 2022)"];
    for (const [k, f] of Object.entries(planck?.final_formulas || {})) {
      lines.push(`  ${k.padEnd(13)} = ${f}`);
    }
    formEl.textContent = lines.join("\n");
  }

  const verifiedMap = new Map();
  for (const p of probes) {
    if (p.status === "verified") {
      verifiedMap.set(`${p.inputs.m},${p.inputs.l},${p.inputs.t},${p.inputs.th}`, p.label);
    }
  }

  function updateProbe(customLabel = null) {
    const m = Number($("slPM").value);
    const l = Number($("slPL").value);
    const t = Number($("slPT").value);
    const th = Number($("slPTh").value);
    $("valPM").textContent = String(m);
    $("valPL").textContent = String(l);
    $("valPT").textContent = String(t);
    $("valPTh").textContent = String(th);

    const hbar2 = m + l + t + th;
    const c2 = m - 3 * l - 5 * t + 5 * th;
    const g2 = -m + l + t - th;
    const kb = -th;
    const qFree = hbar2 === 0;
    const gFree = g2 === 0;

    const key = `${m},${l},${t},${th}`;
    const verName = verifiedMap.get(key);
    const matchPreset = probes.find((p) => `${p.inputs.m},${p.inputs.l},${p.inputs.t},${p.inputs.th}` === key);
    if (tagEl) {
      tagEl.textContent = verName
        ? `VERIFIED · ${verName}`
        : `PREDICTED IN EMPTY SPACE${customLabel ? ` · ${customLabel}` : (matchPreset ? ` · ${matchPreset.label}` : "")}`;
      tagEl.className = verName ? "tag ver push" : "tag pred push";
    }

    const pTerms = [
      hbar2 ? `ħ^(${formatHalfInt(hbar2)})` : "",
      c2 ? `c^(${formatHalfInt(c2)})` : "",
      g2 ? `G^(${formatHalfInt(g2)})` : "",
      kb ? `k_B^(${kb})` : "",
    ].filter(Boolean);
    const expr = pTerms.length ? pTerms.join(" · ") : "1 (dimensionless)";

    if (outEl) {
      outEl.textContent = "";
      const s1 = document.createElement("span");
      s1.textContent = "Dimensions (M, L, T, Θ): ";
      const b1 = document.createElement("b"); b1.textContent = `(${m}, ${l}, ${t}, ${th})`;
      s1.appendChild(b1);

      const s2 = document.createElement("span");
      s2.textContent = "Planck Basis: ";
      const b2 = document.createElement("b");
      b2.style.color = verName ? "var(--green)" : "var(--accent)";
      b2.textContent = expr;
      s2.appendChild(b2);

      outEl.append(s1, s2);
    }

    if (badgesEl) {
      badgesEl.textContent = "";
      const bQ = document.createElement("span");
      bQ.className = qFree ? "tag ver" : "tag";
      bQ.textContent = qFree ? "✓ ON ħ=0 HYPERPLANE (CLASSICAL GR: m+l+t+θ = 0)" : `ħ-active (m+l+t+θ = ${hbar2})`;
      const bG = document.createElement("span");
      bG.className = gFree ? "tag ver" : "tag";
      bG.textContent = gFree ? "✓ ON G=0 HYPERPLANE (QUANTUM-THERMO: m−l−t+θ = 0)" : `G-active (−m+l+t−θ = ${g2})`;
      badgesEl.append(bQ, bG);
    }
  }

  if (presetsEl) {
    presetsEl.textContent = "";
    for (const p of probes) {
      const b = document.createElement("button");
      b.textContent = `${p.label} [${p.symbol}] · ${p.status === "verified" ? "✓" : "?"}`;
      b.addEventListener("click", () => {
        $("slPM").value = String(p.inputs.m);
        $("slPL").value = String(p.inputs.l);
        $("slPT").value = String(p.inputs.t);
        $("slPTh").value = String(p.inputs.th);
        updateProbe(p.label);
      });
      presetsEl.appendChild(b);
    }
  }

  if (ghostsEl) {
    ghostsEl.textContent = "";
    for (const g of planck?.rank_ghosts || []) {
      const rankStr = Object.entries(g.ranks || {}).map(([k, r]) => `${k} (${r})`).join(" · ");
      for (const pr of g.probes || []) {
        const card = document.createElement("div");
        card.className = "step-card active";
        const row = document.createElement("div");
        row.className = "row";
        row.style.minHeight = "0";
        const inpStr = Object.entries(pr.inputs || {}).map(([k, v]) => `${k}=${fmtVal(v)}`).join(", ");
        const title = document.createElement("code");
        title.style.fontSize = "12px";
        title.textContent = `${g.file} · {${inpStr}}`;
        const badge = document.createElement("span");
        badge.className = "tag warn push";
        badge.textContent = `RANK+ · ${(pr.rank_raisers || []).join(",")}`;
        row.append(title, badge);
        const sm = document.createElement("small");
        sm.style.display = "block";
        sm.style.marginTop = "4px";
        sm.textContent = `Underdetermined basis: ${rankStr} — observing this empty-space point kills a ker(A) ghost polynomial and raises rank +1.`;
        card.append(row, sm);
        ghostsEl.appendChild(card);
      }
    }
  }

  ["slPM", "slPL", "slPT", "slPTh"].forEach((id) => $(id)?.addEventListener("input", () => updateProbe()));
  updateProbe("Dyson Power P_P");
}

// -------------------------------------------- Corpus Explorer & Datasets
function initCorpus(catalog) {
  const filtersEl = $("corpusFilters");
  const tbody = $("corpusTable");
  let activeGroup = "all";
  const groups = ["all", ...Array.from(new Set(catalog.map((c) => c.group))).sort()];

  function render() {
    if (!tbody) return;
    tbody.textContent = "";
    const rows = catalog.filter((c) => activeGroup === "all" || c.group === activeGroup);
    for (const c of rows) {
      const tr = document.createElement("tr");
      const formEntries = Object.entries(c.formulas || {}).map(([k, v]) => `${k} = ${v}`).join(" ; ");
      const invSuffix = (c.invariants && c.invariants.length)
        ? `   [⚖ ${c.invariants.join(" ; ")}]`
        : "";
      const postureSummary = (c.memorizing_outputs && c.memorizing_outputs.length)
        ? `MEMORIZING (${c.memorizing_outputs.join(",")})`
        : Object.values(c.postures || {}).includes("COMPRESSING_LAW")
          ? "COMPRESSING_LAW"
          : (Object.values(c.postures || {})[0] || "—");
      const cells = [c.path, c.domain, String(c.laws), String(c.records), postureSummary, (formEntries || "—") + invSuffix];
      cells.forEach((txt, idx) => {
        const td = document.createElement("td");
        td.textContent = txt;
        if (idx === 1) td.style.color = "var(--accent)";
        if (idx === 4) {
          td.style.color = txt.startsWith("MEMORIZING") ? "var(--warn)" : (txt === "COMPRESSING_LAW" ? "var(--green)" : "var(--muted)");
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    }
    if (filtersEl) {
      for (const b of filtersEl.querySelectorAll("button")) {
        b.setAttribute("aria-pressed", String(b.dataset.group === activeGroup));
      }
    }
  }

  if (filtersEl) {
    filtersEl.textContent = "";
    for (const g of groups) {
      const b = document.createElement("button");
      b.dataset.group = g;
      b.textContent = g === "all" ? `All (${catalog.length})` : g;
      b.addEventListener("click", () => { activeGroup = g; render(); });
      filtersEl.appendChild(b);
    }
  }
  render();
}

function renderDatasetsAndPrompts(data) {
  const dGrid = $("datasetGrid");
  if (dGrid) {
    dGrid.textContent = "";
    for (const d of data.datasets || []) {
      const card = document.createElement("div");
      card.className = "kpi";
      const sm = document.createElement("small");
      sm.style.color = "var(--accent)";
      sm.textContent = `${d.domain.toUpperCase()} · sha256: ${d.sha256}`;
      const st = document.createElement("strong");
      st.style.fontSize = "19px";
      st.textContent = d.name;
      const p = document.createElement("p");
      p.style.margin = "6px 0 0";
      p.textContent = d.source;
      card.append(sm, st, p);
      dGrid.appendChild(card);
    }
  }

  const wrap = $("acPromptCards");
  if (!wrap) return;
  wrap.textContent = "";
  for (const item of data.agent_prompts || []) {
    const panel = document.createElement("article");
    panel.className = "panel";

    const head = document.createElement("div");
    head.className = "row";
    const h3 = document.createElement("h3");
    h3.style.margin = "0";
    h3.textContent = item.title;
    const badge = document.createElement("span");
    badge.className = "tag ver push";
    badge.textContent = `prompt_lint ${item.score}/100 · ${item.grade}`;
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
  setupTheme();
  const tabCodata = $("tabCodata");
  const tabPubchem = $("tabPubchem");
  const tabPlatonic = $("tabPlatonic");
  const tabPlanck = $("tabPlanck");
  const tabHinges = $("tabHinges");
  const tabManifolds = $("tabManifolds");
  const tabIsomers = $("tabIsomers");
  const tabCodegen = $("tabCodegen");
  const paneCodata = $("paneCodata");
  const panePubchem = $("panePubchem");
  const panePlatonic = $("panePlatonic");
  const panePlanck = $("panePlanck");
  const paneHinges = $("paneHinges");
  const paneManifolds = $("paneManifolds");
  const paneIsomers = $("paneIsomers");
  const paneCodegen = $("paneCodegen");

  let onCodegenShow = null;
  function switchTab(which) {
    if (paneCodata) paneCodata.hidden = which !== "codata";
    if (panePubchem) panePubchem.hidden = which !== "pubchem";
    if (panePlatonic) panePlatonic.hidden = which !== "platonic";
    if (panePlanck) panePlanck.hidden = which !== "planck";
    if (paneHinges) paneHinges.hidden = which !== "hinges";
    if (paneManifolds) paneManifolds.hidden = which !== "manifolds";
    if (paneIsomers) paneIsomers.hidden = which !== "isomers";
    if (paneCodegen) paneCodegen.hidden = which !== "codegen";
    tabCodata?.setAttribute("aria-pressed", String(which === "codata"));
    tabPubchem?.setAttribute("aria-pressed", String(which === "pubchem"));
    tabPlatonic?.setAttribute("aria-pressed", String(which === "platonic"));
    tabPlanck?.setAttribute("aria-pressed", String(which === "planck"));
    tabHinges?.setAttribute("aria-pressed", String(which === "hinges"));
    tabManifolds?.setAttribute("aria-pressed", String(which === "manifolds"));
    tabIsomers?.setAttribute("aria-pressed", String(which === "isomers"));
    tabCodegen?.setAttribute("aria-pressed", String(which === "codegen"));
    if (which === "codegen" && onCodegenShow) onCodegenShow();
  }
  tabCodata?.addEventListener("click", () => switchTab("codata"));
  tabPubchem?.addEventListener("click", () => switchTab("pubchem"));
  tabPlatonic?.addEventListener("click", () => switchTab("platonic"));
  tabPlanck?.addEventListener("click", () => switchTab("planck"));
  tabHinges?.addEventListener("click", () => switchTab("hinges"));
  tabManifolds?.addEventListener("click", () => switchTab("manifolds"));
  tabIsomers?.addEventListener("click", () => switchTab("isomers"));
  tabCodegen?.addEventListener("click", () => switchTab("codegen"));

  const data = await fetch("data/helix_ac_lab.json").then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  });
  renderAcKpis(data);
  initCodata(data.codata_si);
  initPubchem(data.pubchem);
  initPlatonic(data.platonic);
  initPlanck(data.planck_thermo);
  initHinges(data.hinges_and_lattice);
  initManifolds(data.conservation_taxonomy);
  initIsomers(data.isomorphism_map);
  onCodegenShow = initCodegen(data.codegen_showcase || [], data.codegen_coverage || null);
  initCorpus(data.ac_catalog || []);
  renderDatasetsAndPrompts(data);
  if (location.hash === "#isomers") switchTab("isomers");
  if (location.hash === "#codegen") switchTab("codegen");
}

// -------------------------------------------- Domain E: Engine #9 MinMax Hinges + Q vs Z-Lattice
function initHinges(hl) {
  if (!hl) return;
  const st = hl.stoichiometry || {};
  const ec = hl.circuits || {};

  const formEl = $("stoichFormulas");
  if (formEl && st.final_formulas) {
    formEl.textContent = Object.entries(st.final_formulas)
      .map(([k, f]) => `${k.padEnd(16)} = ${f}`)
      .join("\n");
  }

  const invWrap = $("stoichInvariants");
  if (invWrap) {
    invWrap.textContent = "";
    for (const inv of st.invariants || []) {
      const sp = document.createElement("span");
      sp.className = "tag ver";
      sp.textContent = `⚖ ${inv.equation}`;
      invWrap.appendChild(sp);
    }
  }

  const svgEl = $("stoichSvg");
  const outEl = $("stoichOut");
  const stPresets = $("stoichPresets");

  function drawStoichSvg(h2, o2) {
    if (!svgEl) return;
    const NS = "http://www.w3.org/2000/svg";
    svgEl.textContent = "";
    const padL = 36, padB = 26, padT = 14, padR = 16;
    const W = 360 - padL - padR, H = 210 - padT - padB;
    const sx = (v) => padL + (v / 14) * W;
    const sy = (v) => padT + H - (v / 8) * H;

    const mk = (tag, attrs) => {
      const el = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
      return el;
    };

    // Verified [1..6] x [1..6] box
    svgEl.appendChild(mk("rect", {
      x: sx(1), y: sy(6), width: sx(6) - sx(1), height: sy(1) - sy(6),
      fill: "rgba(56, 189, 248, 0.10)", stroke: "rgba(56, 189, 248, 0.45)", "stroke-dasharray": "4 3",
    }));

    // Axes
    svgEl.appendChild(mk("line", { x1: padL, y1: sy(0), x2: sx(14), y2: sy(0), stroke: "currentColor", "stroke-opacity": 0.3 }));
    svgEl.appendChild(mk("line", { x1: padL, y1: sy(0), x2: padL, y2: sy(8), stroke: "currentColor", "stroke-opacity": 0.3 }));

    // Oblique stoichiometric ridge n_h2 = 2 * n_o2  (from (0,0) to (14,7))
    svgEl.appendChild(mk("line", {
      x1: sx(0), y1: sy(0), x2: sx(14), y2: sy(7),
      stroke: "#f59e0b", "stroke-width": 2.2,
    }));

    // Verified grid dots
    for (let x = 1; x <= 6; x++) {
      for (let y = 1; y <= 6; y++) {
        svgEl.appendChild(mk("circle", {
          cx: sx(x), cy: sy(y), r: 2.1,
          fill: x === 2 * y ? "#f59e0b" : "rgba(148, 163, 184, 0.55)",
        }));
      }
    }

    // Empty-space auto-synthesized ridge probes (8,4), (10,5), (12,6)
    for (const [px, py] of [[8, 4], [10, 5], [12, 6]]) {
      svgEl.appendChild(mk("circle", {
        cx: sx(px), cy: sy(py), r: 4.2,
        fill: "none", stroke: "#22c55e", "stroke-width": 1.6,
      }));
    }

    // Live cursor point
    svgEl.appendChild(mk("circle", {
      cx: sx(h2), cy: sy(o2), r: 5.5,
      fill: h2 === 2 * o2 ? "#f59e0b" : "#38bdf8", stroke: "#ffffff", "stroke-width": 1.6,
    }));

    const lbl = (x, y, txt, fill = "currentColor", size = 10) => {
      const t = mk("text", { x, y, fill, "font-size": size, "font-family": "monospace" });
      t.textContent = txt;
      svgEl.appendChild(t);
    };
    lbl(padL + 4, sy(6) + 12, "VERIFIED [1..6]²", "#38bdf8", 9);
    lbl(sx(8.2), sy(7.1), "ridge: n_h2 = 2·n_o2", "#f59e0b", 10);
    lbl(sx(7.8), sy(3.1), "EMPTY-SPACE PROBES", "#22c55e", 9);
    lbl(sx(11.3), 204, "n_h2 →", "currentColor", 10);
    lbl(4, 22, "n_o2", "currentColor", 10);
  }

  function updateStoich() {
    const h2 = Number($("slH2")?.value ?? 8);
    const o2 = Number($("slO2")?.value ?? 4);
    if ($("valH2")) $("valH2").textContent = String(h2);
    if ($("valO2")) $("valO2").textContent = String(o2);
    const water = Math.min(h2, 2 * o2);
    const exH2 = Math.max(0, h2 - 2 * o2);
    const exO2Num2 = Math.max(0, 2 * o2 - h2);
    const isVer = h2 >= 1 && h2 <= 6 && o2 >= 1 && o2 <= 6;
    const regime = h2 === 2 * o2 ? "EXACT STOICHIOMETRIC RIDGE" : (h2 < 2 * o2 ? "H₂-LIMITED" : "O₂-LIMITED");
    drawStoichSvg(h2, o2);
    if (outEl) {
      outEl.textContent = "";
      const addSpan = (label, val, color) => {
        const s = document.createElement("span");
        s.textContent = `${label}: `;
        const b = document.createElement("b");
        if (color) b.style.color = color;
        b.textContent = val;
        s.appendChild(b);
        outEl.appendChild(s);
      };
      addSpan("Status", `${isVer ? "VERIFIED" : "EMPTY SPACE"} · ${regime}`, isVer ? "var(--green)" : "var(--accent)");
      addSpan("H₂O Formed", `${water} mol`, "var(--green)");
      addSpan("Excess H₂", `${exH2} mol`);
      addSpan("Excess O₂", `${formatHalfInt(exO2Num2)} mol`);
      addSpan("Lavoisier H/O", `H: ${exH2 + water}=${h2} ✓ · O: ${exO2Num2 + water}=${2 * o2} ✓`, "var(--green)");
    }
  }

  if (stPresets) {
    stPresets.textContent = "";
    for (const [label, h2, o2] of [
      ["Verified Ridge (4,2)", 4, 2],
      ["Unseen Ridge (8,4) ★", 8, 4],
      ["Unseen Ridge (12,6) ★", 12, 6],
      ["H₂-Excess (10,3)", 10, 3],
      ["O₂-Excess (3,5)", 3, 5],
    ]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.addEventListener("click", () => {
        if ($("slH2")) $("slH2").value = String(h2);
        if ($("slO2")) $("slO2").value = String(o2);
        updateStoich();
      });
      stPresets.appendChild(b);
    }
  }
  ["slH2", "slO2"].forEach((id) => $(id)?.addEventListener("input", updateStoich));
  updateStoich();

  // Right Panel: Continuous Q vs Discrete Z-Lattice on electrical_circuits.ac
  const cInvEl = $("circuitInvariants");
  if (cInvEl) {
    cInvEl.textContent = "";
    for (const inv of ec.invariants || []) {
      const row = document.createElement("div");
      row.className = "row";
      row.style.margin = "5px 0";
      const badge = document.createElement("span");
      const isZ = inv.kind === "lattice_conservation";
      badge.className = isZ ? "tag warn" : "tag ver";
      badge.textContent = isZ ? "ℤ-LATTICE" : "ℚ CONTINUOUS";
      const code = document.createElement("code");
      code.textContent = inv.equation;
      const meta = document.createElement("span");
      meta.className = "push";
      meta.style.fontSize = "12px";
      meta.style.color = "var(--muted)";
      meta.textContent = `verified=${inv.verified}, empty=${inv.empty_checked}`;
      row.append(badge, code, meta);
      cInvEl.appendChild(row);
    }
  }

  const latPresets = $("latticePresets");
  const latOut = $("latticeOut");
  const latBadges = $("latticeBadges");

  function evalLatticePoint(label, num, den) {
    const nVal = num / den;
    const posBins = Math.floor(nVal / 2);
    const negBins = Math.floor((nVal - 1) / 2);
    // Exact Fraction arithmetic for n_bins % 2 = n_bins - 2 * floor(n_bins / 2)
    const parNum = num - 2 * posBins * den;
    const parityStr = fmtExactFrac(parNum, den);
    const totalStr = fmtExactFrac(num, den);
    const borderNum = num - (posBins + negBins) * den;
    const borderStr = fmtExactFrac(borderNum, den);
    const zHolds = borderNum === den;
    const qHolds = 2 * posBins * den + parNum === num;
    const isInt = den === 1;

    if (latOut) {
      latOut.textContent = "";
      const addSpan = (k, v, col) => {
        const s = document.createElement("span");
        s.textContent = `${k}: `;
        const b = document.createElement("b");
        if (col) b.style.color = col;
        b.textContent = v;
        s.appendChild(b);
        latOut.appendChild(s);
      };
      addSpan("Probe", `${label} (n_bins = ${totalStr})`, isInt ? "var(--accent)" : "var(--warn)");
      addSpan("pos_bins = n//2", String(posBins));
      addSpan("neg_bins = (n-1)//2", String(negBins), negBins < 0 ? "var(--warn)" : null);
      addSpan("bin_parity = n%2", parityStr);
      addSpan("DC Guard Residual", `${totalStr} − ${posBins} − ${negBins} = ${borderStr}`, zHolds ? "var(--green)" : "var(--warn)");
    }
    if (latBadges) {
      latBadges.textContent = "";
      const b1 = document.createElement("span");
      b1.className = "tag ver";
      b1.textContent = `ℚ Law: 2·pos + parity = ${totalStr} ${qHolds ? "✓ HOLDS" : "✗"}`;
      const b2 = document.createElement("span");
      b2.className = zHolds ? "tag ver" : "tag warn";
      b2.textContent = zHolds
        ? "ℤ-Lattice Law: total − pos − neg = 1 ✓ HOLDS ON ℤ"
        : `ℤ-Lattice Law: ${borderStr} ≠ 1 — FLOOR SHEDS ½ CELL OUTSIDE ℤ!`;
      latBadges.append(b1, b2);
    }
  }

  if (latPresets) {
    latPresets.textContent = "";
    for (const [label, num, den] of [
      ["Origin n=0 [SIGN_FLIP]", 0, 1],
      ["Frontier n=2", 2, 1],
      ["Half-Cell n=7/2 [ℚ \\ ℤ!]", 7, 2],
      ["Verified n=8", 8, 1],
      ["Frontier n=15", 15, 1],
      ["OFDM FFT n=64", 64, 1],
    ]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.addEventListener("click", () => evalLatticePoint(label, num, den));
      latPresets.appendChild(b);
    }
  }
  evalLatticePoint("Half-Cell n=7/2 [ℚ \\ ℤ!]", 7, 2);
  renderAutoProbes("circuitAutoProbes", ec.empty_space_probes, null, null);
}

// -------------------------------------------- Domain F: S^1 Circle vs H^1 Minkowski & 6-Class Conservation
function initManifolds(taxonomy) {
  const svgEl = $("manifoldSvg");
  const outEl = $("manifoldOut");
  const badgeEl = $("manifoldBadges");
  const tagEl = $("manifoldProbeTag");
  const presetsEl = $("manifoldPresets");
  const slT = $("slManifoldT");
  const valT = $("valManifoldT");
  const ns = "http://www.w3.org/2000/svg";

  function mk(tag, attrs = {}) {
    const el = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
  }

  function drawManifoldSvg(tNum, tDen) {
    if (!svgEl) return;
    svgEl.textContent = "";
    const cx = 190, cy = 110, sc = 36;
    const sx = (v) => cx + v * sc;
    const sy = (v) => cy - v * sc;

    // Axes
    svgEl.appendChild(mk("line", { x1: 20, y1: cy, x2: 360, y2: cy, stroke: "currentColor", "stroke-opacity": 0.25 }));
    svgEl.appendChild(mk("line", { x1: cx, y1: 14, x2: cx, y2: 206, stroke: "currentColor", "stroke-opacity": 0.25 }));

    // Light-cone asymptotes (gamma = ±p)
    svgEl.appendChild(mk("line", { x1: sx(-2.8), y1: sy(-2.8), x2: sx(2.8), y2: sy(2.8), stroke: "#f59e0b", "stroke-dasharray": "4 3", "stroke-opacity": 0.7 }));
    svgEl.appendChild(mk("line", { x1: sx(-2.8), y1: sy(2.8), x2: sx(2.8), y2: sy(-2.8), stroke: "#f59e0b", "stroke-dasharray": "4 3", "stroke-opacity": 0.7 }));

    // Euclidean Unit Circle S^1: x^2 + y^2 = 1
    svgEl.appendChild(mk("circle", { cx, cy, r: sc, fill: "rgba(56,189,248,0.08)", stroke: "#38bdf8", "stroke-width": 2 }));

    // Minkowski Hyperbola H^1: gamma^2 - p^2 = 1 (upper & lower sheets)
    for (const sign of [1, -1]) {
      const pts = [];
      for (let i = -24; i <= 24; i++) {
        const p = (i / 24) * 2.5;
        const g = sign * Math.sqrt(1 + p * p);
        if (Math.abs(g) <= 2.65) pts.push(`${sx(p).toFixed(1)},${sy(g).toFixed(1)}`);
      }
      svgEl.appendChild(mk("polyline", { points: pts.join(" "), fill: "none", stroke: "#22c55e", "stroke-width": 2 }));
    }

    const t = tNum / tDen;
    const xC = (1 - t * t) / (1 + t * t);
    const yC = (2 * t) / (1 + t * t);
    svgEl.appendChild(mk("circle", { cx: sx(xC), cy: sy(yC), r: 5, fill: "#38bdf8", stroke: "#ffffff", "stroke-width": 1.5 }));

    const isPole = Math.abs(tNum) === Math.abs(tDen);
    if (!isPole) {
      const gH = (1 + t * t) / (1 - t * t);
      const pH = (2 * t) / (1 - t * t);
      if (Math.abs(gH) <= 2.75 && Math.abs(pH) <= 4.4) {
        svgEl.appendChild(mk("circle", { cx: sx(pH), cy: sy(gH), r: 5.2, fill: "#22c55e", stroke: "#ffffff", "stroke-width": 1.5 }));
      }
    }

    const lbl = (x, y, txt, fill = "currentColor", size = 10) => {
      const el = mk("text", { x, y, fill, "font-size": size, "font-family": "monospace" });
      el.textContent = txt;
      svgEl.appendChild(el);
    };
    lbl(14, 24, "S¹: x² + y² = 1", "#38bdf8", 10);
    lbl(14, 38, "H¹: γ² − p² = 1", "#22c55e", 10);
    lbl(250, 24, "light cone t = ±1", "#f59e0b", 10);
    lbl(cx + 6, 22, "y, γ", "currentColor", 10);
    lbl(330, cy - 5, "x, p", "currentColor", 10);
  }

  function evalParameter(label, tNum, tDen) {
    const tStr = fmtExactFrac(tNum, tDen);
    if (valT) valT.textContent = tStr;
    const p2 = tNum * tNum;
    const q2 = tDen * tDen;
    const xStr = fmtExactFrac(q2 - p2, q2 + p2);
    const yStr = fmtExactFrac(2 * tNum * tDen, q2 + p2);
    const isPole = q2 === p2;
    const gStr = isPole ? "∅ (light-cone pole)" : fmtExactFrac(q2 + p2, q2 - p2);
    const momStr = isPole ? "∅ (light-cone pole)" : fmtExactFrac(2 * tNum * tDen, q2 - p2);
    const isPastSheet = !isPole && (q2 - p2) < 0;

    drawManifoldSvg(tNum, tDen);
    if (tagEl) {
      if (isPole) {
        tagEl.textContent = `LIGHT-CONE POLE (t = ${tStr})`;
        tagEl.className = "tag warn push";
      } else if (isPastSheet) {
        tagEl.textContent = `PAST HYPERBOLA SHEET (γ < 0)`;
        tagEl.className = "tag warn push";
      } else {
        tagEl.textContent = `${label} · EXACT ℚ`;
        tagEl.className = "tag ver push";
      }
    }
    if (outEl) {
      outEl.textContent = "";
      const addSpan = (k, v, col) => {
        const s = document.createElement("span");
        s.textContent = `${k}: `;
        const b = document.createElement("b");
        if (col) b.style.color = col;
        b.textContent = v;
        s.appendChild(b);
        outEl.appendChild(s);
      };
      addSpan("S¹ Circle (x, y)", `(${xStr}, ${yStr})`, "#38bdf8");
      addSpan("H¹ Boost (γ, p)", `(${gStr}, ${momStr})`, isPole ? "var(--warn)" : "var(--green)");
    }
    if (badgeEl) {
      badgeEl.textContent = "";
      const b1 = document.createElement("span");
      b1.className = "tag ver";
      b1.textContent = "S¹ Quadratic: x² + y² = 1 ✓ HOLDS EVERYWHERE ON ℚ";
      const b2 = document.createElement("span");
      b2.className = isPole ? "tag warn" : "tag ver";
      b2.textContent = isPole
        ? "H¹ Quadratic: 1 − t² = 0 — EXACT LIGHT-CONE POLE (assess → unknown)"
        : `H¹ Quadratic: γ² − p² = 1 ✓ HOLDS${isPastSheet ? " (EVEN ON γ < 0 BRANCH!)" : ""}`;
      badgeEl.append(b1, b2);
    }
  }

  if (presetsEl) {
    presetsEl.textContent = "";
    for (const [label, n, d, sliderVal] of [
      ["Origin t=0", 0, 1, 0],
      ["Pythagorean t=2/3 (5/13, 12/13)", 2, 3, 7],
      ["Pythagorean t=3/4 (7/25, 24/25)", 3, 4, 8],
      ["Forward Light Cone t=+1 [POLE!]", 1, 1, 10],
      ["Backward Light Cone t=-1 [POLE!]", -1, 1, -10],
      ["Past Sheet t=9/5 (-53/28, -45/28)", 9, 5, 18],
    ]) {
      const b = document.createElement("button");
      b.textContent = label;
      b.addEventListener("click", () => {
        if (slT) slT.value = String(sliderVal);
        evalParameter(label, n, d);
      });
      presetsEl.appendChild(b);
    }
  }
  slT?.addEventListener("input", () => {
    const raw = Number(slT.value);
    evalParameter(`Slider t=${fmtExactFrac(raw, 10)}`, raw, 10);
  });
  evalParameter("Pythagorean t=2/3 (5/13, 12/13)", 2, 3);

  // Right panel: Live 6-class conservation taxonomy
  const items = taxonomy?.items || [];
  const counts = taxonomy?.counts || {};
  const countTag = $("taxCountTag");
  if (countTag) countTag.textContent = `${items.length} LAWS · 6 CLASSES`;

  const kindMeta = [
    ["all", "All", items.length, "tag"],
    ["product_conservation", "ℚ× Product", counts.product_conservation || 0, "tag pred"],
    ["quadratic_conservation", "ℚ² Quadratic", counts.quadratic_conservation || 0, "tag warn"],
    ["boolean_partition", "𝔹 Partition", counts.boolean_partition || 0, "tag pred"],
    ["lattice_conservation", "ℤ Lattice", counts.lattice_conservation || 0, "tag warn"],
    ["euclidean_decomposition", "Euclidean mq+r", counts.euclidean_decomposition || 0, "tag ver"],
    ["affine_conservation", "ℚ Affine", counts.affine_conservation || 0, "tag ver"],
  ];
  const badgeLabel = {
    product_conservation: ["ℚ× PRODUCT", "tag pred"],
    quadratic_conservation: ["ℚ² QUADRATIC", "tag warn"],
    boolean_partition: ["𝔹 PARTITION", "tag pred"],
    lattice_conservation: ["ℤ LATTICE", "tag warn"],
    euclidean_decomposition: ["EUCLIDEAN", "tag ver"],
    affine_conservation: ["ℚ AFFINE", "tag ver"],
  };

  let activeKind = "all";
  const filterWrap = $("taxFilters");
  const listWrap = $("taxList");

  function renderTax() {
    if (filterWrap) {
      filterWrap.textContent = "";
      for (const [k, label, cnt] of kindMeta) {
        const b = document.createElement("button");
        b.textContent = `${label} (${cnt})`;
        b.setAttribute("aria-pressed", String(activeKind === k));
        b.addEventListener("click", () => { activeKind = k; renderTax(); });
        filterWrap.appendChild(b);
      }
    }
    if (!listWrap) return;
    listWrap.textContent = "";
    const filtered = activeKind === "all" ? items : items.filter((it) => it.kind === activeKind);
    for (const it of filtered) {
      const row = document.createElement("div");
      row.className = "row";
      row.style.margin = "5px 0";
      row.style.padding = "5px 8px";
      row.style.borderBottom = "1px solid var(--line)";
      const [bTxt, bCls] = badgeLabel[it.kind] || ["INVARIANT", "tag"];
      const badge = document.createElement("span");
      badge.className = bCls;
      badge.textContent = bTxt;
      const eq = document.createElement("code");
      eq.textContent = it.equation;
      const meta = document.createElement("span");
      meta.className = "push";
      meta.style.fontSize = "12px";
      meta.style.color = "var(--muted)";
      meta.textContent = `${it.file} (v=${it.verified}, e=${it.empty_checked})`;
      row.append(badge, eq, meta);
      listWrap.appendChild(row);
    }
  }
  renderTax();
}

// -------------------------------------------- Domain G: Periodic Table of Space Without Things (Isomorphism Map)
function initIsomers(isoMap) {
  if (!isoMap || !isoMap.clusters || !isoMap.clusters.length) return;
  const svgEl = $("isoSvg");
  const blindBtn = $("isoBlindToggle");
  const sumEl = $("isoSummary");
  const memEl = $("isoMembers");
  const filtEl = $("isoFilters");
  const listEl = $("isoClusterList");
  const countTag = $("isoCountTag");
  const ns = "http://www.w3.org/2000/svg";

  const clusters = isoMap.clusters;
  if (countTag) {
    countTag.textContent = `${isoMap.cluster_count} CLUSTERS · ${isoMap.domains_connected} DOMAINS`;
  }

  const formPalette = {
    rational: "#38bdf8",
    minmax: "#f59e0b",
    predicate: "#a855f7",
    quotient: "#22c55e",
    remainder: "#22c55e",
    polynomial: "#fb7185",
  };
  let activeForm = "all";
  let blindMode = false;
  // Default to the iconic 6-domain harmonic/Nash/resistor/lens manifold if present
  let activeCluster = clusters.find((c) => c.canonical === "(u0 * u1) / (u0 + u1)") || clusters[0];

  function mk(tag, attrs = {}) {
    const el = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
  }

  function renderGraph() {
    if (!svgEl || !activeCluster) return;
    svgEl.textContent = "";
    const cx = 210, cy = 130;
    const color = formPalette[activeCluster.form] || "#38bdf8";
    const shown = activeCluster.members.slice(0, 10);
    const n = shown.length;
    const rx = 152, ry = 92;

    // Outer dashed orbit ring
    svgEl.appendChild(mk("ellipse", {
      cx, cy, rx, ry, fill: "none", stroke: color, "stroke-opacity": 0.22, "stroke-dasharray": "4 4",
    }));

    shown.forEach((m, idx) => {
      const ang = -Math.PI / 2 + (2 * Math.PI * idx) / Math.max(1, n);
      const x = cx + Math.cos(ang) * rx;
      const y = cy + Math.sin(ang) * ry;
      svgEl.appendChild(mk("line", {
        x1: cx, y1: cy, x2: x.toFixed(1), y2: y.toFixed(1),
        stroke: color, "stroke-opacity": 0.55, "stroke-width": 1.6,
      }));
      svgEl.appendChild(mk("circle", {
        cx: x.toFixed(1), cy: y.toFixed(1), r: 6,
        fill: blindMode ? "#22c55e" : color, stroke: "#0b1220", "stroke-width": 1.5,
      }));
      const anchor = Math.cos(ang) > 0.25 ? "start" : (Math.cos(ang) < -0.25 ? "end" : "middle");
      const tx = x + Math.cos(ang) * 11;
      const ty = y + (Math.sin(ang) > 0.7 ? 15 : (Math.sin(ang) < -0.7 ? -10 : 4));
      const lbl = mk("text", {
        x: tx.toFixed(1), y: ty.toFixed(1),
        "text-anchor": anchor, fill: "currentColor", "font-size": 9.5, "font-family": "monospace",
      });
      lbl.textContent = blindMode
        ? `cell#${String(idx + 1).padStart(2, "0")}`
        : `${m.domain.split("_").slice(0, 2).join("_")}.${m.output}`;
      svgEl.appendChild(lbl);
    });

    // Center canonical manifold hub
    svgEl.appendChild(mk("rect", {
      x: cx - 96, y: cy - 22, width: 192, height: 44, rx: 10,
      fill: "var(--panel, #111827)", stroke: color, "stroke-width": 2,
    }));
    const hubTop = mk("text", {
      x: cx, y: cy - 5, "text-anchor": "middle", fill: color,
      "font-size": 9.5, "font-family": "monospace", "font-weight": "bold",
    });
    hubTop.textContent = `${activeCluster.form.toUpperCase()} · ${activeCluster.domain_count} DOMAINS`;
    const hubEq = mk("text", {
      x: cx, y: cy + 12, "text-anchor": "middle", fill: "currentColor",
      "font-size": activeCluster.canonical.length > 26 ? 9 : 11, "font-family": "monospace",
    });
    hubEq.textContent = activeCluster.canonical.slice(0, 34);
    svgEl.append(hubTop, hubEq);

    if (sumEl) {
      sumEl.textContent = "";
      for (const [k, v] of [
        ["Canonical Slot Law", `y0 = ${activeCluster.canonical}`],
        ["Engine", activeCluster.form],
        ["Connected Domains", String(activeCluster.domain_count)],
        ["Total Rules", String(activeCluster.rule_count)],
      ]) {
        const s = document.createElement("span");
        s.textContent = `${k}: `;
        const b = document.createElement("b");
        b.textContent = v;
        s.appendChild(b);
        sumEl.appendChild(s);
      }
    }

    if (memEl) {
      memEl.textContent = "";
      for (const m of activeCluster.members) {
        const row = document.createElement("div");
        row.className = "row";
        row.style.padding = "4px 6px";
        row.style.borderBottom = "1px solid var(--line)";
        const domTag = document.createElement("span");
        domTag.className = blindMode ? "tag ver" : "tag pred";
        domTag.textContent = blindMode ? `ADDR:${m.file.slice(0, 6)}` : m.domain;
        const eq = document.createElement("code");
        eq.textContent = blindMode ? m.blind_slot : `${m.output} = ${m.formula}`;
        row.append(domTag, eq);
        memEl.appendChild(row);
      }
    }
  }

  function renderList() {
    if (filtEl) {
      filtEl.textContent = "";
      const forms = ["all", "rational", "minmax", "predicate", "quotient", "polynomial"];
      for (const f of forms) {
        const cnt = f === "all" ? clusters.length : clusters.filter((c) => c.form === f).length;
        if (f !== "all" && cnt === 0) continue;
        const b = document.createElement("button");
        b.textContent = `${f === "all" ? "All" : f} (${cnt})`;
        b.setAttribute("aria-pressed", String(activeForm === f));
        b.addEventListener("click", () => { activeForm = f; renderList(); });
        filtEl.appendChild(b);
      }
    }
    if (!listEl) return;
    listEl.textContent = "";
    const filtered = activeForm === "all" ? clusters : clusters.filter((c) => c.form === activeForm);
    for (const c of filtered) {
      const btn = document.createElement("button");
      btn.style.display = "flex";
      btn.style.width = "100%";
      btn.style.justifyContent = "space-between";
      btn.style.alignItems = "center";
      btn.style.margin = "4px 0";
      btn.style.textAlign = "left";
      btn.setAttribute("aria-pressed", String(activeCluster && activeCluster.id === c.id));
      const left = document.createElement("code");
      left.textContent = c.canonical;
      const right = document.createElement("span");
      right.className = "tag ver";
      right.textContent = `${c.domain_count} domains · ${c.form}`;
      btn.append(left, right);
      btn.addEventListener("click", () => {
        activeCluster = c;
        renderGraph();
        renderList();
      });
      listEl.appendChild(btn);
    }
  }

  blindBtn?.addEventListener("click", () => {
    blindMode = !blindMode;
    blindBtn.setAttribute("aria-pressed", String(blindMode));
    renderGraph();
  });

  renderGraph();
  renderList();
}

// -------------------------------------------- Domain H: .AC -> Python / Julia / JS Code Synthesis
function initCodegen(items, cov) {
  const parityTag = $("codegenParityTag");
  if (parityTag && cov && cov.total_rules) {
    parityTag.textContent = `${cov.supported_rules}/${cov.total_rules} RULES (${cov.coverage_pct}%) · ${cov.languages}/6 LANGS · 0-ULP`;
  }
  const domEl = $("codegenDomains");
  const invEl = $("codegenInvariants");
  const titleEl = $("codegenTitle");
  const statsEl = $("codegenStats");
  const outEl = $("codegenOut");
  const copyBtn = $("codegenCopyBtn");
  const withTestsBtn = $("cgWithTestsBtn");
  const langBtns = {
    python: $("cgLangPython"),
    julia: $("cgLangJulia"),
    javascript: $("cgLangJs"),
    c: $("cgLangC"),
    fortran: $("cgLangFortran"),
    rust: $("cgLangRust"),
  };
  const langNotes = {
    python: "Python stdlib Fraction: arbitrary precision, native floor // and %, explicit non-bool coercion prevents bool <: int traps.",
    julia: "Julia Rational{BigInt}: native // rationals with Euclidean fld/mod (never truncating div/rem) and zero external packages.",
    javascript: "JavaScript BigInt Q: avoids IEEE-754 53-bit float drift; explicit qFloorDiv/qMod fixes truncating BigInt division on negatives.",
    c: "ISO C11 (-std=c11 -Wall -Wextra -Werror): PrismQ int64_t header, q_floor_div matches Python/Julia floor semantics, has_* presence flags.",
    fortran: "ISO Fortran 2008 (gfortran -std=f2008 -Wall -Werror): compiler-enforced pure functions, iso_fortran_env::int64, 132-col wrapped free form.",
    rust: "Safe Rust 2021 (#![forbid(unsafe_code)], -D warnings): 128-bit exact Q rationals, Option<Q> maps empty-space poles cleanly to None.",
  };
  const cliEl = $("codegenCliCmd");
  const noteEl = $("codegenLangNote");
  if (!items || !items.length) return;

  let activeItem = items[0];
  let activeLang = "python";
  let includeTests = false;
  const bundleCache = new Map();
  let codegenLoaded = false;

  function activeBundle() {
    if (!activeItem) return null;
    if (activeItem.code) return activeItem;
    return bundleCache.get(activeItem.domain) || null;
  }

  function currentSource() {
    const b = activeBundle();
    if (!b) return "";
    if (includeTests && b.code_with_tests && b.code_with_tests[activeLang]) {
      return b.code_with_tests[activeLang];
    }
    return (b.code && b.code[activeLang]) || "";
  }

  async function ensureBundleLoaded(item) {
    if (!item || item.code || bundleCache.has(item.domain) || !item.bundle) {
      renderCode();
      return;
    }
    if (outEl && activeItem && activeItem.domain === item.domain) {
      outEl.textContent = `Loading ${item.file} (6 exact-rational languages + self-test harnesses)…`;
    }
    try {
      const payload = await fetch(item.bundle).then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      });
      bundleCache.set(item.domain, payload);
    } catch (err) {
      if (outEl && activeItem && activeItem.domain === item.domain) {
        outEl.textContent = `Failed to load ${item.bundle}: ${err.message}`;
      }
      return;
    }
    renderCode();
  }

  function renderCode() {
    if (!activeItem) return;
    const b = activeBundle();
    const testLangs = activeItem.test_languages || Object.keys((b && b.code_with_tests) || {});
    const hasTests = testLangs.includes(activeLang);
    const useTests = includeTests && hasTests;
    const src = currentSource();
    const testRunHints = {
      python: " | python3",
      julia: " > out.jl && julia out.jl",
      javascript: " > out.js && node out.js",
      c: " > out.c && cc -std=c11 -Wall -Wextra -Werror -DPRISM_AC_SELF_TEST out.c -o out && ./out",
      fortran: " > out.f90 && gfortran -std=f2008 -Wall -Werror out.f90 -o out && ./out",
      rust: " > out.rs && rustc --test --edition=2021 -D warnings out.rs -o out && ./out",
    };
    if (titleEl) titleEl.textContent = `${activeItem.file} → ${activeLang}${useTests ? " (+self-tests)" : ""}`;
    if (cliEl) cliEl.textContent = `prism ac codegen lab/cartography/laws/${activeItem.file} --lang ${activeLang}${useTests ? ` --with-tests${testRunHints[activeLang] || ""}` : ""}`;
    if (noteEl) noteEl.textContent = langNotes[activeLang] || "";
    if (withTestsBtn) {
      withTestsBtn.disabled = !hasTests;
      withTestsBtn.setAttribute("aria-pressed", String(useTests));
    }
    if (outEl) {
      outEl.textContent = b ? src : `Select ${activeItem.file} to load 6-language synthesized source…`;
    }
    for (const [k, btn] of Object.entries(langBtns)) {
      btn?.setAttribute("aria-pressed", String(k === activeLang));
    }
    if (statsEl) {
      statsEl.textContent = "";
      for (const [k, v] of [
        ["Compiled Rules", String(activeItem.output_count)],
        ["Conservation Contracts", String(activeItem.invariant_count)],
        ["Classes", `${(activeItem.conservation_classes || []).length}/6`],
        ["Pole Guards", String(activeItem.pole_guard_count || 0)],
        ["Self-Tests", `${testLangs.length}/6 langs`],
      ]) {
        const s = document.createElement("span");
        s.textContent = `${k}: `;
        const bEl = document.createElement("b");
        bEl.textContent = v;
        s.appendChild(bEl);
        statsEl.appendChild(s);
      }
    }
    if (invEl) {
      invEl.textContent = "";
      for (const eq of activeItem.invariants || []) {
        const row = document.createElement("div");
        row.className = "row";
        row.style.padding = "4px 6px";
        row.style.borderBottom = "1px solid var(--line)";
        const c = document.createElement("code");
        c.textContent = eq;
        row.appendChild(c);
        invEl.appendChild(row);
      }
    }
  }

  function renderDomains() {
    if (!domEl) return;
    domEl.textContent = "";
    for (const it of items) {
      const btn = document.createElement("button");
      btn.style.display = "flex";
      btn.style.width = "100%";
      btn.style.justifyContent = "space-between";
      btn.style.alignItems = "center";
      btn.style.margin = "4px 0";
      btn.style.textAlign = "left";
      btn.setAttribute("aria-pressed", String(activeItem.domain === it.domain));
      const left = document.createElement("span");
      left.textContent = it.title;
      const right = document.createElement("span");
      right.className = "tag ver";
      right.textContent = `${it.invariant_count} inv · ${it.output_count} rules`;
      btn.append(left, right);
      btn.addEventListener("click", () => {
        activeItem = it;
        renderDomains();
        ensureBundleLoaded(it);
      });
      domEl.appendChild(btn);
    }
  }

  for (const [lang, btn] of Object.entries(langBtns)) {
    btn?.addEventListener("click", () => {
      activeLang = lang;
      ensureBundleLoaded(activeItem);
    });
  }
  withTestsBtn?.addEventListener("click", () => {
    includeTests = !includeTests;
    ensureBundleLoaded(activeItem);
  });
  copyBtn?.addEventListener("click", () => {
    const src = currentSource();
    if (navigator.clipboard && src) {
      navigator.clipboard.writeText(src).then(() => {
        copyBtn.textContent = "Copied ✓";
        setTimeout(() => { copyBtn.textContent = "Copy Code"; }, 1400);
      });
    }
  });

  renderDomains();
  renderCode();
  return () => {
    if (!codegenLoaded) {
      codegenLoaded = true;
      ensureBundleLoaded(activeItem);
    }
  };
}

main().catch((err) => announce(`Failed to load .AC Observatory data: ${err.message}`));
