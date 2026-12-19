"""Unit tests for the Prism 3-Space C++ -> ASM -> Binary case study (`lab.cpp_study`)."""
from __future__ import annotations

import os
import random
import shutil
import tempfile
from pathlib import Path

import pytest

from lab.cpp_study import (
    CPP_PAIRS,
    analyze_cpp_snippet,
    arm64_period4_peak,
    binary_byte_octave_spectrum,
    clean_assembly,
    format_report,
    shannon_entropy,
)


def test_binary_byte_spectrum_null_and_period4_arm64_crystal():
    # Synthetic fixed-4-byte instruction stream: distinct byte distributions per lane (mod 4)
    rng = random.Random(17)
    raw = bytearray()
    for _ in range(128):
        raw.extend([
            rng.choice([0xFD, 0xE0, 0x00, 0x08]),  # lane 0 (dest reg)
            rng.choice([0x03, 0x07, 0x40, 0x80]),  # lane 1 (src reg)
            rng.choice([0x00, 0x01, 0x02, 0x04]),  # lane 2 (imm/shift)
            rng.choice([0x91, 0xF9, 0xA9, 0xD1]),  # lane 3 (ARM64 opcode top byte)
        ])
    crystal = bytes(raw)
    shuf_list = list(crystal)
    random.Random(99).shuffle(shuf_list)
    shuffled = bytes(shuf_list)

    p4_crystal = arm64_period4_peak(crystal)
    p4_shuf = arm64_period4_peak(shuffled)
    assert p4_crystal > 15.0
    assert p4_shuf < 4.0

    oct_shuf = binary_byte_octave_spectrum(shuffled)
    vals = [v for v in oct_shuf.values() if v is not None]
    assert vals and 0.70 <= (sum(vals) / len(vals)) <= 1.30
    assert shannon_entropy(list(crystal)) > 3.0


def test_clean_assembly_strips_metadata_and_keeps_instructions():
    sample = "\n".join([
        "\t.section\t__TEXT,__text",
        "\t.globl\t_foo",
        "_foo:",
        "\t.cfi_startproc",
        "\tmov\tw8, #1000 ; scale factor",
        "\tmadd\tw0, w0, w8, w1 // fused multiply-add",
        "\tret",
        "\t.cfi_endproc",
    ])
    cleaned = clean_assembly(sample)
    assert cleaned == ["mov\tw8, #1000", "madd\tw0, w0, w8, w1", "ret"]


@pytest.mark.skipif(
    os.name == "nt" or not (shutil.which("clang++") and shutil.which("objdump")),
    reason="requires local clang++ and objdump, and an ELF or Mach-O object file",
)
def test_live_compile_ub_erasure_and_variant_collapse():
    by_id = {p["id"]: p for p in CPP_PAIRS}
    cc = shutil.which("clang++")
    assert cc is not None
    with tempfile.TemporaryDirectory(prefix="prism_cpp_test_") as td:
        tp = Path(td)
        # Pair 8: UB-based signed overflow check collapses to zero branches at -O2,
        # whereas explicit __builtin_*_overflow preserves runtime guards in ASM & Binary.
        ub_old = analyze_cpp_snippet("08_overflow_ub", "UB", "old", by_id["08_overflow_ub"]["old_cpp"], "O2", cc, tp)
        ub_new = analyze_cpp_snippet("08_overflow_ub", "UB", "new", by_id["08_overflow_ub"]["new_cpp"], "O2", cc, tp)
        assert ub_old.asm_branches == 0
        assert ub_new.asm_branches >= 1
        assert ub_new.text_bytes > ub_old.text_bytes

        # Pair 1: std::variant compresses drastically from -O0 to -O2 and beats virtual+dynamic_cast at -O2
        d_new_o0 = analyze_cpp_snippet("01_dispatch", "Disp", "new", by_id["01_dispatch"]["new_cpp"], "O0", cc, tp)
        d_new_o2 = analyze_cpp_snippet("01_dispatch", "Disp", "new", by_id["01_dispatch"]["new_cpp"], "O2", cc, tp)
        d_old_o2 = analyze_cpp_snippet("01_dispatch", "Disp", "old", by_id["01_dispatch"]["old_cpp"], "O2", cc, tp)
        assert d_new_o0.text_bytes > d_new_o2.text_bytes * 5
        assert d_new_o2.text_bytes < d_old_o2.text_bytes
        assert d_new_o2.asm_branches < d_old_o2.asm_branches

        # Formatting smoke check
        rep = format_report([ub_old, ub_new, d_old_o2, d_new_o2])
        assert "PRISM 3-SPACE REPORT (-O2)" in rep
        assert "08_overflow_ub" in rep
