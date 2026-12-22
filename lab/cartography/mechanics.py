"""Compare the reviewed C snippet and the live demo's force loop in Cartography.

Never run code from an unreviewed corpus. A changed snippet requires re-reading it.
Only a temporary, local copy of the C example receives the candidate change.
"""
from __future__ import annotations

import difflib
import json
import math
from pathlib import Path
import subprocess
import tempfile

from . import PRIVATE, digest, encode, run_program, write_new
from .atlas import CARTOGRAPHY
from .replay import freeze, load, compare

C_SOURCE = "300fa9d5076e7154658943201e6cae950852a42cf9151bfbec6b5d69f102b24a"
JS_LOOP = "7156e2bca9b49095b84ee7ae50033d9a41ce55758cf9c189bfeacab4df5ab36f"


def read_examples(src):
    article = (src / "data/pairings.ts").read_text(encoding="utf-8")
    code = (src / "components/demos.ts").read_text(encoding="utf-8")
    c = article.split("id: 'c-mechanics'", 1)[1].split("snippet: " + chr(96), 1)[1].split(chr(96), 1)[0]
    js = code.split("function nbody(", 1)[1].split("function draw() {", 1)[1].split("bodies.forEach", 1)[0].strip()
    if digest(c.encode()) != C_SOURCE or digest(js.encode()) != JS_LOOP:
        raise ValueError("Unreviewed Cartography source. Refusing to run.")
    return c, js[js.index("for (let i"):]


def criteria(dx, dy, mi, mj, velocity):
    ix, iy, jx, jy = velocity
    scale = math.hypot(ix, iy)
    return {
        "momentum": math.hypot(mi * ix + mj * jx, mi * iy + mj * jy) <= 1e-12,
        "attraction": ix * dx + iy * dy > 0,
        "radial": abs(dx * iy - dy * ix) <= 1e-12 * scale * math.hypot(dx, dy),
    }


def c_run(code, inputs):
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp) / "step.c"
        binary = Path(tmp) / "step"
        driver.write_text("#include <math.h>\n#include <stdio.h>\n#define G 1.0\n" + code + """
int main(void) {
    double x, y, m, n;
    while (scanf("%lf %lf %lf %lf", &x, &y, &m, &n) == 4) {
        Body b[] = {{0,0,0,0,m}, {x,y,0,0,n}};
        step(b,2,1);
        printf("%.17g %.17g %.17g %.17g\\n", b[0].vx, b[0].vy, b[1].vx, b[1].vy);
    }
    return 0;
}
""", encoding="utf-8")
        subprocess.run(["cc", "-std=c11", str(driver), "-lm", "-o", str(binary)], check=True, timeout=20)
        out = run_program([str(binary)], "".join(" ".join(map(str, x)) + "\n" for x in inputs))
    return [list(map(float, row.split())) for row in out.splitlines()]


def js_run(js, inputs):
    driver = """
    const G = 1;
    const pairs = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
    for (const [x,y,m,n] of pairs) {
        const bodies = [{x:0,y:0,vx:0,vy:0,m}, {x,y,vx:0,vy:0,m:n}];
    """ + js + """
        console.log(JSON.stringify(bodies.flatMap(b => [b.vx,b.vy])));
    }
    """
    return [json.loads(x) for x in run_program(["node", "-e", driver], json.dumps(inputs)).splitlines()]


def run(parent=PRIVATE, src=CARTOGRAPHY):
    c, js = read_examples(src)
    vectors = [(1, 0), (0, 1), (3, 4), (-4, 3), (-1, 0), (0, -1), (-2, -3), (4, -3)]
    inputs = [(*xy, *m) for m in [(1, 1), (2, 3), (5, 1)] for xy in vectors]
    cases = [{"goal": str(i), "input": v, "split": "initial" if i < 3 else "challenge",
              "expect": {"momentum": True, "attraction": True, "radial": True}}
             for i, v in enumerate(inputs)]
    spec = {"case_id": "c-mechanics", "interface": "step(Body*, n, dt)",
            "base_revision": C_SOURCE, "provenance": "Local Cartography illustration, retrospective",
            "requirement": "Two separated bodies attract along their separation and conserve momentum.",
            "binding": "Start at rest with G=dt=1. Observe velocities after one impulse. Magnitude unconstrained.",
            "cases": cases}

    def observe(values):
        return {row["goal"]: criteria(*row["input"], value)
                for row, value in zip(cases, values, strict=True)}

    # Apply the same component update to both coordinates.
    changed = []
    for line in c.splitlines():
        changed.append(line)
        if ".vx " in line:
            changed.append(line.replace(".vx ", ".vy ").replace("fx/", "fy/"))
    after = "\n".join(changed)
    patch = "\n".join(difflib.unified_diff(c.splitlines(), after.splitlines(),
                                           "a/step.c", "b/step.c", lineterm="")) + "\n"
    base, proposed = c_run(c, inputs), c_run(after, inputs)
    folder = freeze(parent, spec, observe(base), observe(proposed), patch,
                    "The illustration computes fy but only applies fx. Horizontal motion alone hides this.")
    record = load(folder)
    demo = js_run(js, inputs)
    reference = {"state": "reference", "observations": observe(demo),
                 "revision": JS_LOOP, "contract_sha256": record["contract_sha256"]}
    write_new(folder / "resolution-demo.json", encode(reference))
    result = compare(record, reference)
    result["speeds_differ"] = sum(not math.isclose(math.hypot(*a[:2]), math.hypot(*b[:2]))
                                   for a, b in zip(proposed, demo, strict=True))
    write_new(folder / "step.c", c + "\n")
    write_new(folder / "candidate.c", after + "\n")
    write_new(folder / "velocities.json", encode({"before": base, "candidate": proposed, "demo": demo}))
    write_new(folder / "comparison.json", encode(result))
    return folder


if __name__ == "__main__":
    print(run())
