"""Replay cumulative AC corpus growth, freeze an alphabet, and challenge it."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
import random
import statistics
import sys
import zlib

from prism import ac
from .. import PRIVATE, ROOT, digest, encode, run_dir, write_new
from ..seven import experiment as seven
from . import grammar as g

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
EARLY = [STUDY/"laws"/(name+".ac") for name in ("motion", "pairs", "pitch", "atoms")]
TRAIN = EARLY + sorted((STUDY/"seven").glob("*.ac")) + sorted((HERE/"samples").glob("*.ac"))
PROBES = sorted((HERE/"probes").glob("*.ac"))


def definitions(spec):
    return tuple(r["template"] for r in spec["rules"])


def measure(sources, library, defs):
    bodies, active = g.render(sources, library, defs)
    packet = g.pack(defs, bodies)
    if g.unpack(packet) != sources:
        raise ValueError("round trip failed")
    return dict(raw=len(g.pack((), sources)), encoded=len(packet), calls=len(active),
                hits=sorted({u.doc for _, u in active}))


def verify(sources, packet):
    restored = g.unpack(packet)
    if sources != restored:
        raise ValueError("changed source")
    counts = Counter()
    for before, after in zip(sources, restored, strict=True):
        _, left = ac.parse(before)
        _, right = ac.parse(after)
        # Include partial outputs, types, defaults and each release boundary.
        for i in range(1, len(left)+1):
            a, b = ac.observations(left[:i]), ac.observations(right[:i])
            if json.dumps(a, default=ac.serial) != json.dumps(b, default=ac.serial):
                raise ValueError("changed observations")
        counts.update(studies=1, laws=len(left), records=len(ac.combine(right)[1]))
    return dict(counts)


def save_archive(dest, label, names, sources, spec, packet):
    out = dest/label
    out.mkdir(mode=0o700)
    with (out/"corpus.z").open("xb") as stream:
        stream.write(packet)
    defs = definitions(spec)
    bodies, _ = g.render(sources, g.collect(sources), defs)
    write_new(out/"dictionary.json", encode(defs))
    for name, body, original in zip(names, bodies, sources, strict=True):
        write_new(out/(name+".acx"), body)
        if g.expand(defs, body) != original:
            raise ValueError("printable version differs")
    return verify(sources, packet)


def growth(names, sources):
    rows = []
    previous = ()
    for count, name in enumerate(names, 1):
        subset = sources[:count]
        spec, packet = g.learn(subset)
        defs = definitions(spec)
        restored = g.unpack(packet)
        if restored != subset:
            raise ValueError("damaged prefix")
        rows.append(dict(study=name, studies=count, **spec,
                         added=sorted(set(defs)-set(previous)), retired=sorted(set(previous)-set(defs))))
        previous = defs
    return rows


def shuffle_test(sources, defs, repeats=100):
    # Remap occurrence offsets to avoid re-tokenizing unchanged source on every pass.
    library = g.collect(sources)
    data, chosen = [], Counter()
    for seed in range(repeats):
        order = list(range(len(sources)))
        random.Random(seed).shuffle(order)
        index = {old: new for new, old in enumerate(order)}
        docs = [sources[i] for i in order]
        lib = {p: [replace(u, doc=index[u.doc]) for u in uses] for p, uses in library.items()}
        fixed = measure(docs, lib, defs)
        refit, _ = g.learn(docs, library=lib)
        chosen.update(definitions(refit))
        data.append(dict(seed=seed, original=fixed["raw"], frozen=fixed["encoded"],
                         refit=refit["bytes"], selected=list(definitions(refit))))
    margins = [r["original"]-r["frozen"] for r in data]
    return dict(trials=repeats, wins=sum(m>0 for m in margins), ties=margins.count(0),
                least=min(margins), greatest=max(margins), median=statistics.median(margins),
                frequency=chosen, runs=data)


def reconstruct(sources):
    """Restrict this control to complete predictions from the prior anonymous learner."""
    complete, omitted = {}, {}
    for name, source in sources.items():
        _, laws = ac.parse(source)
        rows = ac.combine(laws)[1]
        try:
            fit = seven.prepare(laws)
            text, pred = seven.execute(fit, [x for x, _ in rows])
        except ValueError as err:
            omitted[name] = str(err)
            continue
        check = seven.score(rows, pred)
        if check["hits"] == len(rows):
            complete[name] = text
        else:
            omitted[name] = f"{check['hits']}/{check['total']} complete predictions"
    return complete, omitted


def sources_for(paths):
    return {p.stem: p.read_bytes().decode("utf8") for p in paths}


def replay(dest, report):
    """Embed measured data in a standalone, offline replay."""
    counts = report["objectives"]["archive"]["verified"]
    fitted = report["reconstructed"]["verified"]
    data = dict(
        authored=json.loads((dest/"progression.json").read_text(encoding="utf8")),
        rebuilt=json.loads((dest/"reconstructed-progress.json").read_text(encoding="utf8")),
        scope=f"All {counts['laws']} laws and {counts['records']:,} records in the written corpus "
              "survived exact expansion. Several examples deliberately repeat a calculation.",
        control=f"The anonymous learner reproduced {fitted['studies']} of {counts['studies']} "
                f"tables in full. Only these {fitted['records']:,} observed rows enter this replay. "
                "This checks fit on the original inputs. Generalization is a separate question.",
    )
    html = (HERE/"replay.html").read_text(encoding="utf8")
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    write_new(dest/"MAP.html", html.replace("__TRACE__", payload))


def study(dest, repeats=100):
    examples = sources_for(TRAIN)
    train = list(examples.values())
    early, packet = g.learn(train)
    before = definitions(early)
    snapshot = dict(model=early, studies=list(examples), python=sys.version, zlib=zlib.ZLIB_RUNTIME_VERSION,
                    sources={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in
                             [*TRAIN, *HERE.glob("*.py"), *(STUDY/"seven").glob("*.py"),
                              *Path(ac.__file__).parent.glob("*.py")]})
    write_new(dest/"freeze.json", encode(snapshot))
    save_archive(dest, "training", list(examples), train, early, packet)
    # The fixed dictionary receives no new parameters or bodies from the probe files.
    probes = sources_for(PROBES)
    all_files = {**examples, **probes}
    names, sources = list(all_files), list(all_files.values())
    new = list(probes.values())
    fresh = measure(new, g.collect(new), before)
    fresh["names"] = list(probes)
    fresh["digests"] = {n: digest(s.encode()) for n,s in probes.items()}
    fresh["with_training"] = measure(sources, g.collect(sources), before)
    write_new(dest/"transfer.json", encode(fresh))
    timeline = growth(names, sources)
    write_new(dest/"progression.json", encode(timeline))
    report = dict(studies=names, transfer=fresh, training=early, objectives={})
    for mode in ("archive", "files", "text"):
        spec, packet = g.learn(sources, mode)
        counts = save_archive(dest, mode, names, sources, spec, packet)
        report["objectives"][mode] = dict(**spec, verified=counts)
    final = report["objectives"]["archive"]
    if final["rules"] != timeline[-1]["rules"]:
        raise ValueError("independent fit changed")
    complete, omitted = reconstruct(all_files)
    docs = list(complete.values())
    spec, packet = g.learn(docs)
    counts = save_archive(dest, "reconstructed", list(complete), docs, spec, packet)
    report["reconstructed"] = dict(**spec, verified=counts, names=list(complete), skipped=omitted)
    write_new(dest/"reconstructed-progress.json", encode(growth(list(complete), docs)))
    for label, texts, templates in (("training", train, before), ("archive", sources, definitions(final))):
        stats = shuffle_test(texts, templates, repeats)
        write_new(dest/(label+"-order.json"), encode(stats))
        del stats["runs"]
        report[label+"_order"] = stats
    write_new(dest/"results.json", encode(report))
    replay(dest, report)
    return report


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Verification requires assertions")
    root = run_dir(PRIVATE, "extensions")
    print(root, flush=True)
    report = study(root)
    for label, obj in report["objectives"].items():
        print(label, obj["raw"], obj["bytes"], len(obj["rules"]))
    print("fixed library wins", report["archive_order"]["wins"])
