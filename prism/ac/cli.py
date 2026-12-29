"""Local CLI. The only commands that write files are learn, init --output, and hindsight record."""
from __future__ import annotations

import argparse
import codecs
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
import sys

from prism._safe_io import safe_read_regular_file
from .blueprint import write_new_blueprint_file
from .hindsight import MAX_RECORD_BYTES
from . import (
    BUILTIN_SCARS,
    SUPPORTED_LANGUAGES,
    TOPOLOGIES,
    advise_ac,
    assess,
    blueprint_from_python,
    blueprint_from_topology,
    combine,
    compile_release,
    continue_from,
    diagnose_ac,
    diff_releases,
    emit_code,
    explain_term,
    format_advise_spotlight,
    format_doctor_report,
    format_doctor_spotlight,
    format_explain,
    format_harvest_report,
    format_map_report,
    formula,
    harvest_patterns,
    learn,
    load_ledger,
    map_ac,
    observations,
    output_invariants,
    parse,
    parse_domains,
    probe_empty_space,
    record_scar,
    replay,
    rule_compression,
    serial,
    series,
    verify_scar,
)


def _read(path):
    text, _, error = safe_read_regular_file(path, strict_utf8=True, follow_symlink=True)
    if text is None:
        raise ValueError(error or f"cannot read {path}")
    return text.removeprefix("\ufeff")


def _dump(value):
    return json.dumps(value, default=serial, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _write_stdout(text: str) -> None:
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        try:
            safe = text.encode(enc, errors="backslashreplace").decode(enc, errors="strict")
        except LookupError:
            safe = text.encode("ascii", errors="backslashreplace").decode("ascii", errors="strict")
        sys.stdout.write(safe)


def _write_pr_snippet(snippet: str, scar: dict, ledger_path: Path) -> None:
    enc = getattr(sys.stdout, "encoding", None)
    is_utf8 = isinstance(sys.stdout, io.StringIO)
    if not is_utf8 and isinstance(enc, str) and enc:
        try:
            is_utf8 = codecs.lookup(enc).name == "utf-8"
        except LookupError:
            is_utf8 = False
    if is_utf8:
        try:
            snippet.encode("utf-8", errors="strict")
        except UnicodeEncodeError:
            pass
        else:
            sys.stdout.write(snippet)
            return
    for ln in snippet.splitlines():
        if ln.startswith(("#", "-")):
            _write_stdout(ln + "\n")
    ascii_json = json.dumps(
        scar,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    if len(ascii_json.encode("utf-8")) <= MAX_RECORD_BYTES:
        sys.stdout.write(f"```json\n{ascii_json}\n```\n")
    else:
        _write_stdout(
            f"(ASCII-escaped JSONL exceeds {MAX_RECORD_BYTES}-byte record cap; "
            f"read the compact UTF-8 record directly from {ledger_path})\n"
        )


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
        ("doctor", "self-healing multi-domain diagnostic: rewrite hints, 1-hop axis sensitivity, smells, and hole stubs"),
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
            " or a learned directory" if command in {"run", "compile", "probe", "audit", "diff", "codegen", "doctor"} else ""))
        p.add_argument("--domain", default=None, help="select one domain from a multi-domain .ac file")
        if command == "doctor":
            p.add_argument("--strict", action="store_true", help="exit 1 on WARN findings in addition to FAIL")
            p.add_argument("--emit-stubs", action="store_true", help="print copy-pasteable law stubs for empty-space probes")
            p.add_argument("--spotlight", action="store_true", help="print compact 1-spotlight summary (<= 120 tokens)")
            p.add_argument("--limit", type=int, default=6, help="maximum empty-space probes per domain")
            p.add_argument("--json", action="store_true", help="emit machine-readable JSON doctor report")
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

    p_adv = actions.add_parser("advise", help="emit a compact before-line-1 pre-flight hindsight card")
    p_adv.add_argument("--topology", default="all", help="contract topology filter (default: all)")
    p_adv.add_argument("--file", type=Path, default=None, help="optional draft .ac file to rank live catches first")
    p_adv.add_argument("--domain", default=None, help="optional domain inside --file")
    p_adv.add_argument("--ledger", type=Path, default=None, help="optional prism-ac-scar-v1 JSONL ledger path")
    p_adv.add_argument("--limit", type=int, default=7, help="maximum scars to include (default: 7)")
    p_adv.add_argument("--max-tokens", type=int, default=450, help="token budget ceiling for card_text (default: 450)")
    p_adv.add_argument("--spotlight", action="store_true", help="print compact 1-spotlight card (<= 150 tokens)")
    p_adv.add_argument("--json", action="store_true", help="emit machine-readable JSON advice payload")

    p_hs = actions.add_parser("hindsight", help="verify, record, or harvest prism-ac-scar-v1 hindsight scars")
    hs_actions = p_hs.add_subparsers(dest="hindsight_action", required=True)

    p_hv = hs_actions.add_parser("verify", help="mechanically verify built-in and optional ledger scars")
    p_hv.add_argument("--ledger", type=Path, default=None, help="optional prism-ac-scar-v1 JSONL ledger to verify")
    p_hv.add_argument("--json", action="store_true", help="emit machine-readable JSON verification report")

    p_hr = hs_actions.add_parser("record", help="diff before/after .ac files and atomically record a scar")
    p_hr.add_argument("--before", type=Path, required=True, help="failing or smell-bearing .ac file")
    p_hr.add_argument("--after", type=Path, required=True, help="fixed .ac file")
    p_hr.add_argument("--title", required=True, help="short single-line scar title")
    p_hr.add_argument("--rule", required=True, help="crisp before-line-1 preflight rule")
    p_hr.add_argument("--ledger", type=Path, required=True, help="JSONL scar ledger file path")
    p_hr.add_argument("--id", dest="scar_id", default=None, help="optional slug id (default: slugified title)")
    p_hr.add_argument("--topology", default="all", help="scar topology (default: auto-inferred from after.ac)")
    p_hr.add_argument("--tags", default="", help="comma-separated tag slugs")
    p_hr.add_argument("--symptom", default=None, help="optional single-line symptom description")
    p_hr.add_argument("--provenance", default="local", help="short citation (repo/volume/ledger/commit)")
    p_hr.add_argument("--allow-unverified", action="store_true", help="allow recording an epistemic/prose catch with no doctor delta")
    p_hr.add_argument("--json", action="store_true", help="emit machine-readable JSON result")

    p_hh = hs_actions.add_parser("harvest", help="read-only corpus pattern harvest over .ac files or folders")
    p_hh.add_argument("paths", nargs="+", type=Path, help=".ac file(s) or directory tree(s) to scan")
    p_hh.add_argument("--max-files", type=int, default=256, help="maximum .ac files to analyze (default: 256)")
    p_hh.add_argument("--json", action="store_true", help="emit machine-readable JSON harvest report")

    p_init = actions.add_parser("init", help="scaffold a Round-1-clean .ac blueprint from a topology or Python file")
    init_src = p_init.add_mutually_exclusive_group(required=True)
    init_src.add_argument(
        "--topology",
        default=None,
        help=f"topology or alias ({', '.join(TOPOLOGIES)}, bool_cube, numeric_law, categorical_dispatch, multi_domain, knowledge_contract)",
    )
    init_src.add_argument("--from-python", dest="from_python", type=Path, default=None, help="Python file to extract guard/parameter axes from")
    p_init.add_argument("--symbol", default=None, help="function or Class.method name to scaffold (with --from-python)")
    p_init.add_argument("--domain", default=None, help="override generated .ac domain name")
    p_init.add_argument("--axes", default=None, help="comma-separated custom axis names (with --topology)")
    p_init.add_argument("--ledger", type=Path, default=None, help="optional prism-ac-scar-v1 JSONL ledger for hindsight header rules")
    p_init.add_argument("--output", type=str, default=None, help="new .ac file path to write exclusively (never overwrites)")
    p_init.add_argument("--json", action="store_true", help="emit machine-readable JSON blueprint payload")

    p_map = actions.add_parser("map", help="top-down root-first orientation over 1 .ac file or a folder fleet (<= 350 tokens)")
    p_map.add_argument("paths", nargs="+", type=Path, help=".ac file(s) or directory tree(s) to map")
    p_map.add_argument("--bin", dest="bin_name", default=None, help="unpack one health bin (broken, needs-fix, open-numeric, clean-rules) or shape bin (gates, tables, formulas, multi)")
    p_map.add_argument("--expand", default=None, help="unpack one specific domain or file::domain")
    p_map.add_argument("--spotlight", default=None, help="pin the Level-0 spotlight to a specific domain or doctor code")
    p_map.add_argument("--max-files", type=int, default=256, help="maximum .ac files to scan (default: 256)")
    p_map.add_argument("--limit", type=int, default=12, help="maximum rows to show in --bin mode (default: 12)")
    p_map.add_argument("--max-tokens", type=int, default=350, help="token budget ceiling for Level-0 map (default: 350)")
    p_map.add_argument("--json", action="store_true", help="emit machine-readable JSON atlas payload")

    p_exp = actions.add_parser("explain", help="plain-English CONVEY glossary for .ac concepts, shapes, doctor checks, and 4-color spectrum")
    p_exp.add_argument("term", nargs="?", default=None, help="optional category (basics, shapes, checks, workflow) or term/doctor code")
    p_exp.add_argument("--json", action="store_true", help="emit machine-readable JSON explanation payload")
    return parser


def _load_learned_dir(path, base=None, revised=None, domain_filter=None):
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
    if domain_filter is not None and domain_filter != domain:
        raise ValueError(f"unknown domain {domain_filter!r} (available: {domain})")
    return domain, program, laws, text


def _select_domain_texts(text, domain_filter=None, *, require_single=False):
    doms = parse_domains(text)
    if domain_filter is not None:
        if domain_filter not in doms:
            raise ValueError(f"unknown domain {domain_filter!r} (available: {', '.join(doms)})")
        return {domain_filter: doms[domain_filter]}, False
    if len(doms) > 1 and require_single:
        raise ValueError(
            f"multi-domain file ({len(doms)} domains): pass --domain <name> (available: {', '.join(doms)})"
        )
    return doms, len(doms) > 1


def _compile_domain_text(text, base=None, revised=None):
    domain, laws = parse(text)
    if revised is not None:
        if base is None:
            raise ValueError("--revised requires --base")
        return domain, replay(text, base, revised), laws
    if base is not None:
        return domain, continue_from(text, base)["versions"][-1]["program"], laws
    return domain, compile_release(laws), laws


def _load_source(path, base=None, revised=None, domain_filter=None):
    if path.is_dir():
        domain, program, laws, _ = _load_learned_dir(path, base=base, revised=revised, domain_filter=domain_filter)
        return domain, program, laws
    text = _read(path)
    selected, _ = _select_domain_texts(text, domain_filter, require_single=True)
    _, dsrc = next(iter(selected.items()))
    return _compile_domain_text(dsrc, base=base, revised=revised)


def _load_optional_domain(path, domain_name):
    """Extract and compile ONLY *domain_name* from *path* without compiling sibling domains."""
    if path.is_dir():
        dom, prog, laws, _ = _load_learned_dir(path)
        if dom == domain_name:
            return prog, laws, [dom]
        return None, None, [dom]
    doms = parse_domains(_read(path))
    if domain_name in doms:
        _, prog, laws = _compile_domain_text(doms[domain_name])
        return prog, laws, list(doms)
    return None, None, list(doms)


def _load_source_entries(path, base=None, revised=None, domain_filter=None, *, prior_laws=None):
    """Return ``(entries, is_multi)`` where each entry is ``(domain, program, laws, source_text)``."""
    if path.is_dir():
        return [_load_learned_dir(path, base=base, revised=revised, domain_filter=domain_filter)], False
    text = _read(path)
    selected, is_multi = _select_domain_texts(text, domain_filter, require_single=False)
    if is_multi and (base is not None or revised is not None or prior_laws is not None):
        raise ValueError(
            f"--base/--revised/--prior-laws require --domain on multi-domain files (available: {', '.join(selected)})"
        )
    entries = []
    for _, dsrc in selected.items():
        dom, prog, laws = _compile_domain_text(dsrc, base=base, revised=revised)
        entries.append((dom, prog, laws, dsrc))
    return entries, is_multi


def _build_audit_payload(domain, text, program, laws, *, prior_laws=None, limit=6):
    comp = rule_compression(program, laws)
    prior = None
    if prior_laws is not None:
        if not 1 <= prior_laws < len(laws):
            raise ValueError(f"--prior-laws must satisfy 1 <= n < {len(laws)}")
        prior = compile_release(laws[:prior_laws])
    probes = probe_empty_space(program, laws, prior=prior, limit=limit)
    invs = output_invariants(program, laws)
    formulas = {k: formula(r) for k, r in sorted(program["outputs"].items())}
    return dict(
        domain=domain,
        source_sha256=_hash(text)[:16],
        laws=len(laws),
        records=comp["total_records"],
        formulas=formulas,
        compression=comp,
        invariants=invs,
        probes=probes,
    )


def _print_audit_text(payload):
    comp = payload["compression"]
    invs = payload["invariants"]
    probes = payload["probes"]
    formulas = payload["formulas"]
    print(
        f"PRISM AC AUDIT | domain={payload['domain']} | laws={payload['laws']} | "
        f"records={payload['records']} | sha256={payload['source_sha256']}"
    )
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


def _print_diff_text(old_dom, new_dom, rep):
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


def _learn(args):
    raw_text, evidence = _read(args.source), _read(args.evidence)
    selected, _ = _select_domain_texts(raw_text, args.domain, require_single=True)
    _, text = next(iter(selected.items()))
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
        with (dest / name).open("x", encoding="utf-8", newline="") as f:
            f.write(body)
    _emit(dict(output=str(dest), proposals=result["proposals"], recovered=result["recovered"],
               cases=result["cases"], **result["trace"][-1]))


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.action == "check":
            selected, is_multi = _select_domain_texts(_read(args.source), args.domain, require_single=False)
            if not is_multi:
                _, dsrc = next(iter(selected.items()))
                domain, laws = parse(dsrc)
                _, rows = combine(laws)
                _emit(dict(domain=domain, laws=len(laws), records=len(rows)))
            else:
                per_dom = {}
                total_laws = 0
                total_records = 0
                for _, dsrc in selected.items():
                    domain, laws = parse(dsrc)
                    _, rows = combine(laws)
                    per_dom[domain] = dict(domain=domain, laws=len(laws), records=len(rows))
                    total_laws += len(laws)
                    total_records += len(rows)
                _emit(dict(
                    multi_domain=True,
                    domain_count=len(per_dom),
                    laws=total_laws,
                    records=total_records,
                    domains=per_dom,
                ))
        elif args.action == "doctor":
            if args.source.is_dir():
                _, _, _, text = _load_learned_dir(args.source)
            else:
                text = _read(args.source)
            report = diagnose_ac(text, domain=args.domain, probe_limit=args.limit)
            if args.json:
                _emit(report)
            elif args.spotlight:
                _write_stdout(format_doctor_spotlight(report, source_label=str(args.source)))
            else:
                sys.stdout.write(format_doctor_report(report, emit_stubs=args.emit_stubs))
            if report["verdict"] == "FAIL" or (args.strict and report["verdict"] == "WARN"):
                return 1
            return 0
        elif args.action == "observations":
            selected, is_multi = _select_domain_texts(_read(args.source), args.domain, require_single=False)
            if not is_multi:
                _, dsrc = next(iter(selected.items()))
                _, laws = parse(dsrc)
                _emit([{side: _values(values) for side, values in row.items()}
                       for row in observations(laws)])
            else:
                per_dom = {}
                for dname, dsrc in selected.items():
                    _, laws = parse(dsrc)
                    per_dom[dname] = [{side: _values(values) for side, values in row.items()}
                                      for row in observations(laws)]
                _emit(dict(multi_domain=True, domains=per_dom))
        elif args.action == "matrix":
            selected, is_multi = _select_domain_texts(_read(args.source), args.domain, require_single=False)
            if not is_multi:
                _, dsrc = next(iter(selected.items()))
                history = series(dsrc)
                if args.json:
                    _emit(history)
                else:
                    versions = history["versions"]
                    print("release", "added", *(v["law"] for v in versions), sep="\t")
                    for v in versions:
                        print(v["index"], v["law"], *(f"{a}/{b}" for a, b in v["scores"]), sep="\t")
            else:
                histories = {dname: series(dsrc) for dname, dsrc in selected.items()}
                if args.json:
                    _emit(dict(multi_domain=True, domains=histories))
                else:
                    for idx, (dname, history) in enumerate(histories.items()):
                        if idx:
                            print()
                        print(f"# domain {dname}")
                        versions = history["versions"]
                        print("release", "added", *(v["law"] for v in versions), sep="\t")
                        for v in versions:
                            print(v["index"], v["law"], *(f"{a}/{b}" for a, b in v["scores"]), sep="\t")
        elif args.action == "probe":
            entries, is_multi = _load_source_entries(
                args.source,
                base=args.base,
                revised=args.revised,
                domain_filter=args.domain,
                prior_laws=args.prior_laws,
            )
            if not is_multi:
                domain, program, laws, _ = entries[0]
                prior = None
                if args.prior_laws is not None:
                    if not 1 <= args.prior_laws < len(laws):
                        raise ValueError(f"--prior-laws must satisfy 1 <= n < {len(laws)}")
                    prior = compile_release(laws[:args.prior_laws])
                probes = probe_empty_space(program, laws, prior=prior, limit=args.limit)
                _emit(dict(domain=domain, laws=len(laws), prior_laws=args.prior_laws, probes=probes))
            else:
                per_dom = {}
                for domain, program, laws, _ in entries:
                    probes = probe_empty_space(program, laws, prior=None, limit=args.limit)
                    per_dom[domain] = dict(domain=domain, laws=len(laws), prior_laws=None, probes=probes)
                _emit(dict(multi_domain=True, domains=per_dom))
        elif args.action == "audit":
            entries, is_multi = _load_source_entries(
                args.source,
                base=args.base,
                revised=args.revised,
                domain_filter=args.domain,
                prior_laws=args.prior_laws,
            )
            if not is_multi:
                domain, program, laws, text = entries[0]
                payload = _build_audit_payload(
                    domain, text, program, laws, prior_laws=args.prior_laws, limit=args.limit
                )
                if args.json:
                    _emit(payload)
                else:
                    _print_audit_text(payload)
            else:
                per_dom = {}
                total_laws = 0
                total_records = 0
                for domain, program, laws, text in entries:
                    payload = _build_audit_payload(
                        domain, text, program, laws, prior_laws=None, limit=args.limit
                    )
                    per_dom[domain] = payload
                    total_laws += payload["laws"]
                    total_records += payload["records"]
                if args.json:
                    _emit(dict(
                        multi_domain=True,
                        domain_count=len(per_dom),
                        laws=total_laws,
                        records=total_records,
                        domains=per_dom,
                    ))
                else:
                    for idx, payload in enumerate(per_dom.values()):
                        if idx:
                            print()
                        _print_audit_text(payload)
        elif args.action == "diff":
            if args.domain is not None:
                d = args.domain
                old_prog, old_laws, old_avail = _load_optional_domain(args.source, d)
                new_prog, new_laws, new_avail = _load_optional_domain(args.revised_source, d)
                if old_prog is None and new_prog is None:
                    avail = sorted(set(old_avail) | set(new_avail))
                    raise ValueError(f"unknown domain {d!r} (available: {', '.join(avail)})")
                if old_prog is not None and new_prog is not None:
                    rep = diff_releases(old_prog, old_laws, new_prog, new_laws, limit=args.limit)
                    payload = dict(old_domain=d, new_domain=d, **rep)
                    if args.json:
                        _emit(payload)
                    else:
                        _print_diff_text(d, d, rep)
                else:
                    added_domains = [d] if new_prog is not None else []
                    removed_domains = [d] if old_prog is not None else []
                    if args.json:
                        _emit(dict(
                            multi_domain=True,
                            added_domains=added_domains,
                            removed_domains=removed_domains,
                            domains={},
                        ))
                    else:
                        print(
                            f"PRISM AC DIFF (multi-domain) | +{len(added_domains)} -{len(removed_domains)} common=0"
                        )
                        for ad in added_domains:
                            print(f"  + domain {ad}")
                        for rd in removed_domains:
                            print(f"  - domain {rd}")
            else:
                old_entries, old_multi = _load_source_entries(args.source)
                new_entries, new_multi = _load_source_entries(args.revised_source)
                if not old_multi and not new_multi:
                    old_dom, old_prog, old_laws, _ = old_entries[0]
                    new_dom, new_prog, new_laws, _ = new_entries[0]
                    rep = diff_releases(old_prog, old_laws, new_prog, new_laws, limit=args.limit)
                    payload = dict(old_domain=old_dom, new_domain=new_dom, **rep)
                    if args.json:
                        _emit(payload)
                    else:
                        _print_diff_text(old_dom, new_dom, rep)
                else:
                    old_map = {dom: (prog, laws) for dom, prog, laws, _ in old_entries}
                    new_map = {dom: (prog, laws) for dom, prog, laws, _ in new_entries}
                    added_domains = [d for d in new_map if d not in old_map]
                    removed_domains = [d for d in old_map if d not in new_map]
                    common_domains = [d for d in new_map if d in old_map]
                    dom_diffs = {}
                    for d in common_domains:
                        old_prog, old_laws = old_map[d]
                        new_prog, new_laws = new_map[d]
                        rep = diff_releases(old_prog, old_laws, new_prog, new_laws, limit=args.limit)
                        dom_diffs[d] = dict(old_domain=d, new_domain=d, **rep)
                    if args.json:
                        _emit(dict(
                            multi_domain=True,
                            added_domains=added_domains,
                            removed_domains=removed_domains,
                            domains=dom_diffs,
                        ))
                    else:
                        print(
                            f"PRISM AC DIFF (multi-domain) | +{len(added_domains)} -{len(removed_domains)} "
                            f"common={len(common_domains)}"
                        )
                        for d in added_domains:
                            print(f"  + domain {d}")
                        for d in removed_domains:
                            print(f"  - domain {d}")
                        for d, rep in dom_diffs.items():
                            print()
                            _print_diff_text(d, d, rep)
        elif args.action == "codegen":
            from .codegen import _is_c_supported_rule, _is_supported_rule

            dom, program, laws = _load_source(args.source, domain_filter=args.domain)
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
        elif args.action == "advise":
            if args.domain is not None and args.file is None:
                raise ValueError("--domain requires --file")
            draft_text = None
            if args.file is not None:
                if args.file.is_dir():
                    _, _, _, draft_text = _load_learned_dir(args.file)
                else:
                    draft_text = _read(args.file)
            report = advise_ac(
                topology=args.topology,
                text=draft_text,
                domain=args.domain,
                ledger_path=args.ledger,
                limit=args.limit,
                max_tokens=args.max_tokens,
            )
            if args.json:
                _emit(report)
            elif args.spotlight:
                _write_stdout(format_advise_spotlight(report))
            else:
                _write_stdout(report["card_text"])
            return 0
        elif args.action == "hindsight":
            if args.hindsight_action == "verify":
                scars = list(BUILTIN_SCARS)
                if args.ledger is not None:
                    scars.extend(load_ledger(args.ledger, allow_missing=False))
                results = [verify_scar(sc) for sc in scars]
                failed = [r for r in results if not r["ok"]]
                payload = {
                    "ok": not failed,
                    "total": len(results),
                    "passed": len(results) - len(failed),
                    "failed": len(failed),
                    "results": results,
                }
                if args.json:
                    _emit(payload)
                else:
                    _write_stdout(
                        f"PRISM AC HINDSIGHT VERIFY | ok={payload['ok']} | "
                        f"passed={payload['passed']}/{payload['total']}\n"
                    )
                    for r in failed:
                        _write_stdout(f"  [FAIL] {r['id']}: {'; '.join(r['errors'])}\n")
                return 0 if payload["ok"] else 1
            if args.hindsight_action == "record":
                before_text = _read(args.before)
                after_text = _read(args.after)
                tags = [t.strip() for t in args.tags.split(",") if t.strip()]
                res = record_scar(
                    before_text=before_text,
                    after_text=after_text,
                    title=args.title,
                    preflight_rule=args.rule,
                    ledger_path=args.ledger,
                    scar_id=args.scar_id,
                    topology=args.topology,
                    tags=tags,
                    symptom=args.symptom,
                    provenance=args.provenance,
                    allow_unverified=args.allow_unverified,
                )
                if args.json:
                    _emit(res)
                else:
                    status = "DUPLICATE (no-op)" if res["duplicate"] else "RECORDED"
                    _write_stdout(
                        f"PRISM AC HINDSIGHT RECORD | {status} | id={res['scar']['id']} | "
                        f"sha256={res['scar']['sha256'][:16]}\n"
                    )
                    _write_pr_snippet(res["pr_snippet"], res["scar"], args.ledger)
                return 0
            if args.hindsight_action == "harvest":
                rep = harvest_patterns(args.paths, max_files=args.max_files)
                if args.json:
                    _emit(rep)
                else:
                    _write_stdout(format_harvest_report(rep))
                return 0
        elif args.action == "init":
            if args.topology is not None:
                if args.symbol is not None:
                    raise ValueError("--symbol requires --from-python")
                axes_list = [a.strip() for a in args.axes.split(",")] if args.axes is not None else []
                rep = blueprint_from_topology(
                    args.topology,
                    domain=args.domain if args.domain is not None else "contract_check",
                    axes=axes_list,
                    ledger_path=args.ledger,
                )
            else:
                if args.axes is not None:
                    raise ValueError("--axes requires --topology")
                py_src = _read(args.from_python)
                rep = blueprint_from_python(
                    py_src,
                    symbol=args.symbol,
                    domain=args.domain,
                    ledger_path=args.ledger,
                )
            if args.output is not None:
                written = write_new_blueprint_file(args.output, rep["ac_text"])
                if args.json:
                    _emit({**rep, "output": str(written)})
                else:
                    _write_stdout(
                        f"PRISM AC INIT | wrote {written} | topology={rep['topology']} | "
                        f"verdict={rep['doctor']['verdict']}\n"
                    )
            elif args.json:
                _emit(rep)
            else:
                _write_stdout(rep["ac_text"])
            return 0
        elif args.action == "map":
            rep = map_ac(
                args.paths,
                bin_name=args.bin_name,
                expand=args.expand,
                spotlight=args.spotlight,
                max_files=args.max_files,
                limit=args.limit,
                max_tokens=args.max_tokens,
            )
            if args.json:
                _emit(rep)
            else:
                _write_stdout(format_map_report(rep, max_tokens=args.max_tokens))
            return 0
        elif args.action == "explain":
            rep = explain_term(args.term)
            if args.json:
                _emit(rep)
            else:
                _write_stdout(format_explain(rep))
            return 0 if rep.get("ok") else 1
        elif args.action == "learn":
            _learn(args)
        elif args.action == "compile":
            entries, is_multi = _load_source_entries(
                args.source, base=args.base, revised=args.revised, domain_filter=args.domain
            )
            if not is_multi:
                _emit(entries[0][1])
            else:
                _emit(dict(multi_domain=True, domains={dom: prog for dom, prog, _, _ in entries}))
        elif args.action == "run":
            _, program, laws = _load_source(
                args.source, base=args.base, revised=args.revised, domain_filter=args.domain
            )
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


if __name__ == "__main__":
    raise SystemExit(main())
