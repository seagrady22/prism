// Stage 3 0-import standalone WASM smoke test (Node v23.11.0).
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

// 1. ABI handshake includes HAS_WASM | HAS_KERNELS | HAS_STAGE3 | LIBC_ONLY | NO_EXCEPTIONS
const infoPtr = ex.prism_alloc(16);
dv().setUint32(infoPtr, 16, true);
assert.equal(ex.prism_abi_get_info(infoPtr), 0);
const flags = dv().getUint32(infoPtr + 8, true);
assert.equal(dv().getUint32(infoPtr + 4, true), 1);
assert.ok(flags & (1 << 0), "HAS_WASM");
assert.ok(flags & (1 << 1), "NO_EXCEPTIONS");
assert.ok(flags & (1 << 2), "LIBC_ONLY");
assert.ok(flags & (1 << 3), "HAS_KERNELS");
assert.ok(flags & (1 << 4), "HAS_STAGE3");

function writeBytes(str) {
  const b = enc.encode(str);
  const p = ex.prism_alloc(Math.max(1, b.length));
  mem().set(b, p);
  return [p, b.length];
}
function writeU32(arr) {
  const p = ex.prism_alloc(Math.max(4, arr.length * 4));
  const d = dv();
  arr.forEach((v, i) => d.setUint32(p + i * 4, v, true));
  return p;
}
function writeU16(arr) {
  const p = ex.prism_alloc(Math.max(2, arr.length * 2));
  const d = dv();
  arr.forEach((v, i) => d.setUint16(p + i * 2, v, true));
  return p;
}
function writeU8(arr) {
  const p = ex.prism_alloc(Math.max(1, arr.length));
  mem().set(arr, p);
  return p;
}

// Build minimal wasm32 PrismAstTape for `raise\n` (sizeof(PrismAstTape) on wasm32 = 124 bytes)
// Struct layout (32-bit ptr & size_t):
// 0:struct_size(u32) 4:flags(u32) 8:root_node(u32) 12:explicit_band_id(u32)
// 16:node_count 20:kinds 24:node_flags 28:lineno 32:end_lineno 36:name_str 40:aux_str
// 44:extra_u32 48:first_child 52:child_count 56:edge_count 60:edge_nodes 64:edge_roles
// 68:str_count 72:str_offsets 76:str_bytes 80:str_bytes_len 84:meta_count 88:meta
// 92:path(ptr,len) 100:src(ptr,len) 108:code_no_comments(ptr,len) 116:noqa_ptr 120:noqa_count
const TAPE_SZ = 124;
const tape = ex.prism_alloc(TAPE_SZ);
mem().fill(0, tape, tape + TAPE_SZ);
const [pathP, pathL] = writeBytes("pkg/bare.py");
const [srcP, srcL] = writeBytes("raise\n");
const kindsP = writeU8([1, 17]); // MODULE, RAISE
const nfP = writeU16([0, 0]);
const lnP = writeU32([1, 1]);
const elnP = writeU32([1, 1]);
const nsP = writeU32([0xffffffff, 0xffffffff]);
const asP = writeU32([0xffffffff, 0xffffffff]);
const exP = writeU32([0, 0]);
const fcP = writeU32([0, 1]);
const ccP = writeU32([1, 0]);
const enP = writeU32([1]);
const erP = writeU8([1]); // ROLE_BODY
const soP = writeU32([0]);

const d = dv();
d.setUint32(tape + 0, TAPE_SZ, true);
d.setUint32(tape + 8, 0, true);
d.setUint32(tape + 16, 2, true);
d.setUint32(tape + 20, kindsP, true);
d.setUint32(tape + 24, nfP, true);
d.setUint32(tape + 28, lnP, true);
d.setUint32(tape + 32, elnP, true);
d.setUint32(tape + 36, nsP, true);
d.setUint32(tape + 40, asP, true);
d.setUint32(tape + 44, exP, true);
d.setUint32(tape + 48, fcP, true);
d.setUint32(tape + 52, ccP, true);
d.setUint32(tape + 56, 1, true);
d.setUint32(tape + 60, enP, true);
d.setUint32(tape + 64, erP, true);
d.setUint32(tape + 72, soP, true);
d.setUint32(tape + 92, pathP, true);
d.setUint32(tape + 96, pathL, true);
d.setUint32(tape + 100, srcP, true);
d.setUint32(tape + 104, srcL, true);

// 2. Defect scan inside 0-import WASM
const OUT_SZ = 24; // u32 struct_size, u32 reserved, ptr items, size_t count, ptr str_buf, size_t str_len
const dout = ex.prism_alloc(OUT_SZ);
mem().fill(0, dout, dout + OUT_SZ);
dv().setUint32(dout, OUT_SZ, true);
assert.equal(ex.prism_scan_python_defects_tape(tape, dout), 0);
const dCount = dv().getUint32(dout + 12, true);
assert.equal(dCount, 1);
const itemsP = dv().getUint32(dout + 8, true);
const strBufP = dv().getUint32(dout + 16, true);
const scarOff = dv().getUint32(itemsP + 4, true);
const scarLen = dv().getUint32(itemsP + 8, true);
assert.equal(dec.decode(mem().subarray(strBufP + scarOff, strBufP + scarOff + scarLen)), "bare_raise_outside_except");
ex.prism_free_defect_batch(dout);

// 3. Skeleton extraction inside 0-import WASM
const sout = ex.prism_alloc(OUT_SZ);
mem().fill(0, sout, sout + OUT_SZ);
dv().setUint32(sout, OUT_SZ, true);
assert.equal(ex.prism_extract_python_skeleton_tape(tape, 1, sout), 0);
assert.equal(dv().getUint32(sout + 12, true), 1);
ex.prism_free_skel_batch(sout);

// 4. Seam edge empty batch inside 0-import WASM
const eout = ex.prism_alloc(OUT_SZ);
mem().fill(0, eout, eout + OUT_SZ);
dv().setUint32(eout, OUT_SZ, true);
assert.equal(ex.prism_extract_ast_seam_edges_tape(tape, 1, 0, 0, 0, 0, eout), 0);
ex.prism_free_seam_batch(eout);

ex.prism_wasm_reset_arena();
console.log(`test_ast_tape_wasm: ALL PASSED (${bytes.length} bytes, 0 imports)`);
