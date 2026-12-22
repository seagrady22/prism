"""Compatibility runner for the original Cartography CSV experiment."""
import argparse
import csv
import json
from pathlib import Path

from prism.ac.compiler import (
    compile_release, decode, evaluate, fields, formula, induce, score, serial, series,
)
from . import PRIVATE, run_dir, write_new


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, default=PRIVATE)
    args = parser.parse_args()
    results = [series(path.read_text(encoding="utf8")) for path in args.files]
    if len({r["domain"] for r in results}) != len(results):
        parser.error("each file needs a different domain")
    dest = run_dir(args.output, "laws")
    for result in results:
        name = result["domain"]
        versions = result["versions"]
        write_new(dest/(name+".json"), json.dumps(result, indent=2, default=serial)+"\n")
        with (dest/(name+".csv")).open("x", newline="") as f:
            w = csv.writer(f)
            w.writerow(["release", "law", "changes", "inputs", "rules"] +
                       ["tested "+v["law"] for v in versions])
            for v in versions:
                w.writerow([v["index"], v["law"], ", ".join(v["changes"]),
                            ", ".join(v["program"]["inputs"]), json.dumps(v["rules"])] +
                           [f"{a}/{b}" for a,b in v["scores"]])
                print(name, v["index"], v["law"], ", ".join(v["changes"]), v["rules"])
    print(dest)


if __name__ == "__main__":
    main()
