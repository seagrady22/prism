"""Apply a constrained alias correction to an offline snapshot and verify in SPL."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from . import PRIVATE, ROOT, digest, encode, run_dir, write_new
from .chords import chord_cases, repair_alias
from .replay import compare, freeze, load

SPL = ROOT.parent / "prism-linux-test/spl-host/spl_host_v2.py"
CHORDS = Path("src/mingus/core/chords.py")


def observe(tree, tests):
    """Run with only case inputs. Expectations stay outside the guest."""
    inputs = [{"input": r["input"], "goal": r["goal"]} for r in tests]
    write_new(tree / "inputs.json", encode(inputs))
    proc = subprocess.run([sys.executable, str(SPL), "run-job", "--flavor", "oss-untrusted",
                           "--backend", "auto", "--root", str(tree.resolve()),
                           "--paths", "src", "observe.py", "inputs.json",
                           "--cmd", "python3 -I -B /workspace/repo/observe.py"],
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=110)
    write_new(tree / "spl.log", proc.stdout)
    match = re.search(r"^\s*Receipt: (.+job_receipt\.json)$", proc.stdout, re.M)
    if proc.returncode or not match:
        raise RuntimeError(f"SPL job did not complete. See {tree / 'spl.log'}")
    path = Path(match[1]).resolve()
    if not path.is_relative_to((SPL.parent / "runs").resolve()) or path.name != "job_receipt.json":
        raise ValueError("Unexpected SPL receipt location")
    receipt = json.loads(path.read_text())
    if (receipt["security_gate"] != "PASS" or receipt["workload_gate"] != "PASS"
            or receipt["child_exit"] != 0 or receipt["ledger_verification"]["ok"] is not True
            or receipt["flavor"]["name"] != "oss-untrusted"):
        raise ValueError("No verified observation")
    output = path.parent / "job_out/results.json"
    data = output.read_bytes()
    if not any(item["path"] == "results.json" and item["sha256"] == digest(data)
               for item in receipt["extracted_outputs"]):
        raise ValueError("Unexpected SPL output")
    result = json.loads(data)
    if result.keys() != {t["goal"] for t in tests}:
        raise ValueError("Incomplete observation")
    write_new(tree / "receipt.json", encode(receipt))
    write_new(tree / "observed.json", encode(result))
    return result, receipt["ledger_seq"]


def stage(source, folder):
    folder.mkdir(mode=0o700)
    if any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("The local snapshot must contain ordinary files")
    shutil.copytree(source / "src", folder / "src")
    shutil.copyfile(source / "observe.py", folder / "observe.py")


def run(snapshot, revision, parent=PRIVATE):
    workspace = run_dir(parent, "music")
    tests = list(chord_cases())
    write_new(workspace / "acceptance.json", encode(tests))
    before = workspace / "before"
    stage(snapshot, before)
    observations, ledger = observe(before, tests)
    failing = {t["input"][0] for t in tests if t["split"] == "natural"
               and observations[t["goal"]] != t["expect"]}
    candidate = workspace / "candidate"
    stage(before, candidate)
    original = (before / CHORDS).read_text(encoding="utf8")
    updated, patch = repair_alias(original, failing)
    (candidate / CHORDS).write_text(updated, encoding="utf8")
    predicted, updated_ledger = observe(candidate, tests)
    spec = {"case_id": "major-key-roman-numerals", "base_revision": revision,
            "requirement": "For seven degrees of a major scale, stack thirds to form a triad or a seventh as specified.",
            "interface": "mingus.core.chords.<roman numeral>[7](key)",
            "binding": "Observe the ordered note names including accidentals. A triad has three notes and a seventh has four.",
            "provenance": "Public issue disclosed the intended binding. Only the C major row chooses the correction.",
            "cases": tests, "base_sha256": digest(original.encode()), "candidate_sha256": digest(updated.encode()),
            "ledger": [ledger, updated_ledger], "workspace": workspace.name}
    folder = freeze(parent, spec, observations, predicted, patch,
                    "The lowercase seventh routed to a triad. Its uppercase sibling and three-note form identify the missing suffix.")
    write_new(folder / "comparison.json", encode(compare(load(folder), None)))
    return folder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("revision")
    print(run(**vars(parser.parse_args())))
