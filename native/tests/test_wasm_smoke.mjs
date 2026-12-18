// Node v23.11.0 0-import standalone WASM parity & smoke test against Stage 0 oracle.
import assert from "node:assert/strict";
import fs from "node:fs";

const wasmBytes = fs.readFileSync("native/build/wasm/prism_native.wasm");
const mod = new WebAssembly.Module(wasmBytes);
const imports = WebAssembly.Module.imports(mod);
assert.deepEqual(imports, [], "WASM must have strictly 0 imports!");

const inst = new WebAssembly.Instance(mod, {});
const ex = inst.exports;
const enc = new TextEncoder();
const dec = new TextDecoder();
const oracle = JSON.parse(fs.readFileSync("tests/_refactor_oracle_abc/goldens/kernels_p.json", "utf8"));

const BANDS = ["MODEL","TYPES","CONTROLLER","CONTRACT","VIEW","INTERACTION","INTEGRATION","UNIT","DOMAIN","ARCH","PROCESS","DEVOPS"];
const POLES = ["ENT","SET","BND","GEN","TRN","END","LNK","SEP","ORD","MAG","TRU","ERR"];

function allocBytes(str) {
  const b = enc.encode(str);
  const ptr = b.length ? ex.prism_alloc(b.length) : 0;
  if (b.length) new Uint8Array(ex.memory.buffer).set(b, ptr);
  return { ptr, len: b.length };
}
function freeBytes(pb) { if (pb.ptr) ex.prism_free(pb.ptr); }

// 0. ABI
{
  const p = ex.prism_alloc(16);
  new DataView(ex.memory.buffer).setUint32(p, 16, true);
  assert.equal(ex.prism_abi_get_info(p), 0);
  const dv = new DataView(ex.memory.buffer);
  assert.equal(dv.getUint32(p + 4, true), 1);
  assert.equal(dv.getUint32(p + 8, true) & 0xf, 0xf); // WASM|NO_EXC|LIBC|KERNELS
  ex.prism_free(p);
}

// 1. estimate_tokens batch
{
  const rows = oracle.estimate_tokens;
  const inPtr = ex.prism_alloc(rows.length * 8);
  const outPtr = ex.prism_alloc(rows.length * 4);
  const bufs = rows.map(r => allocBytes(r.text));
  const dv = new DataView(ex.memory.buffer);
  bufs.forEach((b, i) => {
    dv.setUint32(inPtr + i * 8, b.ptr, true);
    dv.setUint32(inPtr + i * 8 + 4, b.len, true);
  });
  assert.equal(ex.prism_estimate_tokens_batch(inPtr, rows.length, outPtr), 0);
  const outDv = new DataView(ex.memory.buffer);
  rows.forEach((r, i) => assert.equal(outDv.getUint32(outPtr + i * 4, true), r.tokens));
  bufs.forEach(freeBytes);
  ex.prism_free(inPtr);
  ex.prism_free(outPtr);
}

// 2. novelty_crest batch
{
  const rows = oracle.novelty_crest;
  const inPtr = ex.prism_alloc(rows.length * 8);
  const outPtr = ex.prism_alloc(rows.length * 8);
  const bufs = rows.map(r => allocBytes(r.text));
  const dv = new DataView(ex.memory.buffer);
  bufs.forEach((b, i) => {
    dv.setUint32(inPtr + i * 8, b.ptr, true);
    dv.setUint32(inPtr + i * 8 + 4, b.len, true);
  });
  assert.equal(ex.prism_novelty_crest_batch(inPtr, rows.length, outPtr), 0);
  const outDv = new DataView(ex.memory.buffer);
  rows.forEach((r, i) => assert.ok(Math.abs(outDv.getFloat64(outPtr + i * 8, true) - r.crest) < 1e-12));
  bufs.forEach(freeBytes);
  ex.prism_free(inPtr);
  ex.prism_free(outPtr);
}

// 3. compute_text_spectrum (including IEEE-754 log2 accuracy check!)
for (const row of oracle.compute_text_spectrum) {
  const sb = allocBytes(row.text);
  const pb = allocBytes(row.path);
  const argsPtr = ex.prism_alloc(16);
  const resSize = 168; // aligned struct size on wasm32
  const outPtr = ex.prism_alloc(resSize);
  const dv0 = new DataView(ex.memory.buffer);
  dv0.setUint32(argsPtr, sb.ptr, true);
  dv0.setUint32(argsPtr + 4, sb.len, true);
  dv0.setUint32(argsPtr + 8, pb.ptr, true);
  dv0.setUint32(argsPtr + 12, pb.len, true);
  dv0.setUint32(outPtr, resSize, true);
  assert.equal(ex.prism_compute_text_spectrum(argsPtr, argsPtr + 8, outPtr), 0);
  const dv = new DataView(ex.memory.buffer);
  assert.equal(dv.getUint32(outPtr + 4, true), row.spectrum.lex_tokens);
  assert.equal(dv.getUint32(outPtr + 8, true), row.spectrum.semantic_tokens);
  const h = dv.getFloat64(outPtr + 16, true);
  assert.ok(Math.abs(h - row.spectrum.shannon_entropy_h) < 1e-12, `H mismatch on ${row.path}: ${h} vs ${row.spectrum.shannon_entropy_h}`);
  const rRisk = dv.getFloat64(outPtr + 48, true);
  assert.ok(Math.abs(rRisk - row.spectrum.rework_risk_r) < 1e-12, `R mismatch on ${row.path}: ${rRisk}`);
  for (let p = 0; p < 12; p++) {
    const sh = dv.getFloat64(outPtr + 72 + p * 8, true);
    assert.ok(Math.abs(sh - row.spectrum.pole_shares[POLES[p]]) < 1e-12);
  }
  freeBytes(sb); freeBytes(pb); ex.prism_free(argsPtr); ex.prism_free(outPtr);
}

// 4. infer_llm_band (all 22 oracle rows incl. Turkish İ/ı & long-s ſ)
for (const row of oracle.infer_llm_band) {
  const pb = allocBytes(row.path), sb = allocBytes(row.source), tb = allocBytes(row.title), vb = allocBytes(row.vertex_hint);
  const pArr = ex.prism_alloc(32), outB = ex.prism_alloc(4);
  const dv = new DataView(ex.memory.buffer);
  [pb, sb, tb, vb].forEach((b, i) => { dv.setUint32(pArr + i * 8, b.ptr, true); dv.setUint32(pArr + i * 8 + 4, b.len, true); });
  assert.equal(ex.prism_infer_llm_band_batch(pArr, pArr + 8, pArr + 16, pArr + 24, 1, outB), 0);
  const got = BANDS[new Uint8Array(ex.memory.buffer)[outB]];
  assert.equal(got, row.band, `LLM band mismatch on ${row.path}: ${got} vs ${row.band}`);
  freeBytes(pb); freeBytes(sb); freeBytes(tb); freeBytes(vb); ex.prism_free(pArr); ex.prism_free(outB);
}

// 5. eigh (K10 Laplacian repeated eigenvalues + dense 20x20)
for (const row of oracle.eigh) {
  const n = row.mat.length;
  if (n === 0) continue;
  const mPtr = ex.prism_alloc(n * n * 8), evPtr = ex.prism_alloc(n * 8), vecPtr = ex.prism_alloc(n * n * 8);
  const f64 = new Float64Array(ex.memory.buffer);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) f64[(mPtr >> 3) + r * n + c] = row.mat[r][c];
  assert.equal(ex.prism_eigh(n, mPtr, evPtr, vecPtr), 0);
  const out = new Float64Array(ex.memory.buffer, evPtr, n);
  for (let i = 0; i < n; i++) assert.ok(Math.abs(out[i] - row.evals[i]) < 1e-10, `eigh ${row.name}[${i}]`);
  ex.prism_free(mPtr); ex.prism_free(evPtr); ex.prism_free(vecPtr);
}

// 6. tarjan_sccs (overlapping_8)
{
  const row = oracle.tarjan.find(r => r.name === "overlapping_8");
  const n = row.n;
  const adj = Array.from({ length: n }, () => []);
  for (const [u, v] of row.edges) adj[u].push(v);
  const rp = [0], ci = [];
  for (const nb of adj) { ci.push(...nb); rp.push(ci.length); }
  const rpPtr = ex.prism_alloc(rp.length * 4), ciPtr = ex.prism_alloc(ci.length * 4);
  const onPtr = ex.prism_alloc(n * 4), ooPtr = ex.prism_alloc((n + 1) * 4), nsPtr = ex.prism_alloc(4);
  const dv = new DataView(ex.memory.buffer);
  rp.forEach((v, i) => dv.setUint32(rpPtr + i * 4, v, true));
  ci.forEach((v, i) => dv.setUint32(ciPtr + i * 4, v, true));
  assert.equal(ex.prism_tarjan_sccs(n, rpPtr, ciPtr, onPtr, n, ooPtr, n + 1, nsPtr), 0);
  const numSccs = dv.getUint32(nsPtr, true);
  assert.equal(numSccs, row.sccs.length);
  for (let i = 0; i < numSccs; i++) {
    const a = dv.getUint32(ooPtr + i * 4, true), b = dv.getUint32(ooPtr + (i + 1) * 4, true);
    const got = [];
    for (let j = a; j < b; j++) got.push(dv.getUint32(onPtr + j * 4, true));
    assert.deepEqual(got, row.sccs[i]);
  }
  ex.prism_free(rpPtr); ex.prism_free(ciPtr); ex.prism_free(onPtr); ex.prism_free(ooPtr); ex.prism_free(nsPtr);
}

ex.prism_wasm_reset_arena();
console.log(`test_wasm_smoke: PASS (${wasmBytes.length} bytes, 0 imports, all oracle groups verified in Node ${process.version})`);
