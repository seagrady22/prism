"""Local CLI. The only command that writes files is learn, into a new directory."""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import sys

from prism._safe_io import safe_read_regular_file
from . import (SUPPORTED_LANGUAGES, assess, combine, compile_release, continue_from, diff_releases,
               emit_code, formula, learn, observations, output_invariants, parse, probe_empty_space,
               replay, rule_compression, serial, series)


def _read(path):
    text, _, error = safe_read_regular_file(path, strict_utf8=True, follow_symlink=True)
    if text is None:
        raise ValueError(error or f"cannot read {path}")
    return text.removeprefix("\ufeff")


def _dump(value):
    return json.dumps(value, default=serial, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _records(text):
    """Read user-supplied exact scalars without rounding through binary floats."""
    def decimal(token):
        try:
            number = Decimal(token)
        except InvalidOperation as exc:
            raise ValueError("invalid decimal") from exc
        # Bound the exponent before constructing a potentially huge denominator.
        if abs(number.as_tuple().exponent) > 512:
            raise ValueError("decimal exponent too large")
        return Fraction(number)

    def tagged(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key {key!r}")
            obj[key] = value
        if "$rational" not in obj:
            return obj
        value = obj["$rational"]
        if (
            len(obj) != 1
            or not isinstance(value, str)
            or len(value) > 320
            or not re.fullmatch(r"-?[0-9]+(?:/[1-9][0-9]*)?", value)
        ):
            raise ValueError("invalid $rational, expected a string such as 1/3")
        frac = Fraction(value)
        if max(frac.numerator.bit_length(), frac.denominator.bit_length()) > 512:
            raise ValueError("$rational exceeds 512-bit AC scalar limit")
        return frac

    def reject_constant(token):
        raise ValueError(f"non-finite JSON constant {token!r}")

    return json.loads(text, object_pairs_hook=tagged, parse_float=decimal, parse_constant=reject_constant)


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _emit(value):
    sys.stdout.write(_dump(value))


def _values(row):
    return {k: int(v) if type(v) is Fraction and v.denominator == 1 else v
            for k, v in row.items()}


def _parser():
    parser = argparse.ArgumentParser(prog="prism ac", description="Compile local acceptance criteria.")
    actions = parser.add_subparsers(dest="action", required=True)
    for command, help_text in [
        ("check", "validate syntax, defaults and consistency"),
        ("observations", "print the positional examples used for independent discovery"),
        ("compile", "print an executable record program as JSON"),
        ("run", "evaluate a program on one JSON record"),
        ("matrix", "test each cumulative release against every law"),
        ("probe", "synthesize minimal unobserved inputs in empty space around verified laws"),
        ("audit", "one-shot summary of compiled formulas, MDL compression, and empty-space poles/knees/flips"),
        ("diff", "semantic diff between two .ac files: formulas, MDL, Q/Z/B invariants, and distinguishing witnesses"),
        ("codegen", "synthesize standalone exact-rational code (python, julia, javascript, c, fortran, rust) + conservation checks"),
        ("learn", "recover prior successes and write proposed laws to a new directory"),
    ]:
        p = actions.add_parser(command, help=help_text)
        p.add_argument("source", type=Path, help="AC file" + (
            " or a learned directory" if command in {"run", "compile", "probe", "audit", "diff", "codegen"} else ""))
        if command == "codegen":
            p.add_argument("--lang", choices=SUPPORTED_LANGUAGES, default="python", help="target language (default: python)")
            p.add_argument("--with-tests", action="store_true", help="append runnable witness, empty-space pole, knee, and conservation-mutation self-tests (all 6 languages)")
            p.add_argument("--json", action="store_true", help="emit JSON wrapper with domain, invariant count, and code")
        if command == "diff":
            p.add_argument("revised_source", type=Path, help="Revised AC file or learned directory to compare against source")
            p.add_argument("--limit", type=int, default=6, help="maximum empty-space probes to return")
            p.add_argument("--json", action="store_true", help="emit machine-readable JSON diff payload")
        if command == "learn":
            p.add_argument("--base", type=int, required=True, help="number of laws before the revision")
            p.add_argument("--evidence", type=Path, required=True, help="JSON array of inputs and expected records")
            p.add_argument("--output", type=Path, required=True, help="new, private directory")
            p.add_argument("--limit", type=int, default=128, help="maximum proposals before aborting")
        if command in {"run", "compile", "probe", "audit"}:
            p.add_argument("--base", type=int, help="continue from this law count")
            p.add_argument("--revised", type=int, help="end of revised laws, before generated criteria")
        if command == "run":
            p.add_argument("inputs", help="JSON object with domain fields")
            p.add_argument("--explain", action="store_true",
                           help="separate verified fields, predictions and unknowns")
            p.add_argument("--verified-only", action="store_true",
                           help="fail unless all outputs match declared examples for this input")
        if command == "matrix":
            p.add_argument("--json", action="store_true", help="include generated programs and all counts")
        if command in {"probe", "audit"}:
            p.add_argument("--prior-laws", type=int, help="compare against this prefix law count to find distinguishing witnesses")
            p.add_argument("--limit", type=int, default=6 if command == "audit" else 8, help="maximum empty-space probes to return")
        if command == "audit":
            p.add_argument("--json", action="store_true", help="emit machine-readable JSON audit payload")
    return parser


def _load_source(path, base=None, revised=None):
    if path.is_dir():
        if base is not None or revised is not None:
            raise ValueError("a learned directory already specifies its release boundaries")
        meta = json.loads(_read(path / "manifest.json"))
        if not isinstance(meta, dict) or meta.get("format") != "prism-ac-1":
            raise ValueError("invalid AC manifest")
        text = _read(path / "proposed.ac")
        if _hash(text) != meta.get("source_sha256"):
            raise ValueError("proposed AC has changed since verification")
        base, revised = meta.get("base"), meta.get("revised")
        if type(base) is not int or type(revised) is not int:
            raise ValueError("invalid AC release boundaries")
        program = replay(text, base, revised)
        if _hash(_dump(program)) != meta.get("program_sha256"):
            raise ValueError("generated program differs from the verified candidate")
        domain, laws = parse(text)
        return domain, program, laws
    text = _read(path)
    domain, laws = parse(text)
    if revised is not None:
        if base is None:
            raise ValueError("--revised requires --base")
        return domain, replay(text, base, revised), laws
    if base is not None:
        return domain, continue_from(text, base)["versions"][-1]["program"], laws
    return domain, compile_release(laws), laws


def _program(args):
    _, program, laws = _load_source(args.source, args.base, args.revised)
    return program, laws


def _learn(args):
    text, evidence = _read(args.source), _read(args.evidence)
    result = learn(text, _records(evidence), args.base, limit=args.limit)
    source, program = result.pop("source"), result.pop("program")
    if replay(source, args.base, result["revised"]) != program:
        raise ValueError("the proposed criteria do not reproduce the candidate")
    payload = _dump(program)
    manifest = dict(result, format="prism-ac-1", evidence_sha256=_hash(evidence),
                    source_sha256=_hash(source), program_sha256=_hash(payload))
    dest = args.output
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, body in (("proposed.ac", source), ("program.json", payload),
                       ("manifest.json", _dump(manifest))):
        with (dest/name).open("x", encoding="utf-8", newline="") as f:
            f.write(body)
    _emit(dict(output=str(dest), proposals=result["proposals"], recovered=result["recovered"],
               cases=result["cases"], **result["trace"][-1]))


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.action == "check":
            domain, laws = parse(_read(args.source))
            _, rows = combine(laws)
            _emit(dict(domain=domain, laws=len(laws), records=len(rows)))
        elif args.action == "observations":
            _, laws = parse(_read(args.source))
            _emit([{side: _values(values) for side, values in row.items()}
                   for row in observations(laws)])
        elif args.action == "matrix":
            history = series(_read(args.source))
            if args.json:
                _emit(history)
            else:
                versions = history["versions"]
                print("release", "added", *(v["law"] for v in versions), sep="\t")
                for v in versions:
                    print(v["index"], v["law"], *(f"{a}/{b}" for a,b in v["scores"]), sep="\t")
        elif args.action == "probe":
            text = _read(args.source / "proposed.ac") if args.source.is_dir() else _read(args.source)
            domain, _ = parse(text)
            program, laws = _program(args)
            prior = None
            if args.prior_laws is not None:
                if not 1 <= args.prior_laws < len(laws):
                    raise ValueError(f"--prior-laws must satisfy 1 <= n < {len(laws)}")
                prior = compile_release(laws[:args.prior_laws])
            probes = probe_empty_space(program, laws, prior=prior, limit=args.limit)
            _emit(dict(domain=domain, laws=len(laws), prior_laws=args.prior_laws, probes=probes))
        elif args.action == "audit":
            text = _read(args.source / "proposed.ac") if args.source.is_dir() else _read(args.source)
            domain, _ = parse(text)
            program, laws = _program(args)
            comp = rule_compression(program, laws)
            prior = None
            if args.prior_laws is not None:
                if not 1 <= args.prior_laws < len(laws):
                    raise ValueError(f"--prior-laws must satisfy 1 <= n < {len(laws)}")
                prior = compile_release(laws[:args.prior_laws])
            probes = probe_empty_space(program, laws, prior=prior, limit=args.limit)
            invs = output_invariants(program, laws)
            formulas = {k: formula(r) for k, r in sorted(program["outputs"].items())}
            payload = dict(
                domain=domain,
                source_sha256=_hash(text)[:16],
                laws=len(laws),
                records=comp["total_records"],
                formulas=formulas,
                compression=comp,
                invariants=invs,
                probes=probes,
            )
            if args.json:
                _emit(payload)
            else:
                print(f"PRISM AC AUDIT | domain={domain} | laws={len(laws)} | records={comp['total_records']} | sha256={payload['source_sha256']}")
                print("Formulas & MDL Compression:")
                for k, form_str in formulas.items():
                    st = comp["outputs"][k]
                    print(f"  {k:18s} [{st['form']:10s} | {st['posture']:16s} | {st['compression_ratio']:5.1f}x] = {form_str}")
                if invs:
                    print(f"Cross-Output Conservation Laws ({len(invs)}):")
                    for inv in invs:
                        kind = inv.get("kind")
                        dom_tag = (
                            "Z-lattice, " if kind == "lattice_conservation"
                            else ("bool-partition, " if kind == "boolean_partition"
                                  else ("quadratic, " if kind == "quadratic_conservation"
                                        else ("product, " if kind == "product_conservation" else "")))
                        )
                        print(f"  {inv['equation']}   [{dom_tag}verified={inv['verified_rows']}, empty_checked={inv['empty_space_checked']}]")
                print(f"Empty-Space Probes (top {len(probes)}):")
                for pr in probes:
                    inp = ", ".join(f"{k}={v}" for k, v in pr["inputs"].items())
                    pred = ", ".join(f"{k}={v}" for k, v in pr["predicted"].items()) or "∅"
                    tags = []
                    if pr.get("distinguishes"):
                        tags.append("DISTINGUISHING")
                    if pr.get("unknown_holes"):
                        tags.append("POLE:" + ",".join(pr["unknown_holes"]))
                    if pr.get("sign_inversions"):
                        tags.append("SIGN_FLIP:" + ",".join(pr["sign_inversions"]))
                    if pr.get("rank_raisers"):
                        tags.append("RANK+:" + ",".join(pr["rank_raisers"]))
                    tag_s = f"  [{' | '.join(tags)}]" if tags else ""
                    print(f"  [{pr['kind']:14s}] {{{inp}}} -> {{{pred}}}{tag_s}")
        elif args.action == "diff":
            old_dom, old_prog, old_laws = _load_source(args.source)
            new_dom, new_prog, new_laws = _load_source(args.revised_source)
            rep = diff_releases(old_prog, old_laws, new_prog, new_laws, limit=args.limit)
            payload = dict(old_domain=old_dom, new_domain=new_dom, **rep)
            if args.json:
                _emit(payload)
            else:
                f = rep["formulas"]
                invs = rep["invariants"]
                comp = rep["compression"]
                print(
                    f"PRISM AC DIFF | {old_dom} -> {new_dom} | "
                    f"+{len(f['added'])} -{len(f['removed'])} ~{len(f['changed'])} ={len(f['unchanged'])} | "
                    f"nodes {comp['old_nodes']}->{comp['new_nodes']}"
                )
                for k, v in f["added"].items():
                    print(f"  + {k:18s} = {v}")
                for k, v in f["removed"].items():
                    print(f"  - {k:18s} = {v}")
                for k, pair in f["changed"].items():
                    print(f"  ~ {k:18s}: {pair['old']}  -->  {pair['new']}")
                if invs["lost"] or invs["gained"]:
                    print("Conservation Law Delta:")
                    for eq in invs["lost"]:
                        print(f"  [LOST !]   {eq}")
                    for eq in invs["gained"]:
                        print(f"  [GAINED +] {eq}")
                elif invs["new"]:
                    print(f"Conservation Laws: ALL {len(invs['new'])} PRESERVED")
                if rep["broken_prior_expectations"]:
                    print(f"Broken Prior Expectations ({len(rep['broken_prior_expectations'])}):")
                    for b in rep["broken_prior_expectations"][:4]:
                        inp = ", ".join(f"{k}={v}" for k, v in b["inputs"].items())
                        print(f"  [DRIFT !] {b['output']} at {{{inp}}}: old={b['expected_old']} -> new={b['got_new']}")
                dist = [pr for pr in rep["probes"] if pr.get("distinguishes")]
                if dist:
                    print(f"Distinguishing Empty-Space Witnesses ({len(dist)}):")
                    for pr in dist:
                        inp = ", ".join(f"{k}={v}" for k, v in pr["inputs"].items())
                        div = ", ".join(
                            f"{k}: {d['prior']} -> {d['current']}"
                            for k, d in sorted((pr.get("divergent") or {}).items())
                        )
                        print(f"  [{pr['kind']:14s}] {{{inp}}}  ({div})")
        elif args.action == "codegen":
            from .codegen import _is_c_supported_rule, _is_supported_rule

            dom, program, laws = _load_source(args.source)
            invs = output_invariants(program, laws)
            outputs_map = program.get("outputs") or {}
            pred = _is_c_supported_rule if args.lang in ("c", "fortran", "rust") else _is_supported_rule
            emitted_outs = sorted(k for k, r in outputs_map.items() if pred(r))
            omitted_outs = sorted(k for k, r in outputs_map.items() if not pred(r))
            if args.with_tests and (not emitted_outs or any(r.get("form") == "select" for r in outputs_map.values())):
                raise ValueError(
                    f"codegen --with-tests cannot verify unsupported outputs for {args.lang}: {', '.join(omitted_outs or ['<none>'])}"
                )
            probes = probe_empty_space(program, laws, limit=12) if args.with_tests else None
            code = emit_code(
                program,
                dom,
                language=args.lang,
                invariants=invs,
                with_tests=bool(args.with_tests),
                laws=laws if args.with_tests else None,
                probes=probes,
            )
            if args.json:
                _emit({
                    "domain": dom,
                    "language": args.lang,
                    "outputs": len(outputs_map),
                    "emitted_outputs": len(emitted_outs),
                    "omitted_outputs": omitted_outs,
                    "invariants": len(invs),
                    "code": code,
                })
            else:
                print(code, end="")
        elif args.action == "learn":
            _learn(args)
        elif args.action == "compile":
            _emit(_program(args)[0])
        elif args.action == "run":
            program, laws = _program(args)
            report = assess(program, _records(args.inputs), laws)
            missing, predicted = report["unknown"], sorted(report["predicted"])
            if args.verified_only and (missing or predicted):
                raise ValueError("unverified outputs: " + ", ".join(sorted(missing + predicted)))
            if args.explain:
                _emit({"verified": _values(report["verified"]),
                       "predicted": _values(report["predicted"]), "unknown": missing})
            else:
                if missing:
                    raise ValueError("no prediction for " + ", ".join(missing))
                if predicted:
                    print("prism ac run — predicted beyond declared examples: " +
                          ", ".join(predicted), file=sys.stderr)
                _emit(_values({**report["verified"], **report["predicted"]}))
        return 0
    except (ValueError, ArithmeticError, OSError, RecursionError) as exc:
        print(f"prism ac {args.action} — {exc}", file=sys.stderr)
        return 1
