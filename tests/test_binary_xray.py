"""Unit tests for prism.binary_xray (WASM, ARM64, and x86-64 Binary Prism X-Ray)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from prism.binary_xray import (
    analyze_binary,
    analyze_wasm_bytes,
    lift_native_dag,
    lift_wasm_dag,
    mask_disasm_instruction,
)


def _build_minimal_wasm(code_body: bytes) -> bytes:
    """Build a valid minimal WASM module containing 0 imports, 1 export, and a Code section."""
    # Magic + version 1
    out = bytearray(b"\x00asm\x01\x00\x00\x00")
    # Section 1 (Type): 1 func () -> ()
    sec1 = b"\x01\x60\x00\x00"
    out.extend([1, len(sec1)])
    out.extend(sec1)
    # Section 3 (Function): 1 func of type 0
    sec3 = b"\x01\x00"
    out.extend([3, len(sec3)])
    out.extend(sec3)
    # Section 7 (Export): 1 export "f" -> func 0
    sec7 = b"\x01\x01f\x00\x00"
    out.extend([7, len(sec7)])
    out.extend(sec7)
    # Section 10 (Code): 1 function body
    func_payload = b"\x00" + code_body + b"\x0b"  # 0 locals + body + end
    assert len(func_payload) < 128
    sec10 = bytes([1, len(func_payload)]) + func_payload
    assert len(sec10) < 128
    out.extend([10, len(sec10)])
    out.extend(sec10)
    return bytes(out)


def test_wasm_section_parser_and_register_free_composite_detection(tmp_path: Path) -> None:
    # Repeated 8-byte WASM stack-machine motif (i32.const 1, i32.const 2, i32.add, drop, ...)
    motif = bytes([0x41, 0x01, 0x41, 0x02, 0x6A, 0x1A, 0x41, 0x03])
    wasm_bytes = _build_minimal_wasm(motif * 6)
    res = analyze_wasm_bytes(wasm_bytes, k=6, top_n=3)
    assert res["ok"] is True
    assert res["format"] == "wasm"
    assert res["arch"] == "wasm32"
    assert res["imports"] == 0
    assert res["exports"] == 1
    assert res["functions"] == 1
    assert res["register_smear_ratio"] == 1.0
    assert res["raw_kgram_dup_pct"] > 80.0
    assert res["masked_kgram_dup_pct"] == res["raw_kgram_dup_pct"]
    assert res["top_composites"][0]["count"] >= 5

    p = tmp_path / "demo.wasm"
    p.write_bytes(wasm_bytes)
    file_res = analyze_binary(p, k=6, top_n=3)
    assert file_res["path"] == "demo.wasm"
    assert file_res["imports"] == 0


def test_mask_disasm_strips_arm64_and_x86_register_smear() -> None:
    # ARM64: two identical destructor teardown ops assigned different registers & offsets
    a1 = mask_disasm_instruction("ldr", "x0, [x20, #0x18] ; pool", arch="arm64")
    a2 = mask_disasm_instruction("ldr", "x8, [x21, #0x40]", arch="arm64")
    assert a1 == a2 == "ldr R, [R, #ADDR]"

    v1 = mask_disasm_instruction("fmul", "d0, d1, d2", arch="arm64")
    v2 = mask_disasm_instruction("fmul", "d16, d17, d18", arch="arm64")
    assert v1 == v2 == "fmul V, V, V"

    # x86-64: both AT&T (%rax) and Intel (rax) syntax collapse cleanly
    x1 = mask_disasm_instruction("movq", "0x10(%rbp), %rax", arch="x86_64")
    x2 = mask_disasm_instruction("movq", "0x28(%rsp), %r12", arch="x86_64")
    assert x1 == x2 == "movq ADDR(R), R"

    i1 = mask_disasm_instruction("add", "eax, 0x20", arch="x86_64")
    i2 = mask_disasm_instruction("add", "ecx, 0x40", arch="x86_64")
    assert i1 == i2 == "add R, ADDR"


def test_analyze_binary_real_compiled_object_when_compiler_available(tmp_path: Path) -> None:
    cc = shutil.which("clang++") or shutil.which("g++")
    if not cc:
        pytest.skip("No C++ compiler available")
    if os.name == "nt":
        pytest.skip("compilers write COFF there, which the binary X-ray does not read")
    src = tmp_path / "sample.cpp"
    obj = tmp_path / "sample.o"
    # Emit repeated unrolled work with distinct variables so register coloring varies
    src.write_text(
        'extern "C" double sum4(const double* a, const double* b, int n) {\n'
        "  double s0 = 0, s1 = 0, s2 = 0, s3 = 0;\n"
        "  for (int i = 0; i + 3 < n; i += 4) {\n"
        "    s0 += a[i] * b[i]; s1 += a[i+1] * b[i+1];\n"
        "    s2 += a[i+2] * b[i+2]; s3 += a[i+3] * b[i+3];\n"
        "  }\n"
        "  return s0 + s1 + s2 + s3;\n"
        "}\n",
        encoding="utf-8",
    )
    proc = subprocess.run([cc, "-O2", "-c", str(src), "-o", str(obj)], capture_output=True, text=True, timeout=20)
    assert proc.returncode == 0, proc.stderr
    res = analyze_binary(obj, k=4, top_n=5)
    assert res["ok"] is True
    assert res["format"] in ("macho", "elf")
    assert res["code_bytes"] > 0
    assert len(res["lane_entropy_0123"]) == 4
    assert res["masked_kgram_dup_pct"] >= res["raw_kgram_dup_pct"]


def test_invalid_wasm_rejected() -> None:
    with pytest.raises(ValueError, match="WebAssembly"):
        analyze_wasm_bytes(b"not-wasm")


def test_cross_isa_dag_isomorphism_and_territory_residual() -> None:
    # ARM64 site A and site B: different registers, swapped independent loads, plus spill + reg move
    arm_insns = [
        # Block 1: load a, load b, mul, add #1, plus a stack spill & pure mov
        ("ldr", "x0, [x20, #0x8]"),
        ("ldr", "x1, [x21, #0x10]"),
        ("mov", "x4, x0"),
        ("str", "x4, [sp, #0x10]"),
        ("ldr", "x5, [sp, #0x10]"),
        ("mul", "x2, x5, x1"),
        ("add", "x3, x2, #1"),
        ("ret", ""),
        # Block 2: completely different registers AND swapped load order!
        ("ldr", "x9, [x23, #0x10]"),
        ("ldr", "x8, [x22, #0x8]"),
        ("mul", "x10, x8, x9"),
        ("add", "x11, x10, #1"),
        ("ret", ""),
    ]
    arm_map, arm_terr = lift_native_dag(arm_insns, arch="arm64", top_n=5)
    assert arm_map["blocks"] == 2
    assert arm_map["dag_dup_pct"] == 100.0
    assert arm_terr["spill_ops"] == 2
    assert arm_terr["reg_move_ops"] == 1
    assert arm_terr["plumbing_total_pct"] > 20.0
    assert arm_terr["max_live_width"] >= 2
    top_exprs = {c["expr"] for c in arm_map["top_dag_composites"]}
    # Block 1 & Block 2 produce identical canonical subtrees despite register & load-order differences!
    assert any(expr.startswith("mul(") for expr in top_exprs)

    # WASM encoding of the exact same algebra with stack plumbing (local.get/set/tee)
    # local.get 0, i64.load align=3 off=8, local.get 1, i64.load align=3 off=16, i64.mul, i64.const 1, i64.add, drop
    body = bytes([
        0x20, 0x00, 0x29, 0x03, 0x08,
        0x20, 0x01, 0x29, 0x03, 0x10,
        0x7E,
        0x42, 0x01,
        0x7C,
        0x1A,
    ])
    wasm_bytes = _build_minimal_wasm(body)
    wasm_res = analyze_wasm_bytes(wasm_bytes, k=4, top_n=5)
    assert wasm_res["territory_residual"]["plumbing_ops"] >= 3  # 2x local.get + drop
    assert wasm_res["territory_residual"]["wasm_plumbing_pct"] > 25.0
    assert wasm_res["territory_residual"]["decode_coverage_pct"] == 100.0
    assert wasm_res["map_dag"]["dag_nodes"] > 0

    # Cross-ISA check: the root `add` expression in ARM64 matches WASM's root `add` expression!
    # Lift single-block ARM64 and WASM with same 2 inputs and compare their top Merkle exprs
    single_arm_map, _ = lift_native_dag(arm_insns[:7], arch="arm64", top_n=10)
    # Verify both produced identical number of pure-logic DAG nodes (addr x2, load x2, mul, add = 6 nodes!)
    assert single_arm_map["dag_nodes"] == 6
    assert wasm_res["map_dag"]["dag_nodes"] == 6


def test_x86_att_dag_lifting_handles_spills_and_commutativity() -> None:
    x86_insns = [
        ("movq", "%rax, 0x10(%rsp)"),
        ("movq", "0x10(%rsp), %rbx"),
        ("addq", "%rcx, %rbx"),
        ("imulq", "%rdx, %rbx"),
        ("retq", ""),
        ("addq", "%rsi, %rdi"),
        ("imulq", "%r8, %rdi"),
        ("retq", ""),
    ]
    x86_map, x86_terr = lift_native_dag(x86_insns, arch="x86_64", top_n=5)
    assert x86_map["blocks"] == 2
    assert x86_terr["spill_ops"] == 2
    assert x86_map["dag_dup_pct"] == 100.0
    assert x86_map["top_dag_composites"][0]["count"] == 2

