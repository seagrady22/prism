// Stage 4 0-import standalone WASM smoke test (Node v23.11.0).
// Parses raw UTF-8 Python source directly inside 0-import WASM -> defects + skeleton + seam!
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const wasmPath = path.resolve(process.argv[2] || "native/build/wasm/prism_native.wasm");
const bytes = fs.readFileSync(wasmPath);
const mod = new WebAssembly.Module(bytes);
const imports = WebAssembly.Module.imports(mod);
assert.equal(imports.length, 0, `Expected 0 WASM imports, got ${JSON.stringify(imports)}`);

const inst = new WebAssembly.Instance(mod, {});
const ex = inst.exports;
const mem = () => new Uint8Array(ex.memory.buffer);
const dv = () => new DataView(ex.memory.buffer);
const enc = new TextEncoder();
const dec = new TextDecoder();

// 1. ABI handshake includes HAS_STAGE4 (1 << 5)
const infoPtr = ex.prism_alloc(16);
dv().setUint32(infoPtr, 16, true);
assert.equal(ex.prism_abi_get_info(infoPtr), 0);
const flags = dv().getUint32(infoPtr + 8, true);
assert.ok(flags & (1 << 0), "HAS_WASM");
assert.ok(flags & (1 << 1), "NO_EXCEPTIONS");
assert.ok(flags & (1 << 2), "LIBC_ONLY");
assert.ok(flags & (1 << 3), "HAS_KERNELS");
assert.ok(flags & (1 << 4), "HAS_STAGE3");
assert.ok(flags & (1 << 5), "HAS_STAGE4");

function writeBytes(s) {
  const b = enc.encode(s);
  const p = ex.prism_alloc(Math.max(1, b.length));
  mem().set(b, p);
  return [p, b.length];
}

// wasm32 PrismRawPyFileIn: struct_size(u32)=4, flags(u32)=4, explicit_band_id(u32)=4, reserved(u32)=4, path(ptr,len)=8, src(ptr,len)=8 => 32 bytes
const FILE_SZ = 32;
const OUT_SZ = 24;
const fArr = ex.prism_alloc(FILE_SZ * 2);
mem().fill(0, fArr, fArr + FILE_SZ * 2);

const [p0, l0] = writeBytes("pkg/a.py");
const [s0, sl0] = writeBytes("import yaml\ndef f(x):\n    return yaml.load(x)\n");
const [p1, l1] = writeBytes("pkg/bad.py");
const [s1, sl1] = writeBytes("def (:\n");

const d = dv();
d.setUint32(fArr + 0, FILE_SZ, true);
d.setUint32(fArr + 4, 3, true); // DEFECTS | SKELETON
d.setUint32(fArr + 8, 0, true);
d.setUint32(fArr + 12, 0, true);
d.setUint32(fArr + 16, p0, true);
d.setUint32(fArr + 20, l0, true);
d.setUint32(fArr + 24, s0, true);
d.setUint32(fArr + 28, sl0, true);

d.setUint32(fArr + FILE_SZ + 0, FILE_SZ, true);
d.setUint32(fArr + FILE_SZ + 4, 3, true);
d.setUint32(fArr + FILE_SZ + 8, 0, true);
d.setUint32(fArr + FILE_SZ + 12, 0, true);
d.setUint32(fArr + FILE_SZ + 16, p1, true);
d.setUint32(fArr + FILE_SZ + 20, l1, true);
d.setUint32(fArr + FILE_SZ + 24, s1, true);
d.setUint32(fArr + FILE_SZ + 28, sl1, true);

// 2. Parse -> defect scan in 0-import WASM (per-file fallback for bad.py)
const statP = ex.prism_alloc(4);
const dout = ex.prism_alloc(OUT_SZ);
mem().fill(0, dout, dout + OUT_SZ);
dv().setUint32(dout, OUT_SZ, true);
assert.equal(ex.prism_scan_python_defects_raw_batch(fArr, 2, 20, dout, statP), 0);
assert.equal(mem()[statP], 0);
assert.equal(mem()[statP + 1], 1);
assert.equal(dv().getUint32(dout + 12, true), 1);
const itemsP = dv().getUint32(dout + 8, true);
const strBufP = dv().getUint32(dout + 16, true);
const scarOff = dv().getUint32(itemsP + 4, true);
const scarLen = dv().getUint32(itemsP + 8, true);
assert.equal(dec.decode(mem().subarray(strBufP + scarOff, strBufP + scarOff + scarLen)), "unsafe_yaml_load");
ex.prism_free_defect_batch(dout);

// 3. Parse -> skeleton extraction in 0-import WASM
const sout = ex.prism_alloc(OUT_SZ);
mem().fill(0, sout, sout + OUT_SZ);
dv().setUint32(sout, OUT_SZ, true);
assert.equal(ex.prism_extract_python_skeleton_raw(fArr, 1, sout), 0);
assert.equal(dv().getUint32(sout + 12, true), 2);
ex.prism_free_skel_batch(sout);

// 4. Parse -> Python import extraction in 0-import WASM
const iout = ex.prism_alloc(OUT_SZ);
mem().fill(0, iout, iout + OUT_SZ);
dv().setUint32(iout, OUT_SZ, true);
assert.equal(ex.prism_extract_py_imports_raw_batch(fArr, 2, iout, statP), 0);
assert.equal(mem()[statP], 0);
assert.equal(mem()[statP + 1], 1);
assert.equal(dv().getUint32(iout + 12, true), 1);
const iItemsP = dv().getUint32(iout + 8, true);
const iStrBufP = dv().getUint32(iout + 16, true);
const bOff = dv().getUint32(iItemsP + 4, true);
const bLen = dv().getUint32(iItemsP + 8, true);
assert.equal(dec.decode(mem().subarray(iStrBufP + bOff, iStrBufP + bOff + bLen)), "yaml");
ex.prism_free_py_import_batch(iout);

// 5. Fail-closed parse_py_to_tape on bad.py returns PRISM_ERR_UNSUPPORTED (8)
//    Note: wasm32 LLVM C ABI passes 2-word PrismBytes structs by indirect pointer.
function writePrismBytesStruct(p, l) {
  const sp = ex.prism_alloc(8);
  dv().setUint32(sp, p, true);
  dv().setUint32(sp + 4, l, true);
  return sp;
}
const pb0 = writePrismBytesStruct(p0, l0);
const sb0 = writePrismBytesStruct(s0, sl0);
const pb1 = writePrismBytesStruct(p1, l1);
const sb1 = writePrismBytesStruct(s1, sl1);
const outTP = ex.prism_alloc(4);
assert.equal(ex.prism_parse_py_to_tape(pb1, sb1, 1, 0, outTP), 8);
assert.equal(ex.prism_parse_py_to_tape(pb0, sb0, 3, 0, outTP), 0);
const owned = dv().getUint32(outTP, true);
assert.ok(owned !== 0);
assert.ok(ex.prism_owned_tape_view(owned) !== 0);
ex.prism_free_owned_tape(owned);

// 6. Stage 6 WASM exports smoke (fused parse-once + batch skel/defects/imports + na/pol/ds/eval)
{
  const writeFileRec = (arr, idx, pStr, sStr, flags) => {
    const [pp, pl] = writeBytes(pStr);
    const [sp, sl] = writeBytes(sStr);
    const base = arr + idx * FILE_SZ;
    const w = dv();
    w.setUint32(base + 0, FILE_SZ, true);
    w.setUint32(base + 4, flags, true);
    w.setUint32(base + 8, 0, true);
    w.setUint32(base + 12, 0, true);
    w.setUint32(base + 16, pp, true);
    w.setUint32(base + 20, pl, true);
    w.setUint32(base + 24, sp, true);
    w.setUint32(base + 28, sl, true);
  };
  const s6Files = ex.prism_alloc(FILE_SZ * 4);
  mem().fill(0, s6Files, s6Files + FILE_SZ * 4);
  writeFileRec(s6Files, 0, "pkg/db.py", "import os\ndef save(c):\n    insert_row(c)\n    update_row(c)\n", 1);
  writeFileRec(s6Files, 1, "pkg/pol.py", "BLOCKED_IPS = {'1.2.3.4'}\n", 1);
  writeFileRec(s6Files, 2, "data_pipeline/pii.py", "import re\nRX = re.compile(\"email\\\\b\")\nx = 'synthetic_data'\n", 1);
  writeFileRec(s6Files, 3, "evals/g.py", "def g(completion):\n    temperature = 0.5\n    exec(completion)\n    return completion.strip().lower() == 'Final Answer:'\n", 1);

  const batchOutP = ex.prism_alloc(4);
  dv().setUint32(batchOutP, 0, true);
  const st4 = ex.prism_alloc(4);
  assert.equal(ex.prism_parse_py_batch_fused(s6Files, 4, batchOutP, st4), 0);
  const batchP = dv().getUint32(batchOutP, true);
  assert.ok(batchP !== 0);
  for (let i = 0; i < 4; i++) assert.equal(mem()[st4 + i], 0);

  const idxMap = ex.prism_alloc(16);
  for (let i = 0; i < 4; i++) dv().setUint32(idxMap + i * 4, i, true);

  // Batch skeleton (incl. PRISM_SKEL_OPT_LLM_BAND = 1 << 1 -> reserved[0] in 1..12)
  const skArr = ex.prism_alloc(OUT_SZ * 4);
  mem().fill(0, skArr, skArr + OUT_SZ * 4);
  for (let i = 0; i < 4; i++) dv().setUint32(skArr + i * OUT_SZ, OUT_SZ, true);
  assert.equal(ex.prism_batch_extract_skeleton(batchP, 3, skArr, st4), 0);
  assert.equal(dv().getUint32(skArr + 12, true), 2);
  const skItemsP = dv().getUint32(skArr + 8, true);
  const r0_0 = mem()[skItemsP + 25]; // reserved[0] at offset 25 in 80-byte PrismSkelItem (8-byte double align)
  const r0_1 = mem()[skItemsP + 80 + 25];
  assert.ok(r0_0 >= 1 && r0_0 <= 12, `expected llm_band in 1..12, got ${r0_0}`);
  assert.ok(r0_1 >= 1 && r0_1 <= 12, `expected llm_band in 1..12, got ${r0_1}`);
  ex.prism_free_skel_batches(skArr, 4);

  // Batch defects
  const dfOut = ex.prism_alloc(OUT_SZ);
  mem().fill(0, dfOut, dfOut + OUT_SZ);
  dv().setUint32(dfOut, OUT_SZ, true);
  assert.equal(ex.prism_batch_scan_defects(batchP, 0, 20, dfOut, st4), 0);
  ex.prism_free_defect_batch(dfOut);

  // Batch imports
  const imOut = ex.prism_alloc(OUT_SZ);
  mem().fill(0, imOut, imOut + OUT_SZ);
  dv().setUint32(imOut, OUT_SZ, true);
  assert.equal(ex.prism_batch_extract_imports(batchP, imOut, st4), 0);
  assert.equal(dv().getUint32(imOut + 12, true), 2);
  ex.prism_free_py_import_batch(imOut);

  // Non-atomic batch (PrismNonAtomicEventIn=16B, PrismNonAtomicBatchOut=16B, Item=16B)
  const naEv = ex.prism_alloc(16);
  dv().setUint32(naEv + 0, 0, true);
  dv().setUint32(naEv + 4, 0, true);
  dv().setUint32(naEv + 8, 2, true);
  dv().setUint32(naEv + 12, 4, true);
  const naOut = ex.prism_alloc(16);
  mem().fill(0, naOut, naOut + 16);
  dv().setUint32(naOut, 16, true);
  assert.equal(ex.prism_scan_non_atomic_writes_batch(s6Files, 4, naEv, 1, naOut, st4), 0);
  assert.equal(dv().getUint32(naOut + 12, true), 1);
  const naItems = dv().getUint32(naOut + 8, true);
  assert.equal(dv().getUint32(naItems + 8, true), 2);
  ex.prism_free_non_atomic_batch(naOut);

  // Policy fused (PrismPolicyBatchOut=24B, Item=20B)
  const polOut = ex.prism_alloc(OUT_SZ);
  mem().fill(0, polOut, polOut + OUT_SZ);
  dv().setUint32(polOut, OUT_SZ, true);
  assert.equal(ex.prism_scan_policy_scars_fused(s6Files, 4, batchP, idxMap, polOut, st4), 0);
  assert.equal(dv().getUint32(polOut + 12, true), 1);
  const pItems = dv().getUint32(polOut + 8, true);
  const pStr = dv().getUint32(polOut + 16, true);
  const symOff = dv().getUint32(pItems + 12, true);
  const symLen = dv().getUint32(pItems + 16, true);
  assert.equal(dec.decode(mem().subarray(pStr + symOff, pStr + symOff + symLen)), "BLOCKED_IPS");
  ex.prism_free_policy_batch(polOut);

  // Dataset fused (PrismDatasetBatchOut=40B: count@28, has_pipeline_file@16, first_pipeline_file_idx@12)
  const DS_OUT_SZ = 40;
  const dsOut = ex.prism_alloc(DS_OUT_SZ);
  mem().fill(0, dsOut, dsOut + DS_OUT_SZ);
  dv().setUint32(dsOut, DS_OUT_SZ, true);
  assert.equal(ex.prism_scan_dataset_scars_fused(s6Files, 4, batchP, idxMap, dsOut, st4), 0);
  assert.equal(dv().getUint32(dsOut + 12, true), 2);
  assert.equal(dv().getUint32(dsOut + 16, true), 1);
  assert.equal(dv().getUint32(dsOut + 28, true), 3);
  ex.prism_free_dataset_batch(dsOut);

  // Eval fused (PrismEvalBatchOut=24B)
  const evOut = ex.prism_alloc(OUT_SZ);
  mem().fill(0, evOut, evOut + OUT_SZ);
  dv().setUint32(evOut, OUT_SZ, true);
  assert.equal(ex.prism_scan_eval_scars_fused(s6Files, 4, 3, batchP, idxMap, evOut, st4), 0);
  assert.equal(dv().getUint32(evOut + 12, true), 4);
  ex.prism_free_eval_batch(evOut);

  ex.prism_free_parsed_batch(batchP);
}

// Stage 8b review guard: 2MB invalid-UTF8 and 2MB single-comment inputs must not blow up WASM linear memory
{
  ex.prism_wasm_reset_arena();
  const basePages = ex.memory.buffer.byteLength / 65536;
  const SZ = 2 * 1024 * 1024;
  const pBad = ex.prism_alloc(SZ);
  mem().fill(0xFF, pBad, pBad + SZ);
  const [pPath, pPathLen] = writeBytes("bad2m.py");
  const pFin = ex.prism_alloc(32);
  dv().setUint32(pFin + 0, 32, true);
  dv().setUint32(pFin + 4, 2, true);
  dv().setUint32(pFin + 8, 0, true);
  dv().setUint32(pFin + 12, 0, true);
  dv().setUint32(pFin + 16, pPath, true);
  dv().setUint32(pFin + 20, pPathLen, true);
  dv().setUint32(pFin + 24, pBad, true);
  dv().setUint32(pFin + 28, SZ, true);
  const pOut = ex.prism_alloc(4);
  const pSt = ex.prism_alloc(4);
  const pagesAfterInput = ex.memory.buffer.byteLength / 65536;
  assert.equal(ex.prism_parse_py_batch_fused(pFin, 1, pOut, pSt), 0);
  assert.equal(mem()[pSt], 1);
  const pagesAfterInvalid = ex.memory.buffer.byteLength / 65536;
  // Batch copies 2MB src_buf (32 pages), plus tiny entry metadata; must NOT allocate 14.7MB (224 pages) of tokens!
  assert.ok(
    pagesAfterInvalid - pagesAfterInput <= 40,
    `WASM memory bloated on 2MB invalid UTF-8: +${pagesAfterInvalid - pagesAfterInput} pages`
  );
  const bpBad = dv().getUint32(pOut, true);
  if (bpBad) ex.prism_free_parsed_batch(bpBad);

  ex.prism_wasm_reset_arena();
  const pCmt = ex.prism_alloc(SZ);
  mem().fill(0x61, pCmt, pCmt + SZ);
  mem()[pCmt] = 0x23; // '#'
  const [pPath2, pPath2Len] = writeBytes("cmt2m.py");
  const pFin2 = ex.prism_alloc(32);
  dv().setUint32(pFin2 + 0, 32, true);
  dv().setUint32(pFin2 + 4, 2, true);
  dv().setUint32(pFin2 + 8, 0, true);
  dv().setUint32(pFin2 + 12, 0, true);
  dv().setUint32(pFin2 + 16, pPath2, true);
  dv().setUint32(pFin2 + 20, pPath2Len, true);
  dv().setUint32(pFin2 + 24, pCmt, true);
  dv().setUint32(pFin2 + 28, SZ, true);
  const pOut2 = ex.prism_alloc(4);
  const pSt2 = ex.prism_alloc(4);
  assert.equal(ex.prism_parse_py_batch_fused(pFin2, 1, pOut2, pSt2), 0);
  assert.equal(mem()[pSt2], 0);
  const pagesAfterCmt = ex.memory.buffer.byteLength / 65536;
  assert.ok(
    pagesAfterCmt <= basePages + 120,
    `WASM memory bloated on 2MB single-comment file: ${basePages} -> ${pagesAfterCmt} pages`
  );
  const bpCmt = dv().getUint32(pOut2, true);
  if (bpCmt) ex.prism_free_parsed_batch(bpCmt);
}

// 7. Stage 8c: Polyglot 0-import WASM batch skeletonizer (C++20, Rust, TS/JS, Go, Zig, Markdown + BOM fallback)
//    + 80-byte PrismSkelItem layout verification (container_end_line @60, llm_band @25) + 2MB memory guards
{
  ex.prism_wasm_reset_arena();
  // wasm32 PrismPolyFileIn: struct_size(4) + flags(4) + explicit_band_id(4) + lang_id(4) + path(ptr,len=8) + src(ptr,len=8) = 32 bytes
  const POLY_FILE_SZ = 32;
  const SKEL_ITEM_SZ = 80;
  const polyCases = [
    ["include/box.hpp", 0, "#pragma once\nnamespace ns {\nclass Box {\npublic:\n  int get() const { return x_; }\nprivate:\n  int x_;\n};\n}\n"],
    ["src/lib.rs", 0, "pub struct S { pub x: i32 }\nimpl S {\n  pub fn get(&self) -> i32 { self.x }\n}\n"],
    ["web/app.tsx", 0, "export class Greeter {\n  greet(n: string) { return `hi ${n}`; }\n}\nexport const run = () => 1;\n"],
    ["pkg/svc.go", 0, "package svc\nimport \"fmt\"\ntype Svc struct { N int }\nfunc (s *Svc) Run() { fmt.Println(s.N) }\n"],
    ["src/core.zig", 0, "pub const Vec = struct {\n  x: f32,\n  pub fn zero() Vec { return .{ .x = 0 }; }\n};\n"],
    ["docs/guide.md", 0, "# Intro\nHello.\n## Details\n```cpp\n# fake\n```\n"],
    ["include/bom.hpp", 1, "\uFEFFint bom() { return 1; }\n"],
  ];
  const N = polyCases.length;
  const pArr = ex.prism_alloc(POLY_FILE_SZ * N);
  mem().fill(0, pArr, pArr + POLY_FILE_SZ * N);
  for (let i = 0; i < N; ++i) {
    const [pStr, lid, sStr] = polyCases[i];
    const [pp, pl] = writeBytes(pStr);
    const [sp, sl] = writeBytes(sStr);
    const base = pArr + i * POLY_FILE_SZ;
    const w = dv();
    w.setUint32(base + 0, POLY_FILE_SZ, true);
    w.setUint32(base + 4, 0, true);
    w.setUint32(base + 8, 0, true);
    w.setUint32(base + 12, lid, true);
    w.setUint32(base + 16, pp, true);
    w.setUint32(base + 20, pl, true);
    w.setUint32(base + 24, sp, true);
    w.setUint32(base + 28, sl, true);
  }
  const pOuts = ex.prism_alloc(OUT_SZ * N);
  mem().fill(0, pOuts, pOuts + OUT_SZ * N);
  for (let i = 0; i < N; ++i) dv().setUint32(pOuts + i * OUT_SZ, OUT_SZ, true);
  const pSt = ex.prism_alloc(N);
  mem().fill(9, pSt, pSt + N);

  assert.equal(ex.prism_extract_poly_skeleton_raw_batch(pArr, N, 3, pOuts, pSt), 0);
  for (let i = 0; i < 6; ++i) {
    assert.equal(mem()[pSt + i], 0, `poly case ${i} unexpectedly failed`);
    const cnt = dv().getUint32(pOuts + i * OUT_SZ + 12, true);
    assert.ok(cnt > 0, `poly case ${i} returned 0 events`);
    const itemsP = dv().getUint32(pOuts + i * OUT_SZ + 8, true);
    const strP = dv().getUint32(pOuts + i * OUT_SZ + 16, true);
    let sawContainer = false;
    for (let k = 0; k < cnt; ++k) {
      const it = itemsP + k * SKEL_ITEM_SZ;
      const startLine = dv().getUint32(it + 0, true);
      const endLine = dv().getUint32(it + 4, true);
      const llmBand = mem()[it + 25];
      const eidOff = dv().getUint32(it + 28, true);
      const eidLen = dv().getUint32(it + 32, true);
      const containerEnd = dv().getUint32(it + 60, true);
      assert.ok(startLine >= 1 && endLine >= startLine, `poly case ${i} item ${k} invalid lines ${startLine}..${endLine}`);
      assert.ok(eidLen > 0, `poly case ${i} item ${k} empty event_id`);
      const eid = dec.decode(mem().subarray(strP + eidOff, strP + eidOff + eidLen));
      assert.ok(eid.startsWith(polyCases[i][0]), `poly case ${i} item ${k} unexpected eid=${eid}`);
      assert.ok(llmBand >= 1 && llmBand <= 12, `poly case ${i} item ${k} invalid llm_band=${llmBand}`);
      if (containerEnd > endLine) sawContainer = true;
    }
    if (i === 0 || i === 1 || i === 4) {
      assert.ok(sawContainer, `poly case ${i} missing container_end_line > end_line`);
    }
  }
  assert.equal(mem()[pSt + 6], 1, "BOM file must fail closed");
  assert.equal(dv().getUint32(pOuts + 6 * OUT_SZ + 12, true), 0);
  ex.prism_free_skel_batches(pOuts, N);

  // 2MB invalid UTF-8 zero-bloat & 2MB giant C++ comment WASM memory guards
  ex.prism_wasm_reset_arena();
  const basePages = ex.memory.buffer.byteLength / 65536;
  const SZ = 2 * 1024 * 1024;
  const pBad = ex.prism_alloc(SZ);
  mem().fill(0xFF, pBad, pBad + SZ);
  const [bp, bpl] = writeBytes("bad2m.hpp");
  const pFin = ex.prism_alloc(POLY_FILE_SZ);
  dv().setUint32(pFin + 0, POLY_FILE_SZ, true);
  dv().setUint32(pFin + 4, 0, true);
  dv().setUint32(pFin + 8, 0, true);
  dv().setUint32(pFin + 12, 1, true);
  dv().setUint32(pFin + 16, bp, true);
  dv().setUint32(pFin + 20, bpl, true);
  dv().setUint32(pFin + 24, pBad, true);
  dv().setUint32(pFin + 28, SZ, true);
  const pOut1 = ex.prism_alloc(OUT_SZ);
  mem().fill(0, pOut1, pOut1 + OUT_SZ);
  dv().setUint32(pOut1, OUT_SZ, true);
  const pagesBeforeBad = ex.memory.buffer.byteLength / 65536;
  assert.equal(ex.prism_extract_poly_skeleton_raw(pFin, 3, pOut1), 8); // PRISM_ERR_UNSUPPORTED
  const pagesAfterBad = ex.memory.buffer.byteLength / 65536;
  assert.equal(pagesAfterBad, pagesBeforeBad, `WASM grew on 2MB invalid UTF-8 poly input: ${pagesBeforeBad} -> ${pagesAfterBad}`);

  ex.prism_wasm_reset_arena();
  const pCmt = ex.prism_alloc(SZ);
  mem().fill(0x61, pCmt, pCmt + SZ);
  mem()[pCmt] = 0x2F; mem()[pCmt + 1] = 0x2A;
  mem()[pCmt + SZ - 2] = 0x2A; mem()[pCmt + SZ - 1] = 0x2F;
  const [cp, cpl] = writeBytes("cmt2m.hpp");
  const pFin2 = ex.prism_alloc(POLY_FILE_SZ);
  dv().setUint32(pFin2 + 0, POLY_FILE_SZ, true);
  dv().setUint32(pFin2 + 4, 0, true);
  dv().setUint32(pFin2 + 8, 0, true);
  dv().setUint32(pFin2 + 12, 1, true);
  dv().setUint32(pFin2 + 16, cp, true);
  dv().setUint32(pFin2 + 20, cpl, true);
  dv().setUint32(pFin2 + 24, pCmt, true);
  dv().setUint32(pFin2 + 28, SZ, true);
  const pOut2 = ex.prism_alloc(OUT_SZ);
  mem().fill(0, pOut2, pOut2 + OUT_SZ);
  dv().setUint32(pOut2, OUT_SZ, true);
  assert.equal(ex.prism_extract_poly_skeleton_raw(pFin2, 2, pOut2), 0);
  const pagesAfterCmt = ex.memory.buffer.byteLength / 65536;
  assert.ok(
    pagesAfterCmt <= basePages + 48,
    `WASM memory bloated on 2MB giant C++ comment: ${basePages} -> ${pagesAfterCmt} pages`
  );
  ex.prism_free_skel_batch(pOut2);
}

// --- Stage 8d: Polyglot graph import & reference batch extractor on wasm32 ---
{
  assert.equal(typeof ex.prism_extract_graph_imports_batch, "function");
  assert.equal(typeof ex.prism_free_graph_import_batch, "function");

  ex.prism_wasm_reset_arena();
  // wasm32 layouts:
  // PrismGraphFileIn: struct_size(0), lang_id(4), flags(8), reserved(12), path(16:8B), src(24:8B) = 32B
  // PrismGraphImportItem: file_index(0), kind(4), res[3](5), str_off(8), str_len(12) = 16B
  // PrismGraphImportBatchOut: struct_size(0), reserved(4), items(8), count(12), str_buf(16), str_len(20) = 24B
  const GFILE_SZ = 32;
  const GITEM_SZ = 16;
  const GOUT_SZ = 24;
  const gCases = [
    ["a.tsx", "import x from './rt';\nimport type { FooType } from './tp';\nconst y = FooType + CallSym;\n", 0, 12], // JS_SPLIT|SYM_WORDS
    ["b.cc", "#include \"core.h\"\n#include <vector>\n", 0, 0],
    ["c.rs", "pub mod net;\nuse crate::net::Sock;\n", 0, 0],
    ["d.swift", "@MainActor\npublic final class MyStore {\n  let x = MyStore()\n  // FakeType\n}\n", 0, 3], // SWIFT_DECLS|SWIFT_REFS
    ["e.go", "package p\nimport \"bad\\\nimport \"fmt\"\nimport (\n  123 /* ) */\n  _ `raw/p`\n)\nfunc main() {}\n", 0, 0],
    [".ts", "import x from './hidden_dotfile';\n", 0, 0], // dotfile AUTO must classify as GENERIC (0 items)
  ];
  const GN = gCases.length + 1; // +1 invalid UTF-8
  const pGFiles = ex.prism_alloc(GN * GFILE_SZ);
  for (let i = 0; i < gCases.length; i++) {
    const [p, s, lid, fl] = gCases[i];
    const [pp, pl] = writeBytes(p);
    const [sp, sl] = writeBytes(s);
    const base = pGFiles + i * GFILE_SZ;
    dv().setUint32(base + 0, GFILE_SZ, true);
    dv().setUint32(base + 4, lid, true);
    dv().setUint32(base + 8, fl, true);
    dv().setUint32(base + 12, 0, true);
    dv().setUint32(base + 16, pp, true);
    dv().setUint32(base + 20, pl, true);
    dv().setUint32(base + 24, sp, true);
    dv().setUint32(base + 28, sl, true);
  }
  // File 6: invalid UTF-8
  const [bp, bpl] = writeBytes("bad.js");
  const pBadSrc = ex.prism_alloc(4);
  mem().set([0xFF, 0xFE, 0xFD, 0xFC], pBadSrc);
  {
    const base = pGFiles + 6 * GFILE_SZ;
    dv().setUint32(base + 0, GFILE_SZ, true);
    dv().setUint32(base + 4, 1, true);
    dv().setUint32(base + 8, 0, true);
    dv().setUint32(base + 12, 0, true);
    dv().setUint32(base + 16, bp, true);
    dv().setUint32(base + 20, bpl, true);
    dv().setUint32(base + 24, pBadSrc, true);
    dv().setUint32(base + 28, 4, true);
  }
  const pGOut = ex.prism_alloc(GOUT_SZ);
  mem().fill(0, pGOut, pGOut + GOUT_SZ);
  dv().setUint32(pGOut + 0, GOUT_SZ, true);
  const pGSt = ex.prism_alloc(GN);
  assert.equal(ex.prism_extract_graph_imports_batch(pGFiles, GN, pGOut, pGSt), 0);
  for (let i = 0; i < 6; i++) assert.equal(mem()[pGSt + i], 0, `graph case ${i} failed`);
  assert.equal(mem()[pGSt + 6], 1, "invalid UTF-8 graph file must fail closed");
  const gItemsPtr = dv().getUint32(pGOut + 8, true);
  const gCount = dv().getUint32(pGOut + 12, true);
  const gStrPtr = dv().getUint32(pGOut + 16, true);
  const gStrLen = dv().getUint32(pGOut + 20, true);
  assert.ok(gCount >= 10 && gStrLen > 0);
  const dec8d = new TextDecoder();
  const seen = [];
  const jsSrcBytes = new TextEncoder().encode(gCases[0][1]);
  let jsTypeSpanCount = 0;
  for (let k = 0; k < gCount; k++) {
    const it = gItemsPtr + k * GITEM_SZ;
    const fidx = dv().getUint32(it + 0, true);
    const kind = mem()[it + 4];
    const off = dv().getUint32(it + 8, true);
    const len = dv().getUint32(it + 12, true);
    assert.ok(fidx < 5, `fallback file leaked item fidx=${fidx}`);
    if (kind === 4) { // JS_TYPE_SPAN
      assert.equal(fidx, 0, `unexpected type span file ${fidx}`);
      assert.ok(off <= jsSrcBytes.length && len <= jsSrcBytes.length - off, `span OOB: ${off}+${len} > ${jsSrcBytes.length}`);
      const spanTxt = dec8d.decode(jsSrcBytes.subarray(off, off + len));
      assert.equal(spanTxt, "\nimport type { FooType } from './tp'");
      jsTypeSpanCount++;
      seen.push(`${fidx}:SPAN:${off}:${len}`);
    } else {
      assert.ok(off <= gStrLen && len <= gStrLen - off, `str OOB: ${off}+${len} > ${gStrLen}`);
      const s = dec8d.decode(mem().subarray(gStrPtr + off, gStrPtr + off + len));
      seen.push(`${fidx}:${kind}:${s}`);
    }
  }
  assert.equal(jsTypeSpanCount, 1, `expected 1 JS type span, got ${jsTypeSpanCount}`);
  assert.ok(seen.includes("0:1:./rt"), `missing JS runtime spec: ${seen}`);
  assert.ok(seen.includes("0:2:./tp"), `missing JS type spec: ${seen}`);
  assert.ok(seen.includes("0:3:FooType"), `missing JS type sym: ${seen}`);
  assert.ok(seen.includes("0:11:CallSym"), `missing JS sym word: ${seen}`);
  assert.ok(!seen.includes("0:11:FooType"), `type sym leaked into sym words: ${seen}`);
  assert.ok(seen.includes("1:5:core.h"), `missing C++ include: ${seen}`);
  assert.ok(seen.includes("1:12:vector"), `missing C++ angle include: ${seen}`);
  assert.ok(seen.includes("2:6:net"), `missing Rust mod: ${seen}`);
  assert.ok(seen.includes("2:7:net"), `missing Rust use: ${seen}`);
  assert.ok(seen.includes("3:8:MyStore"), `missing Swift decl: ${seen}`);
  assert.ok(seen.includes("3:9:MyStore"), `missing Swift ref: ${seen}`);
  assert.ok(!seen.includes("3:9:FakeType"), `commented Swift type leaked: ${seen}`);
  assert.deepEqual(
    seen.filter((s) => s.startsWith("4:")),
    ["4:10:fmt", "4:10:raw/p"],
    `unexpected Go imports: ${seen}`
  );
  ex.prism_free_graph_import_batch(pGOut);
  assert.equal(dv().getUint32(pGOut + 8, true), 0);

  // 2MB invalid-UTF-8 zero-growth & 2MB C++ comment bounded-memory WASM guards
  ex.prism_wasm_reset_arena();
  const SZ = 2 * 1024 * 1024;
  const pBad2M = ex.prism_alloc(SZ);
  mem().fill(0xFF, pBad2M, pBad2M + SZ);
  const [bp2, bp2l] = writeBytes("bad2m.ts");
  const pGF1 = ex.prism_alloc(GFILE_SZ);
  dv().setUint32(pGF1 + 0, GFILE_SZ, true);
  dv().setUint32(pGF1 + 4, 1, true);
  dv().setUint32(pGF1 + 8, 12, true);
  dv().setUint32(pGF1 + 12, 0, true);
  dv().setUint32(pGF1 + 16, bp2, true);
  dv().setUint32(pGF1 + 20, bp2l, true);
  dv().setUint32(pGF1 + 24, pBad2M, true);
  dv().setUint32(pGF1 + 28, SZ, true);
  const pGO1 = ex.prism_alloc(GOUT_SZ);
  mem().fill(0, pGO1, pGO1 + GOUT_SZ);
  dv().setUint32(pGO1, GOUT_SZ, true);
  const pGS1 = ex.prism_alloc(1);
  const pg0 = ex.memory.buffer.byteLength / 65536;
  assert.equal(ex.prism_extract_graph_imports_batch(pGF1, 1, pGO1, pGS1), 0);
  assert.equal(mem()[pGS1], 1);
  assert.equal(ex.memory.buffer.byteLength / 65536, pg0, "WASM grew on 2MB invalid UTF-8 graph input");

  ex.prism_wasm_reset_arena();
  const pCmt2M = ex.prism_alloc(SZ);
  mem().fill(0x61, pCmt2M, pCmt2M + SZ);
  mem()[pCmt2M] = 0x2F; mem()[pCmt2M + 1] = 0x2A;
  mem()[pCmt2M + SZ - 2] = 0x2A; mem()[pCmt2M + SZ - 1] = 0x2F;
  const [cp2, cp2l] = writeBytes("cmt2m.cpp");
  const pGF2 = ex.prism_alloc(GFILE_SZ);
  dv().setUint32(pGF2 + 0, GFILE_SZ, true);
  dv().setUint32(pGF2 + 4, 2, true);
  dv().setUint32(pGF2 + 8, 0, true);
  dv().setUint32(pGF2 + 12, 0, true);
  dv().setUint32(pGF2 + 16, cp2, true);
  dv().setUint32(pGF2 + 20, cp2l, true);
  dv().setUint32(pGF2 + 24, pCmt2M, true);
  dv().setUint32(pGF2 + 28, SZ, true);
  const pGO2 = ex.prism_alloc(GOUT_SZ);
  mem().fill(0, pGO2, pGO2 + GOUT_SZ);
  dv().setUint32(pGO2, GOUT_SZ, true);
  const pGS2 = ex.prism_alloc(1);
  const pg1 = ex.memory.buffer.byteLength / 65536;
  assert.equal(ex.prism_extract_graph_imports_batch(pGF2, 1, pGO2, pGS2), 0);
  assert.equal(mem()[pGS2], 0);
  assert.equal(ex.memory.buffer.byteLength / 65536, pg1, "WASM grew on 2MB C++ comment graph input");
}

ex.prism_wasm_reset_arena();
console.log(`test_stage4_wasm: ALL PASSED (${bytes.length} bytes, 0 imports)`);
