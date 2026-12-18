// Node v23.11.0 0-import standalone WASM parity & smoke test against Stage 0 oracle.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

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

// 6. tarjan_sccs (overlapping_8) + malformed row_ptr[0] != 0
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
  dv.setUint32(rpPtr, 5, true);
  assert.equal(ex.prism_tarjan_sccs(n, rpPtr, ciPtr, onPtr, n, ooPtr, n + 1, nsPtr), 1); // PRISM_ERR_INVALID_ARG
  ex.prism_free(rpPtr); ex.prism_free(ciPtr); ex.prism_free(onPtr); ex.prism_free(ooPtr); ex.prism_free(nsPtr);
}

// 7. assess_security_posture (wasm32 696B struct + hotspots + chromatic pairs + null element guard)
{
  const row = oracle.assess_security_posture.find(r => Object.keys(r.sources).length >= 2) || oracle.assess_security_posture[0];
  const paths = Object.keys(row.sources).sort();
  const srcs = paths.map(p => row.sources[p]);
  const defCounts = Object.fromEntries(paths.map(p => [p, 0]));
  for (const df of row.defects) defCounts[df.file] = (defCounts[df.file] || 0) + 1;
  const pBufs = paths.map(allocBytes);
  const sBufs = srcs.map(allocBytes);
  const pArr = ex.prism_alloc(paths.length * 8);
  const sArr = ex.prism_alloc(srcs.length * 8);
  const fDefs = ex.prism_alloc(paths.length * 4);
  const outSize = 696;
  const outPtr = ex.prism_alloc(outSize);
  const hsPtr = ex.prism_alloc(5 * 48);
  const tbHsPtr = ex.prism_alloc(5 * 48);
  const dv = new DataView(ex.memory.buffer);
  pBufs.forEach((b, i) => { dv.setUint32(pArr + i * 8, b.ptr, true); dv.setUint32(pArr + i * 8 + 4, b.len, true); });
  sBufs.forEach((b, i) => { dv.setUint32(sArr + i * 8, b.ptr, true); dv.setUint32(sArr + i * 8 + 4, b.len, true); });
  paths.forEach((p, i) => dv.setUint32(fDefs + i * 4, defCounts[p], true));
  dv.setUint32(outPtr, outSize, true);
  assert.equal(ex.prism_assess_security_posture(pArr, sArr, fDefs, paths.length, row.defects.length, row.cycles, 5, outPtr, hsPtr, 5, tbHsPtr, 5), 0);
  const dv2 = new DataView(ex.memory.buffer);
  assert.equal(dv2.getInt32(outPtr + 4, true), row.posture.white_light_score);
  assert.equal(dv2.getInt32(outPtr + 8, true), row.posture.trust_boundary_score);
  assert.equal(dv2.getInt32(outPtr + 12, true), row.posture.structural_integrity_score);
  assert.equal(dv2.getUint32(outPtr + 32, true), row.posture.hotspots.length);
  assert.equal(dv2.getFloat64(outPtr + 64, true), row.posture.major_band_pct);
  assert.equal(dv2.getFloat64(outPtr + 72, true), row.posture.minor_band_pct);
  assert.equal(dv2.getFloat64(outPtr + 80, true), row.posture.shannon_entropy_h);
  assert.equal(dv2.getFloat64(outPtr + 160, true), row.posture.unit_band_pct);
  // Null element guard (must return PRISM_ERR_INVALID_ARG, never trap)
  dv2.setUint32(pArr, 0, true); dv2.setUint32(pArr + 4, 5, true);
  assert.equal(ex.prism_assess_security_posture(pArr, sArr, fDefs, paths.length, 0, 0, 5, outPtr, hsPtr, 5, tbHsPtr, 5), 1);
  pBufs.forEach(freeBytes); sBufs.forEach(freeBytes);
  ex.prism_free(pArr); ex.prism_free(sArr); ex.prism_free(fDefs); ex.prism_free(outPtr); ex.prism_free(hsPtr); ex.prism_free(tbHsPtr);
}

// 8. split_lines_lf, stem_word, extract_terms, infer_se_band, classify_pole, householder_tridiag, tridiag_ql_eigh
{
  const lb = allocBytes("a\r\nb\rc\x0cd\u2028e\n");
  const args = ex.prism_alloc(8);
  const cntPtr = ex.prism_alloc(4);
  new DataView(ex.memory.buffer).setUint32(args, lb.ptr, true);
  new DataView(ex.memory.buffer).setUint32(args + 4, lb.len, true);
  assert.equal(ex.prism_split_lines_lf(args, 0, 0, 0, cntPtr), 0);
  const cnt = new DataView(ex.memory.buffer).getUint32(cntPtr, true);
  assert.equal(cnt, 3);
  const stPtr = ex.prism_alloc(cnt * 4), enPtr = ex.prism_alloc(cnt * 4);
  assert.equal(ex.prism_split_lines_lf(args, stPtr, enPtr, cnt, cntPtr), 0);
  const dv = new DataView(ex.memory.buffer);
  const lines = [];
  for (let i = 0; i < cnt; i++) {
    lines.push(dec.decode(new Uint8Array(ex.memory.buffer, dv.getUint32(stPtr + i * 4, true) + lb.ptr, dv.getUint32(enPtr + i * 4, true) - dv.getUint32(stPtr + i * 4, true))));
  }
  assert.deepEqual(lines, ["a", "b", "c\x0cd\u2028e"]);
  freeBytes(lb); ex.prism_free(args); ex.prism_free(cntPtr); ex.prism_free(stPtr); ex.prism_free(enPtr);

  // stem_word
  const wb = allocBytes("refuses"), wa = ex.prism_alloc(8), outB = ex.prism_alloc(64), ob = ex.prism_alloc(12);
  const dw = new DataView(ex.memory.buffer);
  dw.setUint32(wa, wb.ptr, true); dw.setUint32(wa + 4, wb.len, true);
  dw.setUint32(ob, outB, true); dw.setUint32(ob + 4, 0, true); dw.setUint32(ob + 8, 64, true);
  assert.equal(ex.prism_stem_word(wa, ob), 0);
  assert.equal(dec.decode(new Uint8Array(ex.memory.buffer, outB, new DataView(ex.memory.buffer).getUint32(ob + 4, true))), "refu");
  freeBytes(wb); ex.prism_free(wa); ex.prism_free(outB); ex.prism_free(ob);

  // extract_terms
  const tb = allocBytes("getFoo_barBaz"), ta = ex.prism_alloc(8), toBuf = ex.prism_alloc(128), tob = ex.prism_alloc(12);
  const dt = new DataView(ex.memory.buffer);
  dt.setUint32(ta, tb.ptr, true); dt.setUint32(ta + 4, tb.len, true);
  dt.setUint32(tob, toBuf, true); dt.setUint32(tob + 4, 0, true); dt.setUint32(tob + 8, 128, true);
  assert.equal(ex.prism_extract_terms(ta, tob), 0);
  const tStr = dec.decode(new Uint8Array(ex.memory.buffer, toBuf, new DataView(ex.memory.buffer).getUint32(tob + 4, true)));
  assert.deepEqual(tStr.split("\n"), ["bar", "baz", "foo", "getfoo_barbaz"]);
  freeBytes(tb); ex.prism_free(ta); ex.prism_free(toBuf); ex.prism_free(tob);

  // infer_se_band regression (_test.cc, .test.js, _test.go)
  const paths = ["a_test.cc", "a.test.js", "a_test.go"];
  const expBands = ["UNIT", "UNIT", "MODEL"];
  const pbs = paths.map(allocBytes);
  const pArr = ex.prism_alloc(paths.length * 8), eArr = ex.prism_alloc(paths.length * 8), oArr = ex.prism_alloc(paths.length);
  const dp = new DataView(ex.memory.buffer);
  pbs.forEach((b, i) => { dp.setUint32(pArr + i * 8, b.ptr, true); dp.setUint32(pArr + i * 8 + 4, b.len, true); dp.setUint32(eArr + i * 8, 0, true); dp.setUint32(eArr + i * 8 + 4, 0, true); });
  assert.equal(ex.prism_infer_se_band_batch(pArr, eArr, paths.length, oArr), 0);
  paths.forEach((_, i) => assert.equal(BANDS[new Uint8Array(ex.memory.buffer)[oArr + i]], expBands[i]));
  pbs.forEach(freeBytes); ex.prism_free(pArr); ex.prism_free(eArr); ex.prism_free(oArr);

  // classify_pole regression (Myanmar digit '၀', '²', '①')
  for (const ch of ["၀", "²", "①"]) {
    const cb = allocBytes(ch), ca = ex.prism_alloc(8), po = ex.prism_alloc(1);
    const dc = new DataView(ex.memory.buffer);
    dc.setUint32(ca, cb.ptr, true); dc.setUint32(ca + 4, cb.len, true);
    assert.equal(ex.prism_classify_pole(ca, po), 0);
    assert.equal(POLES[new Uint8Array(ex.memory.buffer)[po]], "MAG");
    freeBytes(cb); ex.prism_free(ca); ex.prism_free(po);
  }

  // infer_llm_band regressions (BOM + vertex_hint long-s)
  {
    const sb = allocBytes("ppo\ufeffeval_suite"), sa = ex.prism_alloc(8), cnts = ex.prism_alloc(48);
    new DataView(ex.memory.buffer).setUint32(sa, sb.ptr, true);
    new DataView(ex.memory.buffer).setUint32(sa + 4, sb.len, true);
    assert.equal(ex.prism_count_llm_content_hits(sa, cnts), 0);
    const cdv = new DataView(ex.memory.buffer);
    assert.equal(cdv.getUint32(cnts + 4, true), 1);  // INTEGRATION (eval_suite)
    assert.equal(cdv.getUint32(cnts + 12, true), 1); // MODEL (ppo)
    freeBytes(sb); ex.prism_free(sa); ex.prism_free(cnts);

    const pb = allocBytes("a/x.py"), vb = allocBytes("data\u017fet"), p4 = ex.prism_alloc(32), o1 = ex.prism_alloc(1);
    const dv = new DataView(ex.memory.buffer);
    [{ ptr: pb.ptr, len: pb.len }, { ptr: 0, len: 0 }, { ptr: 0, len: 0 }, { ptr: vb.ptr, len: vb.len }]
      .forEach((b, i) => { dv.setUint32(p4 + i * 8, b.ptr, true); dv.setUint32(p4 + i * 8 + 4, b.len, true); });
    assert.equal(ex.prism_infer_llm_band_batch(p4, p4 + 8, p4 + 16, p4 + 24, 1, o1), 0);
    assert.equal(BANDS[new Uint8Array(ex.memory.buffer)[o1]], "MODEL");
    freeBytes(pb); freeBytes(vb); ex.prism_free(p4); ex.prism_free(o1);
  }

  // householder_tridiag + tridiag_ql_eigh direct smoke
  {
    const n = 4;
    const mat = [4, 1, -2, 2, 1, 2, 0, 1, -2, 0, 3, -2, 2, 1, -2, -1];
    const mp = ex.prism_alloc(n * n * 8), dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
    const qp = ex.prism_alloc(n * n * 8), evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
    new Float64Array(ex.memory.buffer, mp, n * n).set(mat);
    assert.equal(ex.prism_householder_tridiag(n, mp, dp, ep, qp), 0);
    assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, qp, 60, evp, vp), 0);
    const evDirect = Array.from(new Float64Array(ex.memory.buffer, evp, n));
    assert.equal(ex.prism_eigh(n, mp, evp, vp), 0);
    const evFull = Array.from(new Float64Array(ex.memory.buffer, evp, n));
    for (let i = 0; i < n; i++) assert.ok(Math.abs(evDirect[i] - evFull[i]) < 1e-10);
    ex.prism_free(mp); ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(qp); ex.prism_free(evp); ex.prism_free(vp);
  }

  // tridiag_ql_eigh diagonal overflow regression (|d[m]| + |d[m+1]| > DBL_MAX)
  for (const off of [1e300, 1e295]) {
    const dp = ex.prism_alloc(16), ep = ex.prism_alloc(8), evp = ex.prism_alloc(16), vp = ex.prism_alloc(32);
    new Float64Array(ex.memory.buffer, dp, 2).set([1e308, 1e308]);
    new Float64Array(ex.memory.buffer, ep, 1).set([off]);
    assert.equal(ex.prism_tridiag_ql_eigh(2, dp, ep, 0, 60, evp, vp), 0);
    const ev = Array.from(new Float64Array(ex.memory.buffer, evp, 2));
    const V = Array.from(new Float64Array(ex.memory.buffer, vp, 4));
    assert.ok(ev[0] < 1e308 && ev[1] > 1e308, `expected split eigenvalues for off=${off}, got ${ev}`);
    assert.ok(Math.abs(ev[0] - (1e308 - off)) <= 1e293);
    assert.ok(Math.abs(ev[1] - (1e308 + off)) <= 1e293);
    assert.ok(Math.abs(V[0]) > 0.7 && Math.abs(V[1]) > 0.7, `expected rotated eigenvectors for off=${off}, got ${V}`);
    ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
  }
  {
    // Genuine deflation + opposite-sign huge diagonals + DBL_MAX in WASM
    const dp = ex.prism_alloc(16), ep = ex.prism_alloc(8), evp = ex.prism_alloc(16), vp = ex.prism_alloc(32);
    new Float64Array(ex.memory.buffer, dp, 2).set([1e308, 1e308]);
    new Float64Array(ex.memory.buffer, ep, 1).set([1e290]);
    assert.equal(ex.prism_tridiag_ql_eigh(2, dp, ep, 0, 60, evp, vp), 0);
    assert.deepEqual(Array.from(new Float64Array(ex.memory.buffer, evp, 2)), [1e308, 1e308]);
    assert.deepEqual(Array.from(new Float64Array(ex.memory.buffer, vp, 4)), [1, 0, 0, 1]);

    new Float64Array(ex.memory.buffer, dp, 2).set([-1e308, 1e308]);
    new Float64Array(ex.memory.buffer, ep, 1).set([1e300]);
    assert.equal(ex.prism_tridiag_ql_eigh(2, dp, ep, 0, 60, evp, vp), 0);
    const evOpp = Array.from(new Float64Array(ex.memory.buffer, evp, 2));
    assert.ok(Number.isFinite(evOpp[0]) && Number.isFinite(evOpp[1]));
    assert.ok(Math.abs(evOpp[0] + 1e308) <= 1e294 && Math.abs(evOpp[1] - 1e308) <= 1e294);

    const dmax = Number.MAX_VALUE;
    new Float64Array(ex.memory.buffer, dp, 2).set([dmax, dmax]);
    new Float64Array(ex.memory.buffer, ep, 1).set([1.79e308]);
    assert.equal(ex.prism_tridiag_ql_eigh(2, dp, ep, 0, 60, evp, vp), 0);
    const evMax = Array.from(new Float64Array(ex.memory.buffer, evp, 2));
    assert.ok(Number.isFinite(evMax[0]) && Math.abs(evMax[0] - (dmax - 1.79e308)) <= 1e294);
    assert.equal(evMax[1], Infinity);
    ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
  }
  {
    // Subnormal + huge block scaling regression (kDown must not flush e[l] to 0.0 -> 0/0 NaN)
    const sub = 5e-324;
    const dmax = Number.MAX_VALUE;
    const cases = [
      { d: [sub, 0.0, 0.0], e: [sub, 1e301], exp: [-1e301, sub, 1e301] },
      { d: [sub, sub, 0.0], e: [sub, 1e301], exp: [-1e301, sub, 1e301] },
      { d: [0.0, sub, 0.0], e: [sub, 1e301], exp: [-1e301, 0.0, 1e301] },
      { d: [sub, 0.0, 0.0], e: [-sub, -1e301], exp: [-1e301, sub, 1e301] },
      { d: [1e-320, 0.0, 0.0], e: [sub, 1e301], exp: [-1e301, 1e-320, 1e301] },
      { d: [sub, 0.0, 0.0], e: [6e-322, 1e301], exp: [-1e301, sub, 1e301] },
      { d: [sub, 0.0, 0.0], e: [1e-321, 1e301], exp: [-1e301, 0.0, 1e301] },
      { d: [sub, 0.0, 0.0], e: [sub, dmax], exp: [-dmax, sub, dmax] },
      { d: [sub, sub, 0.0, 0.0], e: [sub, 1e-322, 1e301], exp: [-1e301, 0.0, 2.0 * sub, 1e301] },
      { d: [0.0, 0.0, sub, sub], e: [1e301, 1e-322, sub], exp: [-1e301, 0.0, 2.0 * sub, 1e301] },
      { d: [0.0, 0.0, sub, sub, 0.0, 0.0], e: [1e301, 1e-322, sub, 1e-322, 1e301], exp: [-1e301, -1e301, 0.0, 2.0 * sub, 1e301, 1e301] },
      { d: [0.0, 0.0, 0.0, 0.0], e: [1e301, sub, 1e301], exp: [-1e301, -1e301, 1e301, 1e301] },
    ];
    for (const tc of cases) {
      const n = tc.d.length;
      const dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
      const evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
      new Float64Array(ex.memory.buffer, dp, n).set(tc.d);
      new Float64Array(ex.memory.buffer, ep, n - 1).set(tc.e);
      assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, 0, 60, evp, vp), 0);
      const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
      const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
      for (let i = 0; i < n; i++) {
        assert.ok(Number.isFinite(ev[i]), `non-finite ev[${i}]=${ev[i]} for d=${tc.d} e=${tc.e}`);
        const tol = Math.abs(tc.exp[i]) > 1 ? Math.abs(tc.exp[i]) * 1e-12 : 0;
        assert.ok(Math.abs(ev[i] - tc.exp[i]) <= tol, `ev[${i}]=${ev[i]} vs ${tc.exp[i]} for d=${tc.d} e=${tc.e}`);
      }
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
          let dot = 0;
          for (let r = 0; r < n; r++) {
            assert.ok(Number.isFinite(V[r * n + i]));
            dot += V[r * n + i] * V[r * n + j];
          }
          assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `V not orthonormal at (${i},${j}): ${dot}`);
        }
      }
      ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
    }
    // Normwise-accurate scaled Jacobi fallback cases
    const normCases = [
      { d: [1e308, 0.0, -1e308, 0.0, 0.0], e: [1e307, 1e308, 1e307, 1e-50], exp: [-1.6235449477036254e308, -9.997980815643938e303, 0.0, 6.044696635906865e307, 1.0191752639210953e308], tol: 1e308 * 1e-12 },
      { d: [-1.2e308, 0.0, 1.2e308, 0.0, 0.0], e: [1e300, 1e308, 1e300, 1e-200], exp: [-1.2e308, -5.661903789690602e307, 0.0, 0.0, 1.7661903789690602e308], tol: 1.2e308 * 1e-12 },
    ];
    for (const tc of normCases) {
      const n = tc.d.length;
      const dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
      const evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
      new Float64Array(ex.memory.buffer, dp, n).set(tc.d);
      new Float64Array(ex.memory.buffer, ep, n - 1).set(tc.e);
      assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, 0, 60, evp, vp), 0);
      const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
      const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
      for (let i = 0; i < n; i++) {
        assert.ok(Number.isFinite(ev[i]), `non-finite normCase ev[${i}]=${ev[i]}`);
        assert.ok(Math.abs(ev[i] - tc.exp[i]) <= tc.tol, `normCase ev[${i}]=${ev[i]} vs ${tc.exp[i]}`);
      }
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
          let dot = 0;
          for (let r = 0; r < n; r++) {
            assert.ok(Number.isFinite(V[r * n + i]));
            dot += V[r * n + i] * V[r * n + j];
          }
          assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `V not orthonormal at (${i},${j}): ${dot}`);
        }
      }
      ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
    }
    // Extreme ±DBL_MAX scaled fallback cases (zero NaNs, orthonormal V)
    const fbCases = [
      { d: [-dmax, 1e-320, 1e300, -dmax, -1e-300, -sub], e: [1e301, dmax, 1e308, -dmax, 1e-300], mi: 60 },
      { d: [6e-322, 0.0, dmax, 1e-308, 1e-300, -dmax], e: [1e301, -dmax, dmax, 1e-308, sub], mi: 60 },
      { d: [1e307, 1e-301, 1e-300, -1e301, -0.0, 1e-301, -0.0, -sub, 1e-320, 1e-16], e: [1e-306, 1e-306, -1e308, dmax, 1e307, 1e-310, 2.2250738585072014e-308, 2.2250738585072014e-308, sub], mi: 60 },
      { d: [1e308, -1e308, 0.0], e: [1e308, 1e-200], mi: 1 },
      { d: [1e-299, -dmax, sub, 1.000001e300, 1e-306, 1e-299, 1e-323, 1e-322, -sub, 0.0, 1e308, -1e308, 1e-321, 1e-310, dmax, -1e301], e: [-1e307, 1e-321, 1e307, 1e-301, 1e308, -sub, 1e-299, -sub, 1e300, 1e-322, 1.0, 1e308, sub, 1e-299, -1e308], mi: 1 },
      { d: [-1e307, 1e-300, 2.2250738585072014e-308, 6.37e-322, dmax, sub, 1e-300, 2.2250738585072014e-308, -1e300, 1e300, -dmax, 6.37e-322, -1e308, dmax, 1e-322, 1e-322], e: [6.37e-322, 1e308, 1e-321, 1e307, sub, 1e-300, 2.2250738585072014e-308, 1e-321, 1e-301, -1e308, 1e-323, 1e-323, -dmax, 1.0, -0.0], mi: 1 },
    ];
    for (const tc of fbCases) {
      const n = tc.d.length;
      const dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
      const evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
      new Float64Array(ex.memory.buffer, dp, n).set(tc.d);
      new Float64Array(ex.memory.buffer, ep, n - 1).set(tc.e);
      assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, 0, tc.mi, evp, vp), 0);
      const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
      const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
      for (let i = 0; i < n; i++) assert.ok(!Number.isNaN(ev[i]), `NaN ev[${i}] for fbCase`);
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
          let dot = 0;
          for (let r = 0; r < n; r++) {
            assert.ok(Number.isFinite(V[r * n + i]));
            dot += V[r * n + i] * V[r * n + j];
          }
          assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `V not orthonormal at (${i},${j}): ${dot}`);
        }
      }
      ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
    }
    // Full prism_eigh (n=6 -> householder_tridiag + tridiag_ql_eigh) on subnormal + 1e301
    {
      const n = 6;
      const d = [sub, 0.0, 0.0, sub, sub, 0.0];
      const e = [sub, 1e301, 1e-322, sub, 1e301];
      const mat = new Float64Array(n * n);
      for (let i = 0; i < n; i++) {
        mat[i * n + i] = d[i];
        if (i + 1 < n) { mat[i * n + i + 1] = e[i]; mat[(i + 1) * n + i] = e[i]; }
      }
      const mp = ex.prism_alloc(n * n * 8), evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
      new Float64Array(ex.memory.buffer, mp, n * n).set(mat);
      assert.equal(ex.prism_eigh(n, mp, evp, vp), 0);
      const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
      const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
      const exp = [-1e301, -1e301, 0.0, sub, 1e301, 1e301];
      for (let i = 0; i < n; i++) {
        assert.ok(Number.isFinite(ev[i]), `non-finite eigh6 ev[${i}]=${ev[i]}`);
        const tol = Math.abs(exp[i]) > 1 ? Math.abs(exp[i]) * 1e-12 : 1e-320;
        assert.ok(Math.abs(ev[i] - exp[i]) <= tol, `eigh6 ev[${i}]=${ev[i]} vs ${exp[i]}`);
      }
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
          let dot = 0;
          for (let r = 0; r < n; r++) {
            assert.ok(Number.isFinite(V[r * n + i]));
            dot += V[r * n + i] * V[r * n + j];
          }
          assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `eigh6 V not orthonormal at (${i},${j}): ${dot}`);
        }
      }
      ex.prism_free(mp); ex.prism_free(evp); ex.prism_free(vp);
    }
    // Scaled Jacobi tol regression: scaling A by scale_down must also scale tol.
    {
      const n = 3;
      const mat = [1e301, 0.0, 0.0, 0.0, 0.0, 1e-8, 0.0, 1e-8, 0.0];
      const mp = ex.prism_alloc(n * n * 8), evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
      new Float64Array(ex.memory.buffer, mp, n * n).set(mat);
      assert.equal(ex.prism_eigh(n, mp, evp, vp), 0);
      const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
      const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
      assert.ok(Math.abs(ev[0] + 1e-8) <= 1e-22, `jacobi_scaled_tol ev[0]=${ev[0]}`);
      assert.ok(Math.abs(ev[1] - 1e-8) <= 1e-22, `jacobi_scaled_tol ev[1]=${ev[1]}`);
      assert.ok(Math.abs(ev[2] - 1e301) <= 1e289, `jacobi_scaled_tol ev[2]=${ev[2]}`);
      assert.ok(Math.abs(V[1 * n + 0]) > 0.7 && Math.abs(V[2 * n + 0]) > 0.7);
      assert.ok(Math.abs(V[1 * n + 1]) > 0.7 && Math.abs(V[2 * n + 1]) > 0.7);
      assert.ok(Math.abs(Math.abs(V[0 * n + 2]) - 1.0) < 1e-12);
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n; j++) {
          let dot = 0;
          for (let r = 0; r < n; r++) {
            assert.ok(Number.isFinite(V[r * n + i]));
            dot += V[r * n + i] * V[r * n + j];
          }
          assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `jacobi_scaled_tol V not orthonormal at (${i},${j}): ${dot}`);
        }
      }
      ex.prism_free(mp); ex.prism_free(evp); ex.prism_free(vp);
    }
    // Pre-scaled QL block fallback must also pass tol * kDown into jacobi_eigh_dense.
    {
      const checkQlTol = (d, e, mi, exp, tols, label) => {
        const n = d.length;
        const dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
        const evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
        new Float64Array(ex.memory.buffer, dp, n).set(d);
        new Float64Array(ex.memory.buffer, ep, n - 1).set(e);
        assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, 0, mi, evp, vp), 0);
        const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
        const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
        for (let i = 0; i < n; i++) {
          assert.ok(Number.isFinite(ev[i]), `${label} non-finite ev[${i}]=${ev[i]}`);
          assert.ok(Math.abs(ev[i] - exp[i]) <= tols[i], `${label} ev[${i}]=${ev[i]} vs ${exp[i]}`);
        }
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            let dot = 0;
            for (let r = 0; r < n; r++) {
              assert.ok(Number.isFinite(V[r * n + i]));
              dot += V[r * n + i] * V[r * n + j];
            }
            assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `${label} V not orthonormal at (${i},${j}): ${dot}`);
          }
        }
        ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
      };
      checkQlTol([1e303, 0, 0, 0], [1e303, 1e-9, 1e-9], 60,
        [-6.180339887498948e302, -1e-9, 1e-9, 1.618033988749895e303],
        [1e291, 1e-22, 1e-22, 1e291], "ql_block_scaled_tol_mi60_1e303");
      checkQlTol([1e303, 0, 0, 0], [1e292, 1e-10, 1e-10], 60,
        [-1e281, -1e-10, 1e-10, 1e303],
        [1e269, 1e-23, 1e-23, 1e291], "ql_block_scaled_tol_mi60_1e292");
      checkQlTol([1e308, 0, 0, 0], [1e296, 1e-9, 1e-9], 60,
        [-1e284, -1e-9, 1e-9, 1e308],
        [1e272, 1e-22, 1e-22, 1e296], "ql_block_scaled_tol_mi60_1e308");
      checkQlTol([1e301, 0, 0, 0], [1e301, 1e-10, 1e-10], 60,
        [-6.180339887498948e300, -1e-10, 1e-10, 1.618033988749895e301],
        [1e289, 1e-23, 1e-23, 1e289], "ql_block_scaled_tol_mi60_1e301");
      checkQlTol([1e303, 0, 0, 0], [1e292, 1e-9, 1e-9], 1,
        [-1e281, -1e-9, 1e-9, 1e303],
        [1e269, 1e-22, 1e-22, 1e291], "ql_block_scaled_tol_mi1");
      // sn=65 double-scaling path (kDown=1/256 then jacobi scale_down=1/16384).
      {
        const n = 65;
        const d = new Array(n).fill(0.0); d[0] = 1e303;
        const e = new Array(n - 1).fill(1e-12); e[0] = 1e292; e[n - 2] = 1e-9;
        const dp = ex.prism_alloc(n * 8), ep = ex.prism_alloc((n - 1) * 8);
        const evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
        new Float64Array(ex.memory.buffer, dp, n).set(d);
        new Float64Array(ex.memory.buffer, ep, n - 1).set(e);
        assert.equal(ex.prism_tridiag_ql_eigh(n, dp, ep, 0, 1, evp, vp), 0);
        const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
        const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
        for (let i = 0; i < n; i++) assert.ok(Number.isFinite(ev[i]));
        assert.ok(Math.abs(ev[0] + 1e281) <= 1e269, `ql_n65 ev[0]=${ev[0]}`);
        assert.ok(Math.abs(ev[1] + 1e-9) <= 1e-14, `ql_n65 ev[1]=${ev[1]}`);
        assert.ok(Math.abs(ev[n - 2] - 1e-9) <= 1e-14, `ql_n65 ev[63]=${ev[n - 2]}`);
        assert.ok(Math.abs(ev[n - 1] - 1e303) <= 1e291, `ql_n65 ev[64]=${ev[n - 1]}`);
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            let dot = 0;
            for (let r = 0; r < n; r++) {
              assert.ok(Number.isFinite(V[r * n + i]));
              dot += V[r * n + i] * V[r * n + j];
            }
            assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `ql_n65 V not orthonormal at (${i},${j}): ${dot}`);
          }
        }
        ex.prism_free(dp); ex.prism_free(ep); ex.prism_free(evp); ex.prism_free(vp);
      }
      // Full prism_eigh(6) default path hitting block_scaled fallback at max_iter=60.
      {
        const n = 6;
        const mat = new Float64Array(n * n);
        mat[0] = 1e303;
        mat[0 * n + 1] = mat[1 * n + 0] = 1e303;
        mat[1 * n + 2] = mat[2 * n + 1] = 1e-9;
        mat[2 * n + 3] = mat[3 * n + 2] = 1e-9;
        const mp = ex.prism_alloc(n * n * 8), evp = ex.prism_alloc(n * 8), vp = ex.prism_alloc(n * n * 8);
        new Float64Array(ex.memory.buffer, mp, n * n).set(mat);
        assert.equal(ex.prism_eigh(n, mp, evp, vp), 0);
        const ev = Array.from(new Float64Array(ex.memory.buffer, evp, n));
        const V = Array.from(new Float64Array(ex.memory.buffer, vp, n * n));
        const exp = [-6.180339887498948e302, -1e-9, 0.0, 0.0, 1e-9, 1.618033988749895e303];
        const tols = [1e291, 1e-22, 1e-22, 1e-22, 1e-22, 1e291];
        for (let i = 0; i < n; i++) {
          assert.ok(Number.isFinite(ev[i]));
          assert.ok(Math.abs(ev[i] - exp[i]) <= tols[i], `eigh6_bs ev[${i}]=${ev[i]} vs ${exp[i]}`);
        }
        for (let i = 0; i < n; i++) {
          for (let j = 0; j < n; j++) {
            let dot = 0;
            for (let r = 0; r < n; r++) {
              assert.ok(Number.isFinite(V[r * n + i]));
              dot += V[r * n + i] * V[r * n + j];
            }
            assert.ok(Math.abs(dot - (i === j ? 1 : 0)) < 1e-12, `eigh6_bs V not orthonormal at (${i},${j}): ${dot}`);
          }
        }
        ex.prism_free(mp); ex.prism_free(evp); ex.prism_free(vp);
      }
    }
  }

  // assess_security_posture duplicate-path stability + uint32_t defect overflow (PRISM_ERR_OVERFLOW = 5)
  {
    const kN = 16;
    const pb = allocBytes("server.py");
    let srcTxt = "";
    for (let k = 0; k < 25; k++) srcTxt += `alpha_${k} = ${k}\n`;
    const sb = allocBytes(srcTxt);
    const pArr = ex.prism_alloc(kN * 8), sArr = ex.prism_alloc(kN * 8), fDefs = ex.prism_alloc(kN * 4);
    const outPtr = ex.prism_alloc(696), hsPtr = ex.prism_alloc(kN * 48), tbHsPtr = ex.prism_alloc(kN * 48);
    const dv = new DataView(ex.memory.buffer);
    for (let i = 0; i < kN; i++) {
      dv.setUint32(pArr + i * 8, pb.ptr, true); dv.setUint32(pArr + i * 8 + 4, pb.len, true);
      dv.setUint32(sArr + i * 8, sb.ptr, true); dv.setUint32(sArr + i * 8 + 4, sb.len, true);
      dv.setUint32(fDefs + i * 4, 0, true);
    }
    dv.setUint32(outPtr, 696, true);
    assert.equal(ex.prism_assess_security_posture(pArr, sArr, fDefs, kN, 0, 0, kN, outPtr, hsPtr, kN, tbHsPtr, kN), 0);
    const dv2 = new DataView(ex.memory.buffer);
    assert.equal(dv2.getUint32(outPtr + 32, true), kN);
    assert.equal(dv2.getUint32(outPtr + 36, true), kN);
    for (let i = 0; i < kN; i++) {
      assert.equal(dv2.getUint32(hsPtr + i * 48, true), i);
      assert.equal(dv2.getUint32(tbHsPtr + i * 48, true), i);
    }
    // Same-band, pair_defects, and tb_defects overflow (all leave `out` untouched)
    dv2.setUint32(fDefs, 0xffffffff, true);
    dv2.setUint32(fDefs + 4, 1, true);
    dv2.setInt32(outPtr + 4, 77, true);
    assert.equal(ex.prism_assess_security_posture(pArr, sArr, fDefs, 2, 0xffffffff, 0, 5, outPtr, hsPtr, 5, tbHsPtr, 5), 5);
    assert.equal(new DataView(ex.memory.buffer).getInt32(outPtr + 4, true), 77);
    for (const [p0, p1] of [["a.py", "types.py"], ["server.py", "arch.md"]]) {
      const b0 = allocBytes(p0), b1 = allocBytes(p1);
      const dvm = new DataView(ex.memory.buffer);
      dvm.setUint32(pArr, b0.ptr, true); dvm.setUint32(pArr + 4, b0.len, true);
      dvm.setUint32(pArr + 8, b1.ptr, true); dvm.setUint32(pArr + 12, b1.len, true);
      dvm.setInt32(outPtr + 4, 77, true);
      assert.equal(ex.prism_assess_security_posture(pArr, sArr, fDefs, 2, 0xffffffff, 0, 5, outPtr, hsPtr, 5, tbHsPtr, 5), 5);
      assert.equal(new DataView(ex.memory.buffer).getInt32(outPtr + 4, true), 77);
      freeBytes(b0); freeBytes(b1);
    }
    freeBytes(pb); freeBytes(sb);
    ex.prism_free(pArr); ex.prism_free(sArr); ex.prism_free(fDefs);
    ex.prism_free(outPtr); ex.prism_free(hsPtr); ex.prism_free(tbHsPtr);
  }

  // Direct WASM IEEE-754 hypot_d probe (compiles wasm_rt.hpp __wasm__ branch with 0 imports)
  {
    const wasmCxx = process.env.WASM_CXX || "/opt/homebrew/opt/emscripten/libexec/llvm/bin/clang++";
    const wasmLd = process.env.WASM_LD || "/opt/homebrew/opt/emscripten/libexec/llvm/bin/wasm-ld";
    if (fs.existsSync(wasmCxx) && fs.existsSync(wasmLd)) {
      const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "prism-hypot-"));
      try {
        const srcPath = path.join(tmpDir, "hypot_probe.cpp");
        const objPath = path.join(tmpDir, "hypot_probe.o");
        const outWasm = path.join(tmpDir, "hypot_probe.wasm");
        fs.writeFileSync(
          srcPath,
          '#include "wasm_rt.hpp"\nextern "C" __attribute__((visibility("default"))) double probe_hypot(double x, double y) { return prism::rt::hypot_d(x, y); }\n'
        );
        execFileSync(wasmCxx, [
          "--target=wasm32", "-std=c++20", "-O3", "-ffp-contract=off", "-ffreestanding", "-nostdlib",
          "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-fno-exceptions", "-fno-rtti",
          "-Inative/common", "-c", srcPath, "-o", objPath,
        ]);
        execFileSync(wasmLd, ["--no-entry", "--export-dynamic", "--strip-all", objPath, "-o", outWasm]);
        const hMod = new WebAssembly.Module(fs.readFileSync(outWasm));
        assert.deepEqual(WebAssembly.Module.imports(hMod), []);
        const { probe_hypot } = new WebAssembly.Instance(hMod, {}).exports;
        assert.ok(Number.isNaN(probe_hypot(0.0, NaN)));
        assert.ok(Number.isNaN(probe_hypot(NaN, 0.0)));
        assert.ok(Number.isNaN(probe_hypot(NaN, NaN)));
        assert.equal(probe_hypot(Infinity, NaN), Infinity);
        assert.equal(probe_hypot(-Infinity, NaN), Infinity);
        assert.equal(probe_hypot(NaN, -Infinity), Infinity);
        assert.equal(probe_hypot(Infinity, Infinity), Infinity);
        assert.equal(probe_hypot(-Infinity, Infinity), Infinity);
        assert.equal(probe_hypot(-Infinity, -Infinity), Infinity);
        assert.ok(Object.is(probe_hypot(-0.0, -0.0), 0.0));
        assert.ok(Object.is(probe_hypot(-0.0, 0.0), 0.0));
        assert.ok(Number.isFinite(probe_hypot(1e308, 1e308)));
        assert.equal(probe_hypot(3.0, 4.0), 5.0);
      } finally {
        fs.rmSync(tmpDir, { recursive: true, force: true });
      }
    } else if (process.env.PRISM_REQUIRE_WASM === "1") {
      throw new Error(`PRISM_REQUIRE_WASM=1 but WASM toolchain missing (${wasmCxx} / ${wasmLd})`);
    }
  }

  // Arena reset + freelist reuse check
  ex.prism_wasm_reset_arena();
  const a1 = ex.prism_alloc(128);
  ex.prism_free(a1);
  const a2 = ex.prism_alloc(128);
  assert.equal(a1, a2, "freelist must reuse freed same-size block");
  ex.prism_wasm_reset_arena();
  const a3 = ex.prism_alloc(128);
  assert.equal(a3, a1, "arena reset must rewind to __heap_base");
}

ex.prism_wasm_reset_arena();
console.log(`test_wasm_smoke: PASS (${wasmBytes.length} bytes, 0 imports, all oracle + extended exports verified in Node ${process.version})`);
