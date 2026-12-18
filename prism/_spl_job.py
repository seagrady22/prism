"""Run one read-only shard with the external SPL Mode-1 host. No host shell."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _receipt(host: Path, files: dict[str, bytes], command: str, flavor: str) -> tuple[Path, dict]:
    """Bind the host verdict to this invocation, command and exact input bytes."""
    work = Path(os.environ.get("SPL_WORKDIR", host.parent.parent)).resolve()
    script = f"# prism {secrets.token_hex(16)}\ncd /workspace/repo\n{command.rstrip()}"
    manifest = [(p, digest(b), len(b)) for p, b in sorted(files.items())]
    with tempfile.TemporaryDirectory(prefix="prism-spl-") as tmp:
        for name, data in files.items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        argv = [sys.executable, "-I", "-X", "utf8", str(host), "run-job", "--flavor", flavor,
                "--root", tmp, "--paths", *sorted(files), "--cmd", script]
        env = {
            k: os.environ[k]
            for k in (
                "PATH", "HOME", "TMPDIR", "TEMP", "TMP",
                "SYSTEMROOT", "COMSPEC", "USERPROFILE", "PATHEXT",
            )
            if k in os.environ
        }
        env["SPL_WORKDIR"] = str(work)
        with subprocess.Popen(argv, cwd=host.parent, env=env, stdout=subprocess.PIPE) as proc:
            stdout, _ = proc.communicate()
    # Guest output has a separate prefix. Only the host prints this final line.
    # Split on LF only so Unicode line separators (e.g. U+2028) in POSIX paths stay intact.
    raw_text = stdout.decode("utf-8", errors="replace").rstrip("\r\n")
    last_line = raw_text.rsplit("\n", 1)[-1].rstrip("\r") if raw_text else ""
    match = re.fullmatch(r"  Receipt: (.+)", last_line)
    if not match or proc.returncode not in (0, 2):
        raise ValueError(f"SPL host stopped without a verified receipt (exit {proc.returncode})")
    path = Path(match[1])
    if (not re.fullmatch(rf"job_\d{{8}}T\d{{6}}Z_{proc.pid}", path.parent.name)
            or path != work / "spl-host" / "runs" / path.parent.name / "job_receipt.json"
            or path.resolve() != path):
        raise ValueError("Unexpected SPL receipt path")
    r = json.loads(path.read_bytes())
    shard = r["input_shard"]
    if (r["run_id"] != path.parent.name or r["security_gate"] != "PASS"
            or r["ledger_verification"]["ok"] is not True or r["flavor"]["name"] != flavor
            or shard["input_manifest_sha256"] != digest(json.dumps(manifest, separators=(",", ":")).encode())
            or shard["job_cmd_sha256"] != digest(("#!/bin/sh\nset -eu\n" + script + "\n").encode())
            or type(r["child_exit"]) is not int
            or (proc.returncode == 0) != (r["child_exit"] == 0)
            or r["workload_gate"] != ("PASS" if proc.returncode == 0 else "FAIL")):
        raise ValueError(f"SPL verdict or input mismatch in {path}")
    return path, r


def run_job(host: Path, flavor: str, stage: str, files: dict[str, bytes],
            command: str, outputs: set[str] | None = None) -> tuple[dict[str, bytes], str | None]:
    """Only a verified workload failure is retryable. Never trust a guest path."""
    path, receipt = _receipt(host, files, command, flavor)
    print(f"{stage} {receipt['workload_gate']} {path}", file=sys.stderr, flush=True)
    if receipt["child_exit"]:
        if outputs is not None:
            raise ValueError(f"{stage} failed in SPL")
        return {}, "\n".join(receipt["child_output"])[-4096:]
    data = {}
    if outputs is not None:
        records = receipt["extracted_outputs"]
        if len(records) != len(outputs) or {r["path"] for r in records} != outputs:
            raise ValueError(f"{stage} must produce exactly {sorted(outputs)}")
        out_root = (path.parent / "job_out").resolve()
        for record in records:
            name = record["path"]
            target = out_root / name
            resolved = target.resolve()
            if (
                target.is_symlink()
                or resolved != target
                or not resolved.is_relative_to(out_root)
                or not target.is_file()
            ):
                raise ValueError(f"Invalid SPL output path for {name}")
            content = target.read_bytes()
            if len(content) != record["size"] or digest(content) != record["sha256"]:
                raise ValueError(f"SPL output mismatch for {name}")
            data[name] = content
        # Keep the ledger and hash receipts. The caller pins the payloads in Git.
        for name in data:
            (path.parent / "job_out" / name).unlink()
    return data, None
