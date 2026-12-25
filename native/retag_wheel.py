#!/usr/bin/env python3
"""PEP 427 wheel metadata finalizer & strict RFC 822 / RECORD verifier (stdlib-only).

Why this exists:
  1. `wheel tags --platform-tag=...` preserves `Root-Is-Purelib: true` even when a
     wheel bundles a compiled shared library (`libprism_native.{dylib,so}`), which
     causes split-lib Linux distros (RHEL/Fedora/AlmaLinux) to unpack arch-specific
     binaries into `purelib` instead of `platlib`.
  2. Older `wheel` releases (e.g., 0.41.3) emit a stray CRLF blank line before
     `Tag:` when rewriting `.dist-info/WHEEL`, pushing `Tag:` into the RFC 822 body
     so `email.parser` reads `Tag` as `None`.

This script normalizes `.dist-info/WHEEL` (`Root-Is-Purelib: false`, clean LF
headers, single exact `Tag: py3-none-<platform_tag>`), updates `.dist-info/RECORD`
SHA-256 digests atomically, and strictly validates both pure and platform wheels.
"""
from __future__ import annotations

import argparse
import base64
import csv
import email.parser
import hashlib
import io
import os
from pathlib import Path
import stat
import sys
import tempfile
import zipfile

BINARY_SUFFIXES = (".so", ".dylib", ".dll", ".wasm", ".o", ".a")


def _record_hash(data: bytes) -> tuple[str, str]:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return f"sha256={digest}", str(len(data))


def _find_single_dist_info_member(names: list[str], suffix: str) -> str:
    hits = [n for n in names if n.endswith(suffix) and ".dist-info/" in n]
    if len(hits) != 1:
        raise ValueError(f"Expected exactly 1 *{suffix} entry in wheel, found {hits}")
    return hits[0]


def _normalize_wheel_metadata(raw: bytes, *, platform_tag: str, purelib: bool) -> bytes:
    """Rebuild `.dist-info/WHEEL` as strict RFC 822 headers with LF line endings."""
    text = raw.decode("utf-8")
    preserved: list[tuple[str, str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if ":" not in stripped:
            raise ValueError(f"Malformed line in WHEEL metadata: {line!r}")
        key, val = stripped.split(":", 1)
        k = key.strip()
        v = val.strip()
        if k.lower() in ("root-is-purelib", "tag"):
            continue
        preserved.append((k, v))

    if not any(k.lower() == "wheel-version" for k, _ in preserved):
        preserved.insert(0, ("Wheel-Version", "1.0"))
    preserved.append(("Root-Is-Purelib", "true" if purelib else "false"))
    preserved.append(("Tag", f"py3-none-{platform_tag}"))
    return ("".join(f"{k}: {v}\n" for k, v in preserved)).encode("utf-8")


def _update_record(record_raw: bytes, updated: dict[str, bytes]) -> bytes:
    rows = list(csv.reader(io.StringIO(record_raw.decode("utf-8"))))
    out_buf = io.StringIO()
    writer = csv.writer(out_buf, lineterminator="\n")
    seen_updated: set[str] = set()
    for row in rows:
        if not row:
            continue
        fname = row[0]
        if fname in updated:
            h, sz = _record_hash(updated[fname])
            writer.writerow([fname, h, sz])
            seen_updated.add(fname)
        else:
            writer.writerow(row)
    for fname, data in updated.items():
        if fname not in seen_updated:
            h, sz = _record_hash(data)
            writer.writerow([fname, h, sz])
    return out_buf.getvalue().encode("utf-8")


def finalize_platform_wheel(wheel_path: Path, *, platform_tag: str) -> None:
    """Normalize WHEEL (`Root-Is-Purelib: false`, valid RFC 822 `Tag`) & RECORD in-place."""
    wheel_path = Path(wheel_path)
    if platform_tag == "any":
        raise ValueError("finalize_platform_wheel is only for non-'any' platform wheels")
    expected_suffix = f"-py3-none-{platform_tag}.whl"
    if not wheel_path.name.endswith(expected_suffix):
        raise ValueError(f"Wheel filename {wheel_path.name!r} must end with {expected_suffix!r}")

    orig_mode = stat.S_IMODE(wheel_path.stat().st_mode)
    fd, tmp_name = tempfile.mkstemp(prefix=".retag_", suffix=".whl", dir=str(wheel_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(wheel_path, "r") as zin:
            names = zin.namelist()
            wheel_member = _find_single_dist_info_member(names, ".dist-info/WHEEL")
            record_member = _find_single_dist_info_member(names, ".dist-info/RECORD")

            new_wheel_bytes = _normalize_wheel_metadata(
                zin.read(wheel_member),
                platform_tag=platform_tag,
                purelib=False,
            )
            new_record_bytes = _update_record(
                zin.read(record_member),
                {wheel_member: new_wheel_bytes},
            )

            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in zin.infolist():
                    out_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                    out_info.compress_type = info.compress_type
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    if info.filename == wheel_member:
                        zout.writestr(out_info, new_wheel_bytes)
                    elif info.filename == record_member:
                        zout.writestr(out_info, new_record_bytes)
                    else:
                        zout.writestr(out_info, zin.read(info.filename))
        # Both zin and zout must be closed before atomic replace (Windows forbids replacing open files).
        if os.name != "nt":
            os.chmod(tmp_path, orig_mode)
        os.replace(tmp_path, wheel_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def verify_wheel(
    wheel_path: Path,
    *,
    platform_tag: str,
    expect_lib: str | None = None,
) -> dict[str, object]:
    """Strictly verify filename, RFC 822 WHEEL headers, METADATA zero-deps, binaries, and RECORD hashes."""
    wheel_path = Path(wheel_path)
    expected_suffix = f"-py3-none-{platform_tag}.whl"
    if not wheel_path.name.endswith(expected_suffix):
        raise ValueError(f"Wheel filename {wheel_path.name!r} does not end with {expected_suffix!r}")

    is_pure = platform_tag == "any"
    if is_pure and expect_lib:
        raise ValueError("--expect-lib cannot be combined with --platform-tag any")

    with zipfile.ZipFile(wheel_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate entries in wheel zip: {wheel_path.name}")

        for req in ("prism/__init__.py", "prism/skeleton.pyi"):
            if req not in names:
                raise ValueError(f"Wheel {wheel_path.name} missing required member {req!r}")

        binaries = sorted(n for n in names if n.endswith(BINARY_SUFFIXES))
        if is_pure:
            if binaries:
                raise ValueError(f"Pure wheel {wheel_path.name} contains native binaries: {binaries}")
        else:
            if expect_lib is not None:
                if binaries != [expect_lib]:
                    raise ValueError(
                        f"Platform wheel {wheel_path.name} binary mismatch: expected [{expect_lib!r}], got {binaries}"
                    )
            elif not binaries:
                raise ValueError(f"Platform wheel {wheel_path.name} contains no native binary")

        wheel_member = _find_single_dist_info_member(names, ".dist-info/WHEEL")
        meta_member = _find_single_dist_info_member(names, ".dist-info/METADATA")
        record_member = _find_single_dist_info_member(names, ".dist-info/RECORD")

        wheel_raw = zf.read(wheel_member)
        msg = email.parser.BytesParser().parsebytes(wheel_raw)
        if msg.get_payload():
            raise ValueError(
                f"Corrupted {wheel_member}: unexpected RFC 822 body {msg.get_payload()!r} "
                "(blank line before headers)"
            )
        if msg.get_all("Wheel-Version") != ["1.0"]:
            raise ValueError(f"Unexpected Wheel-Version in {wheel_member}: {msg.get_all('Wheel-Version')}")
        expected_purelib = "true" if is_pure else "false"
        if msg.get_all("Root-Is-Purelib") != [expected_purelib]:
            raise ValueError(
                f"Unexpected Root-Is-Purelib in {wheel_member}: "
                f"expected [{expected_purelib!r}], got {msg.get_all('Root-Is-Purelib')}"
            )
        expected_tag = f"py3-none-{platform_tag}"
        if msg.get_all("Tag") != [expected_tag]:
            raise ValueError(
                f"Unexpected Tag in {wheel_member}: expected [{expected_tag!r}], got {msg.get_all('Tag')}"
            )

        meta_txt = zf.read(meta_member).decode("utf-8")
        core_reqs = [
            ln for ln in meta_txt.splitlines()
            if ln.startswith("Requires-Dist:") and "; extra ==" not in ln
        ]
        if core_reqs:
            raise ValueError(f"Unexpected core Requires-Dist in {meta_member}: {core_reqs}")

        rec_rows = list(csv.reader(io.StringIO(zf.read(record_member).decode("utf-8"))))
        rec_map: dict[str, tuple[str, str]] = {}
        for row in rec_rows:
            if not row:
                continue
            if len(row) != 3:
                raise ValueError(f"Malformed RECORD row in {wheel_path.name}: {row!r}")
            fname, digest, size = row
            if fname in rec_map:
                raise ValueError(f"Duplicate RECORD entry {fname!r} in {wheel_path.name}")
            rec_map[fname] = (digest, size)

        zip_set = set(names)
        rec_set = set(rec_map.keys())
        if zip_set != rec_set:
            raise ValueError(
                f"RECORD mismatch in {wheel_path.name}: "
                f"missing={sorted(zip_set - rec_set)} extra={sorted(rec_set - zip_set)}"
            )

        for fname in names:
            digest, size = rec_map[fname]
            if fname == record_member:
                if digest != "" or size != "":
                    raise ValueError(f"RECORD self-entry must have empty hash/size, got {(digest, size)!r}")
                continue
            exp_hash, exp_size = _record_hash(zf.read(fname))
            if digest != exp_hash or size != exp_size:
                raise ValueError(
                    f"RECORD hash/size mismatch for {fname!r} in {wheel_path.name}: "
                    f"recorded={(digest, size)!r} actual={(exp_hash, exp_size)!r}"
                )

    return {
        "wheel": wheel_path.name,
        "entries": len(names),
        "root_is_purelib": is_pure,
        "tag": expected_tag,
        "binaries": binaries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Finalize and strictly verify PEP 427 wheels.")
    parser.add_argument("wheel", type=Path, help="Path to .whl archive")
    parser.add_argument("--platform-tag", required=True, help="Expected platform tag (e.g. any, macosx_11_0_arm64, manylinux_2_28_x86_64)")
    parser.add_argument("--expect-lib", default=None, help="Exact native library member path expected in platform wheel (e.g. prism/libprism_native.so)")
    parser.add_argument("--verify-only", action="store_true", help="Only verify without modifying the wheel")
    args = parser.parse_args(argv)

    if not args.verify_only:
        finalize_platform_wheel(args.wheel, platform_tag=args.platform_tag)
    info = verify_wheel(args.wheel, platform_tag=args.platform_tag, expect_lib=args.expect_lib)
    print(
        f"Wheel verified: {info['wheel']} "
        f"(Root-Is-Purelib={str(info['root_is_purelib']).lower()}, "
        f"Tag={info['tag']}, entries={info['entries']}, binaries={info['binaries']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
