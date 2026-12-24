"""Command line interface to local evidence planning."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from prism._safe_io import safe_read_regular_file
from . import adapt, align, bridge, corroborate, discover, experience, from_ac, memory, plan, recursive, refine, scaffold, step, traps, window, witness


def _read(path):
    text, _, error = safe_read_regular_file(path, strict_utf8=True, max_bytes=256_000)
    if text is None or error:
        raise ValueError(error or "expected a regular input file")
    return text.removeprefix("\ufeff")


def _unique(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError("duplicate JSON key")
    return obj


def _reject(number):
    raise ValueError(f"expected an exact integer, got {number}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="prism glue", description="Plan evidence requests locally.")
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("step", help="run any Glue engine behind the unified Height-2 envelope")
    p.add_argument("file", type=Path)
    p = sub.add_parser("traps", help="compile an AC -> Requirements Trap Registry lighting up every jump branch")
    p.add_argument("file", type=Path)
    p = sub.add_parser("scaffold", help="generate standalone RED_CALL_ADMIN guard, pytest suite, and requirements map from AC")
    p.add_argument("file", type=Path)
    p.add_argument("--out-dir", type=Path, default=None, help="optional directory to write generated files")
    p.add_argument("--admin-name", default="Admin", help="admin name shown on RED_CALL_ADMIN banner")
    p.add_argument("--admin-phone", default="CALL-ADMIN", help="admin phone shown on RED_CALL_ADMIN banner")
    p.add_argument("--module-name", default="ac_guard", help="generated Python module stem")
    p = sub.add_parser("corroborate", help="plan questions across witnesses with shared origins")
    p.add_argument("file", type=Path)
    p = sub.add_parser("align", help="align Boolean observations or ask for a separating reading")
    p.add_argument("file", type=Path)
    p = sub.add_parser("recursive", help="discover minimal missing combinations across Boolean leaves")
    p.add_argument("file", type=Path)
    p = sub.add_parser("bridge", help="ask a family only for observations needed by the goal")
    p.add_argument("file", type=Path)
    p = sub.add_parser("plan", help="compare a finite policy table and scoped evidence")
    p.add_argument("file", type=Path)
    p = sub.add_parser("memory", help="measure minimum state for a bounded stream experiment")
    p.add_argument("file", type=Path)
    p = sub.add_parser("experience", help="extract a transferable strategy profile")
    p.add_argument("file", type=Path)
    p = sub.add_parser("adapt", help="test and select a memory strategy")
    p.add_argument("file", type=Path)
    p = sub.add_parser("refine", help="challenge a count measurement with paired streams")
    p.add_argument("file", type=Path)
    p = sub.add_parser("ac", help="convert .ac policy columns to a JSON request for plan")
    p.add_argument("file", type=Path)
    p.add_argument("--discover", action="store_true", help="fit simple policies to partial Boolean AC")
    for item in ("family", "revision", "authority"):
        p.add_argument("--" + item, required=True)
    p = sub.add_parser("window", help="budget zero readings on a finite recording")
    p.add_argument("length", type=int)
    p.add_argument("duration", type=int)
    p.add_argument("--runs", type=int, help="maximum number of runs (default unrestricted)")
    p.add_argument("--zeros", nargs="*", type=int, default=[], help="measured zero positions, starting at 0")
    p = sub.add_parser("witness", help="shortest separating history for k versus k+1 runs")
    p.add_argument("runs", type=int, nargs="?", default=1)
    args = parser.parse_args(argv)
    try:
        if args.action == "window":
            result = window(args.length, args.duration, args.zeros, args.runs)
        elif args.action == "witness":
            result = witness(args.runs)
        elif args.action == "ac":
            build = discover if args.discover else from_ac
            result = build(_read(args.file), family=args.family, revision=args.revision,
                           authority=args.authority)
        else:
            request = json.loads(_read(args.file), object_pairs_hook=_unique,
                                 parse_float=_reject, parse_constant=_reject)
            if args.action == "scaffold":
                result = scaffold(
                    request,
                    admin_name=args.admin_name,
                    admin_phone=args.admin_phone,
                    module_name=args.module_name,
                )
                if args.out_dir is not None:
                    args.out_dir.mkdir(parents=True, exist_ok=True)
                    written = []
                    for fname, content in sorted(result["files"].items()):
                        dst = args.out_dir / fname
                        dst.write_text(content, encoding="utf-8")
                        written.append(str(dst))
                    result = {k: v for k, v in result.items() if k != "files"}
                    result["written_files"] = written
            else:
                actions = {"step": step, "traps": traps, "corroborate": corroborate, "align": align, "adapt": adapt, "bridge": bridge, "experience": experience,
                           "memory": memory, "recursive": recursive, "refine": refine, "plan": plan}
                result = actions[args.action](request)
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    except (ValueError, ArithmeticError, RecursionError) as exc:
        print(f"prism glue: {exc}", file=sys.stderr)
        return 1
    return 0
