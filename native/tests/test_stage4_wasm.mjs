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

ex.prism_wasm_reset_arena();
console.log(`test_stage4_wasm: ALL PASSED (${bytes.length} bytes, 0 imports)`);
