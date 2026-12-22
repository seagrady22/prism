"""Freeze independent acceptance evidence and compare later local observations.

This command consumes JSON only. Issue text, patches and imported observations
are data. No remote, credentials, repository hooks or project commands are used.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from . import PRIVATE, digest, encode, run_dir, write_new


def validate(spec, observations):
    for field in ("case_id", "base_revision", "requirement", "interface", "binding", "provenance"):
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise ValueError(f"Missing {field}")
    goals = set()
    for test in spec["cases"]:
        key = test["goal"]
        if (not isinstance(key, str) or not key or key in goals
                or not any(k in test for k in ("args", "kwargs", "input"))):
            raise ValueError(f"Invalid or duplicate goal {key!r}")
        goals.add(key)
    if not goals or not isinstance(observations, dict) or not observations.keys() <= goals:
        raise ValueError("Empty contract or unknown observation")
    encode(observations)  # disallow NaN and infinity


def freeze(parent, spec, base, candidate, patch, rationale):
    """Write once. A content digest detects accidental drift, not a trusted timestamp."""
    validate(spec, base)
    validate(spec, candidate)
    if not patch.strip() or not rationale.strip():
        raise ValueError("Missing candidate or rationale")
    record = {"version": 1, "frozen_at": datetime.now(timezone.utc).isoformat(),
              "spec": spec, "contract_sha256": digest(encode(spec).encode()),
              "before": base, "candidate": candidate, "why": rationale,
              "patch_sha256": digest(patch.encode())}
    folder = run_dir(parent, "case")
    write_new(folder / "candidate.patch", patch)
    write_new(folder / "frozen.json", encode(record))
    write_new(folder / "frozen.sha256", digest(encode(record).encode()) + "\n")
    return folder


def load(folder):
    data = (folder / "frozen.json").read_bytes()
    if digest(data) != (folder / "frozen.sha256").read_text().strip():
        raise ValueError("Frozen evidence changed")
    record = json.loads(data)
    if digest((folder / "candidate.patch").read_bytes()) != record["patch_sha256"]:
        raise ValueError("Frozen patch changed")
    return record


def verdict(test, observations):
    key = test["goal"]
    if "expect" not in test:
        return "unresolved"
    if key not in observations:
        return "unobserved"
    return "pass" if encode(test["expect"]) == encode(observations[key]) else "fail"


def compare(record, later):
    spec = record["spec"]
    if later is None:
        later = {"state": "waiting", "contract_sha256": record["contract_sha256"]}
    if later["contract_sha256"] != record["contract_sha256"]:
        raise ValueError("Wrong contract revision or binding")
    state = later["state"]
    if state not in {"waiting", "reference", "fixed", "duplicate", "closed_without_fix", "changed_requirement"}:
        raise ValueError("Unrecognized resolution")
    linked = state in {"fixed", "reference"}
    if linked and (not later.get("revision") or not later.get("observations")
                   or later["revision"] == spec["base_revision"]):
        raise ValueError("A comparison requires a distinct revision and observations")
    if not linked and "observations" in later:
        raise ValueError("Only compare a linked fix or reference")
    runs = {k: record[k] for k in ("before", "candidate")}
    runs["later"] = later.get("observations", {})
    validate(spec, runs["later"])
    decisions = []
    for test in spec["cases"]:
        key = test["goal"]
        status = {label: verdict(test, values) for label, values in runs.items()}
        observed = {k: v[key] for k, v in runs.items() if key in v}
        change = "unobserved"
        pair = status["before"], status["candidate"]
        if "unresolved" in pair:
            change = "unresolved"
        elif "unobserved" not in pair:
            change = {("pass", "pass"): "preserved", ("fail", "pass"): "repaired",
                      ("pass", "fail"): "regressed", ("fail", "fail"): "still_failing"}[pair]
        disagreement = (encode(observed["candidate"]) != encode(observed["later"])
                        if "candidate" in observed and "later" in observed else None)
        decisions.append({"goal": key, "status": status, "change": change,
                          "diverges_from_later": disagreement, "observed": observed,
                          "split": test.get("split", "initial")})
    return {"case_id": spec["case_id"], "state": state, "revision": later.get("revision"),
            "contract_sha256": record["contract_sha256"], "why": record["why"],
            "counts": {k: dict(Counter(row["status"][k] for row in decisions)) for k in runs},
            "changes": dict(Counter(row["change"] for row in decisions)),
            "disagreements": [r["goal"] for r in decisions if r["diverges_from_later"]],
            "decisions": decisions}


def watch(parent):
    """Incrementally replay local resolution drops, without running any submitted code."""
    for folder in sorted(parent.glob("case-*")):
        if folder.is_symlink() or not (folder / "frozen.sha256").is_file():
            continue
        record = load(folder)
        snapshots = sorted(folder.glob("resolution-*.json"))
        for path in snapshots or [None]:
            data = path.read_bytes() if path else b""
            result = compare(record, json.loads(data) if path else None)
            dest = folder / ("report-" + (digest(data)[:16] if path else "initial") + ".json")
            if not dest.exists():
                write_new(dest, encode(result))
            elif dest.read_bytes() != encode(result).encode():
                raise ValueError(f"Inconsistent prior comparison {dest}")
            yield dest, result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["freeze", "watch"])
    ap.add_argument("--root", type=Path, default=PRIVATE)
    ap.add_argument("--input", type=Path, help="Local evidence JSON for freeze")
    args = ap.parse_args()
    if args.action == "freeze":
        if not args.input:
            ap.error("freeze requires --input")
        contents = json.loads(args.input.read_text(encoding="utf-8"))
        print(freeze(args.root, **contents))
    else:
        for path, summary in watch(args.root):
            print(path, summary["state"], summary["changes"])


if __name__ == "__main__":
    main()
