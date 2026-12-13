"""Zero-dependency Binary Prism X-Ray (WASM, ARM64 Mach-O, ELF/x86-64).

Applies Prism's signal-separation model to compiled binaries:
- **Standalone WASM (`.wasm`)**: pure-Python section parser (Section 10 = Code);
  stack-machine bytecode has zero register-allocation smear, exposing repeated
  composites directly in raw k-byte windows.
- **ARM64 / x86-64 native binaries (`.dylib`, `.so`, `.o`)**: computes 4-byte
  harmonic lane entropy (separating high-entropy register coloring in Byte 0 from
  the low-entropy opcode family in Bytes 2-3 on ARM64) and masks register names,
  immediates, and PC-relative offsets to reveal 5x-40x more unfactored duplicate
  composites (such as unrolled destructors or inlined comparator fanout).
"""
from __future__ import annotations

import collections
import math
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path
from typing import Any

__all__ = ["analyze_binary", "analyze_wasm_bytes", "mask_disasm_instruction"]

_WASM_MAGIC = b"\x00asm"
_MACHO_MAGICS = {
    b"\xcf\xfa\xed\xfe",  # MH_MAGIC_64 (little-endian)
    b"\xfe\xed\xfa\xcf",  # MH_CIGAM_64
    b"\xca\xfe\xba\xbe",  # FAT_MAGIC
    b"\xbe\xba\xfe\xca",  # FAT_CIGAM
}
_ELF_MAGIC = b"\x7fELF"

# Register & immediate normalizers for ARM64 and x86-64 disassembly
_ARM64_REG_RX = re.compile(r"\b[xw]\d+\b|\b(?:sp|lr|xzr|wzr|fp)\b")
_ARM64_VEC_RX = re.compile(r"\b[dvqsb]\d+(?:\.[0-9a-z]+)?\b")
_X86_REG_RX = re.compile(
    r"(?:%|(?<![A-Za-z0-9_]))(?:r(?:1[0-5]|[89]|[abcd]x|[sb]p|[sd]i)|"
    r"e(?:[abcd]x|[sb]p|[sd]i)|"
    r"[abcd][hlx]|[xyz]mm\d+|rip)\b",
    re.IGNORECASE,
)
_HEX_RX = re.compile(r"0x[0-9a-fA-F]+")
_IMM_RX = re.compile(r"(?:#|\$)-?\d+")
_COMMENT_RX = re.compile(r"\s*(?:;|##).*$")


def _shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = collections.Counter(data)
    n = len(data)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _zlib_ratio(data: bytes) -> float:
    if not data:
        return 1.0
    return round(len(data) / max(1, len(zlib.compress(data, 9))), 2)


def _read_uleb128(buf: bytes, pos: int) -> tuple[int, int]:
    res = 0
    shift = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
        if shift > 63:
            break
    return res, pos


def mask_disasm_instruction(op: str, args: str, *, arch: str = "arm64") -> str:
    """Strip physical register coloring, immediates, comments, and PC offsets from an instruction."""
    norm = _COMMENT_RX.sub("", args).strip()
    if arch == "x86_64":
        norm = _X86_REG_RX.sub("R", norm)
    else:
        norm = _ARM64_REG_RX.sub("R", norm)
        norm = _ARM64_VEC_RX.sub("V", norm)
    norm = _HEX_RX.sub("ADDR", norm)
    norm = _IMM_RX.sub("#IMM", norm)
    return f"{op} {norm}".strip()


def _kgram_stats(seq: list[str] | bytes, k: int, *, top_n: int = 5) -> dict[str, Any]:
    n = len(seq)
    if n < k:
        return {"dup_coverage_pct": 0.0, "dup_instances": 0, "unique_ratio": 1.0, "top_motifs": []}
    is_bytes = isinstance(seq, (bytes, bytearray))
    if is_bytes:
        grams = [seq[i : i + k] for i in range(n - k + 1)]
    else:
        grams = [tuple(seq[i : i + k]) for i in range(n - k + 1)]
    counts = collections.Counter(grams)
    dup_positions: set[int] = set()
    for i, g in enumerate(grams):
        if counts[g] >= 2:
            for j in range(i, i + k):
                dup_positions.add(j)
    top_motifs: list[dict[str, Any]] = []
    for g, cnt in counts.most_common(top_n):
        if cnt < 2:
            break
        label = g.hex() if is_bytes else " ; ".join(g)
        top_motifs.append({"count": cnt, "motif": label})
    return {
        "dup_coverage_pct": round(100.0 * len(dup_positions) / max(1, n), 1),
        "dup_instances": sum(cnt - 1 for cnt in counts.values() if cnt >= 2),
        "unique_ratio": round(len(counts) / max(1, len(grams)), 3),
        "top_motifs": top_motifs,
    }


def analyze_wasm_bytes(data: bytes, *, k: int = 6, top_n: int = 5) -> dict[str, Any]:
    """Pure-Python WASM binary section parser + stack-opcode composite scanner."""
    if len(data) < 8 or data[:4] != _WASM_MAGIC:
        raise ValueError("Not a valid WebAssembly binary (missing \\0asm header).")

    pos = 8
    sections: dict[int, bytes] = {}
    while pos < len(data):
        sec_id = data[pos]
        pos += 1
        sec_len, pos = _read_uleb128(data, pos)
        end = min(len(data), pos + sec_len)
        if sec_id != 0:
            sections[sec_id] = data[pos:end]
        pos = end

    import_count = 0
    if 2 in sections and sections[2]:
        import_count, _ = _read_uleb128(sections[2], 0)
    export_count = 0
    if 7 in sections and sections[7]:
        export_count, _ = _read_uleb128(sections[7], 0)

    code_sec = sections.get(10, b"")
    func_count = 0
    if code_sec:
        func_count, _ = _read_uleb128(code_sec, 0)

    kg = _kgram_stats(code_sec, k, top_n=top_n)
    return {
        "ok": True,
        "format": "wasm",
        "arch": "wasm32",
        "total_bytes": len(data),
        "code_bytes": len(code_sec),
        "functions": func_count,
        "imports": import_count,
        "exports": export_count,
        "entropy_bpb": round(_shannon_entropy(code_sec), 3),
        "zlib_ratio": _zlib_ratio(code_sec),
        "k": k,
        "raw_kgram_dup_pct": kg["dup_coverage_pct"],
        "masked_kgram_dup_pct": kg["dup_coverage_pct"],  # stack machine: no register smear
        "register_smear_ratio": 1.0,
        "top_composites": kg["top_motifs"],
    }


def _extract_macho_text_bytes(path: Path) -> bytes:
    if not shutil.which("otool"):
        return b""
    proc = subprocess.run(
        ["otool", "-s", "__TEXT", "__text", str(path)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if proc.returncode != 0:
        return b""
    raw = bytearray()
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or not re.fullmatch(r"[0-9a-fA-F]{8,16}", parts[0]):
            continue
        for tok in parts[1:]:
            if re.fullmatch(r"[0-9a-fA-F]{8}", tok):
                raw.extend(struct.pack("<I", int(tok, 16)))
            elif re.fullmatch(r"[0-9a-fA-F]{2}", tok):
                raw.append(int(tok, 16))
    return bytes(raw)


def _disassemble_native(path: Path, fmt: str) -> tuple[str, list[tuple[str, str]]]:
    """Disassemble native binary using otool (macOS) or llvm-objdump/objdump (Linux)."""
    cmd: list[str] | None = None
    if fmt == "macho" and shutil.which("otool"):
        cmd = ["otool", "-tv", str(path)]
    elif shutil.which("llvm-objdump"):
        cmd = ["llvm-objdump", "-d", "--no-show-raw-insn", str(path)]
    elif shutil.which("objdump"):
        cmd = ["objdump", "-d", "--no-show-raw-insn", str(path)]
    if not cmd:
        return "unknown", []

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        return "unknown", []

    insns: list[tuple[str, str]] = []
    arm_hits = 0
    x86_hits = 0
    for line in proc.stdout.splitlines():
        stripped = line.strip()
        # Match `0000000000001234  mnemonic  operands` or `1234:  mnemonic  operands`
        m = re.match(r"^[0-9a-fA-F]+:?\s+([a-zA-Z][a-zA-Z0-9_.]+)\s*(.*)$", stripped)
        if not m:
            continue
        op, args = m.group(1), m.group(2).strip()
        if op in ("file", "Disassembly", "Contents"):
            continue
        insns.append((op, args))
        if _ARM64_REG_RX.search(args):
            arm_hits += 1
        if _X86_REG_RX.search(args):
            x86_hits += 1
    arch = "x86_64" if x86_hits > arm_hits else "arm64"
    return arch, insns


def _classify_op(op: str) -> str:
    low = op.lower()
    if low.startswith(("f", "v", "scvtf", "fcvtz", "umov", "ld1", "st1", "movsd", "addsd", "mulsd")):
        return "fp_simd"
    if low.startswith(("b", "cb", "tb", "bl", "ret", "j", "call")):
        return "branch_call"
    if low.startswith(("ld", "st", "adr", "mov", "lea", "push", "pop")):
        return "mem_load_store"
    if low.startswith(("csel", "cset", "csinc", "csneg", "ccmp", "cmov", "set")):
        return "branchless_cond"
    return "int_alu"


def analyze_binary(path: Path, *, k: int = 6, top_n: int = 5) -> dict[str, Any]:
    """Run Binary Prism X-Ray on a compiled `.wasm`, `.dylib`, `.so`, or `.o` file."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 2 or k > 24:
        raise ValueError("'k' must be an integer between 2 and 24.")
    if isinstance(top_n, bool) or not isinstance(top_n, int) or top_n < 1 or top_n > 20:
        raise ValueError("'top_n' must be an integer between 1 and 20.")

    data = path.read_bytes()
    head = data[:4]
    if head == _WASM_MAGIC or path.suffix.lower() == ".wasm":
        res = analyze_wasm_bytes(data, k=k, top_n=top_n)
        res["path"] = path.name
        return res

    fmt = "macho" if head in _MACHO_MAGICS else ("elf" if head == _ELF_MAGIC else "raw")
    text_bytes = _extract_macho_text_bytes(path) if fmt == "macho" else data
    if not text_bytes:
        text_bytes = data

    lane_entropy = (
        [round(_shannon_entropy(text_bytes[b::4]), 3) for b in range(4)]
        if len(text_bytes) >= 16
        else []
    )
    arch, insns = _disassemble_native(path, fmt) if fmt in ("macho", "elf") else ("raw", [])

    if insns:
        raw_seq = [f"{op} {args}".strip() for op, args in insns]
        masked_seq = [mask_disasm_instruction(op, args, arch=arch) for op, args in insns]
        raw_kg = _kgram_stats(raw_seq, k, top_n=top_n)
        masked_kg = _kgram_stats(masked_seq, k, top_n=top_n)
        classes = dict(collections.Counter(_classify_op(op) for op, _ in insns))
        smear = round(masked_kg["dup_coverage_pct"] / max(0.1, raw_kg["dup_coverage_pct"]), 2)
        return {
            "ok": True,
            "path": path.name,
            "format": fmt,
            "arch": arch,
            "total_bytes": len(data),
            "code_bytes": len(text_bytes),
            "instructions": len(insns),
            "entropy_bpb": round(_shannon_entropy(text_bytes), 3),
            "lane_entropy_0123": lane_entropy,
            "zlib_ratio": _zlib_ratio(text_bytes),
            "insn_classes": classes,
            "k": k,
            "raw_kgram_dup_pct": raw_kg["dup_coverage_pct"],
            "masked_kgram_dup_pct": masked_kg["dup_coverage_pct"],
            "register_smear_ratio": smear,
            "top_composites": masked_kg["top_motifs"],
        }

    # Pure-Python fallback when no disassembler is available
    raw_kg = _kgram_stats(text_bytes, k, top_n=top_n)
    return {
        "ok": True,
        "path": path.name,
        "format": fmt,
        "arch": arch,
        "total_bytes": len(data),
        "code_bytes": len(text_bytes),
        "entropy_bpb": round(_shannon_entropy(text_bytes), 3),
        "lane_entropy_0123": lane_entropy,
        "zlib_ratio": _zlib_ratio(text_bytes),
        "k": k,
        "raw_kgram_dup_pct": raw_kg["dup_coverage_pct"],
        "masked_kgram_dup_pct": raw_kg["dup_coverage_pct"],
        "top_composites": raw_kg["top_motifs"],
        "note": "No disassembler (otool/objdump) found; analyzed raw code bytes + 4-byte lane entropy.",
    }
