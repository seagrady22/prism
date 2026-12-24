"""Exact-rational code synthesis from compiled Prism `.ac` releases.

Emits standalone, pole-guarded, conservation-checked implementations (with optional
`--with-tests` witness, empty-space pole, guard-knee, and conservation-mutation
self-test harnesses) in all 6 languages:
  - `python`     : stdlib `fractions.Fraction` exact rational arithmetic
  - `julia`      : native `Rational{BigInt}` with Euclidean `fld`/`mod` + `@testset`
  - `javascript` : zero-dep `BigInt` exact rational arithmetic (`Q`) with floor `div`/`mod`
  - `c`          : strict ISO C11 (`-std=c11 -Wall -Wextra -Werror`) `int64_t` `PrismQ`
  - `fortran`    : compiler-enforced `pure` ISO Fortran 2008 (`-std=f2008 -Wall -Werror`)
  - `rust`       : `#![forbid(unsafe_code)]` Rust 2021 (`-D warnings`) `i128` `Option<Q>`

Zero third-party dependencies; acyclic child of `prism.ac.compiler`.
"""
from __future__ import annotations

from fractions import Fraction
import json
import re
from typing import Any, Mapping, Sequence

from .compiler import fields
from .syntax import combine

_SAFE_IDENT_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SUPPORTED_LANGUAGES = ("python", "julia", "javascript", "c", "fortran", "rust")


def _safe_ident(name: str, fallback: str = "domain") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(name or ""))
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"{fallback}_{cleaned}"
    return cleaned if _SAFE_IDENT_RX.match(cleaned) else fallback


def _frac_lit_py(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"Fraction({f.numerator}, {f.denominator})" if f.denominator != 1 else f"Fraction({f.numerator})"


def _frac_lit_jl(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"(big({f.numerator}) // big({f.denominator}))"


def _frac_lit_js(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"Q({f.numerator}n, {f.denominator}n)"


def _poly_py(terms: Sequence[Sequence[Any]]) -> str:
    if not terms:
        return "Fraction(0)"
    parts = []
    for c, names in terms:
        factors = [_frac_lit_py(c)] + [f"x[{k!r}]" for k in names]
        parts.append("(" + " * ".join(factors) + ")")
    return " + ".join(parts)


def _poly_jl(terms: Sequence[Sequence[Any]]) -> str:
    if not terms:
        return "(big(0) // big(1))"
    parts = []
    for c, names in terms:
        factors = [_frac_lit_jl(c)] + [f"x[{json.dumps(k)}]" for k in names]
        parts.append("(" + " * ".join(factors) + ")")
    return " + ".join(parts)


def _poly_js(terms: Sequence[Sequence[Any]]) -> str:
    if not terms:
        return "Q(0n, 1n)"
    parts = []
    for c, names in terms:
        expr = _frac_lit_js(c)
        for k in names:
            expr = f"qMul({expr}, x[{json.dumps(k)}])"
        parts.append(expr)
    acc = parts[0]
    for p in parts[1:]:
        acc = f"qAdd({acc}, {p})"
    return acc


def _is_supported_decision(rule: Mapping[str, Any]) -> bool:
    if rule.get("form") != "decision":
        return False
    prog = rule.get("program")
    if not isinstance(prog, Mapping) or prog.get("conflicts") or prog.get("single") is not None:
        return False
    tree = prog.get("tree")
    if not isinstance(tree, Mapping):
        return False
    stack = [tree]
    while stack:
        node = stack.pop()
        if "unknown" in node:
            continue
        if "test" in node:
            test = node["test"]
            if not (isinstance(test, Sequence) and len(test) == 3 and test[0] in ("given", "present", "numeric", "equals", "greater")):
                return False
            if test[0] == "equals" and not isinstance(test[2], (bool, int, float, Fraction, str, type(None))):
                return False
            branches = node.get("branches")
            if not (isinstance(branches, Sequence) and len(branches) == 2):
                return False
            stack.extend(branches)
        elif "emit" in node:
            if node.get("vector"):
                return False
            em = node["emit"]
            if not (isinstance(em, Sequence) and len(em) == 1 and isinstance(em[0], Sequence) and len(em[0]) == 2):
                return False
            op, val = em[0]
            if op == "literal":
                if not isinstance(val, (bool, int, float, Fraction, str, type(None))):
                    return False
            elif op != "copy":
                return False
        else:
            return False
    return True


def _is_supported_rule(rule: Mapping[str, Any]) -> bool:
    form = rule.get("form")
    if form in ("polynomial", "guarded", "rational", "piecewise", "minmax", "mod_affine", "div_affine", "remainder", "quotient"):
        return True
    if form == "predicate":
        return rule.get("op") in (
            "bool_and", "bool_or", "eq_zero", "ne_zero", "le_zero", "lt_zero",
            "abs_le", "abs_lt", "interval", "ge", "le",
        )
    if form == "dispatch":
        return True
    if form == "decision":
        return _is_supported_decision(rule)
    return False


# ---------------------------------------------------------------------------
# Python Codegen (stdlib fractions.Fraction)
# ---------------------------------------------------------------------------


def _py_decision_test(test: Sequence[Any]) -> str:
    op, key, arg = test
    if op == "given":
        return f"({key!r} in x)"
    if op == "present":
        return f"(x.get({key!r}) is not None)"
    if op == "numeric":
        return f"_is_num_like(x.get({key!r}))"
    if op == "greater":
        return f"(_is_num(x.get({key!r})) and _is_num(x.get({arg!r})) and x[{key!r}] > x[{arg!r}])"
    # op == "equals"
    if isinstance(arg, bool):
        return f"({key!r} in x and type(x[{key!r}]) is bool and x[{key!r}] is {arg!r})"
    if arg is None:
        return f"({key!r} in x and x[{key!r}] is None)"
    if isinstance(arg, (int, float, Fraction)):
        return f"(_is_num(x.get({key!r})) and x[{key!r}] == {_frac_lit_py(arg)})"
    return f"(type(x.get({key!r})) is str and x[{key!r}] == {arg!r})"


def _emit_py_decision_tree(name: str, node: Mapping[str, Any], indent: str) -> list[str]:
    if "unknown" in node:
        return [f"{indent}pass"]
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            return [f"{indent}if {val!r} in x:", f"{indent}    out[{name!r}] = x[{val!r}]"]
        lit = _frac_lit_py(val) if isinstance(val, (int, float, Fraction)) and not isinstance(val, bool) else repr(val)
        return [f"{indent}out[{name!r}] = {lit}"]
    cond = _py_decision_test(node["test"])
    lines = [f"{indent}if {cond}:"]
    lines.extend(_emit_py_decision_tree(name, node["branches"][1], indent + "    "))
    lines.append(f"{indent}else:")
    lines.extend(_emit_py_decision_tree(name, node["branches"][0], indent + "    "))
    return lines


def _emit_python_rule(name: str, rule: Mapping[str, Any]) -> list[str]:
    form = rule["form"]
    req = sorted(fields(rule))
    lines: list[str] = []
    if form == "decision":
        prog = rule["program"]
        dreq = list(prog.get("required") or ())
        if dreq:
            rcond = " and ".join(f"{k!r} in x" for k in dreq)
            lines.append(f"    if {rcond}:")
            lines.extend(_emit_py_decision_tree(name, prog["tree"], "        "))
        else:
            lines.extend(_emit_py_decision_tree(name, prog["tree"], "    "))
        return lines
    if form == "dispatch":
        ck = list(rule["cat_keys"])
        cond = " and ".join(f"({k!r} in x and type(x[{k!r}]) in (str, bool))" for k in ck)
        lines.append(f"    if {cond}:")
        lines.append(f"        _want = [{', '.join(f'x[{k!r}]' for k in ck)}]")
        for idx, (cvals, br) in enumerate(rule["cases"]):
            kw = "if" if idx == 0 else "elif"
            checks = " and ".join(
                f"(type(_want[{i}]) is {type(cv).__name__} and _want[{i}] == {cv!r})"
                for i, cv in enumerate(cvals)
            )
            lines.append(f"        {kw} {checks}:")
            if br["kind"] == "null":
                lines.append(f"            out[{name!r}] = None")
            else:
                nkeys = sorted({k for _, t in br["terms"] for k in t})
                if nkeys:
                    ncond = " and ".join(f"_is_num(x.get({k!r}))" for k in nkeys)
                    lines.append(f"            if {ncond}:")
                    lines.append(f"                out[{name!r}] = {_poly_py(br['terms'])}")
                else:
                    lines.append(f"            out[{name!r}] = {_poly_py(br['terms'])}")
        return lines

    if form == "predicate" and rule["op"] in ("bool_and", "bool_or"):
        cond = " and ".join(f"type(x.get({k!r})) is bool" for k in req) or "True"
        lines.append(f"    if {cond}:")
        joiner = " and " if rule["op"] == "bool_and" else " or "
        expr = joiner.join(f"(x[{k!r}] is {bool(pol)!r})" for k, pol in rule["literals"])
        lines.append(f"        out[{name!r}] = bool({expr})")
        return lines

    cond = " and ".join(f"_is_num(x.get({k!r}))" for k in req) or "True"
    lines.append(f"    if {cond}:")
    if form == "polynomial":
        lines.append(f"        out[{name!r}] = {_poly_py(rule['terms'])}")
    elif form == "guarded":
        lines.append(f"        _val = {_poly_py(rule['terms'])}")
        for idx, g in enumerate(rule.get("guards") or ()):
            kw = "if" if idx == 0 else "elif"
            subj = "_val" if g.get("field") is None else f"x[{g['field']!r}]"
            tests = []
            if g.get("low") is not None:
                tests.append(f"({subj} < {_frac_lit_py(g['low'])})")
            if g.get("high") is not None:
                tests.append(f"({subj} > {_frac_lit_py(g['high'])})")
            if tests:
                lines.append(f"        {kw} {' or '.join(tests)}:")
                lines.append(f"            _val = {_frac_lit_py(g['value'])}")
        lines.append(f"        out[{name!r}] = _val")
    elif form == "rational":
        lines.append(f"        _num = {_poly_py(rule['numerator'])}")
        lines.append(f"        _den = {_poly_py(rule['denominator'])}")
        lines.append("        if _den != 0:")
        lines.append(f"            out[{name!r}] = _num / _den")
    elif form == "piecewise":
        fld = rule["field"]
        if "high_threshold" in rule:
            lines.append(f"        if x[{fld!r}] <= {_frac_lit_py(rule['threshold'])}:")
            lines.append(f"            out[{name!r}] = {_poly_py(rule['left'])}")
            lines.append(f"        elif x[{fld!r}] >= {_frac_lit_py(rule['high_threshold'])}:")
            lines.append(f"            out[{name!r}] = {_poly_py(rule['right'])}")
            lines.append("        else:")
            lines.append(f"            out[{name!r}] = {_poly_py(rule['mid'])}")
        else:
            lines.append(f"        if x[{fld!r}] <= {_frac_lit_py(rule['threshold'])}:")
            lines.append(f"            out[{name!r}] = {_poly_py(rule['left'])}")
            lines.append("        else:")
            lines.append(f"            out[{name!r}] = {_poly_py(rule['right'])}")
    elif form == "minmax":
        op = "<=" if rule["op"] == "min" else ">="
        lines.append(f"        _lv = {_poly_py(rule['left'])}")
        lines.append(f"        _rv = {_poly_py(rule['right'])}")
        lines.append(f"        out[{name!r}] = _lv if _lv {op} _rv else _rv")
    elif form in ("mod_affine", "div_affine"):
        mod_expr = f"x[{rule['modulus_field']!r}]" if "modulus_field" in rule else _frac_lit_py(rule["modulus"])
        op = "%" if form == "mod_affine" else "//"
        lines.append(f"        _val = {_poly_py(rule['terms'])}")
        lines.append(f"        _mod = {mod_expr}")
        lines.append("        if _mod > 0:")
        lines.append(f"            out[{name!r}] = Fraction(_val {op} _mod)")
    elif form in ("remainder", "quotient"):
        op = "%" if form == "remainder" else "//"
        off = int(rule.get("offset", 0))
        mod = int(rule["modulus"])
        lines.append(f"        out[{name!r}] = Fraction((x[{rule['field']!r}] + Fraction({off})) {op} Fraction({mod}))")
    elif form == "predicate":
        op = rule["op"]
        if op == "eq_zero":
            lines.append(f"        out[{name!r}] = ({_poly_py(rule['terms'])} == 0)")
        elif op == "ne_zero":
            lines.append(f"        out[{name!r}] = ({_poly_py(rule['terms'])} != 0)")
        elif op == "le_zero":
            lines.append(f"        out[{name!r}] = ({_poly_py(rule['terms'])} <= 0)")
        elif op == "lt_zero":
            lines.append(f"        out[{name!r}] = ({_poly_py(rule['terms'])} < 0)")
        elif op in ("abs_le", "abs_lt"):
            cmp_op = "<=" if op == "abs_le" else "<"
            rhs = f"x[{rule['right']!r}]" if rule.get("right") else "Fraction(0)"
            lines.append(f"        out[{name!r}] = (abs(x[{rule['left']!r}] - {rhs}) {cmp_op} x[{rule['radius']!r}])")
        elif op == "interval":
            lines.append(
                f"        out[{name!r}] = ({_frac_lit_py(rule['low'])} <= x[{rule['field']!r}] <= {_frac_lit_py(rule['high'])})"
            )
        elif op == "ge":
            lines.append(f"        out[{name!r}] = (x[{rule['field']!r}] >= {_frac_lit_py(rule['threshold'])})")
        elif op == "le":
            lines.append(f"        out[{name!r}] = (x[{rule['field']!r}] <= {_frac_lit_py(rule['threshold'])})")
    return lines


def _euclidean_remainder_bound(
    inv: Mapping[str, Any],
    program: Mapping[str, Any] | None,
) -> tuple[str, Fraction | None] | None:
    """Extract `(rem_output, const_modulus_or_None)` for a `euclidean_decomposition` invariant."""
    if inv.get("kind") != "euclidean_decomposition" or program is None:
        return None
    outs = inv.get("outputs") or []
    if len(outs) != 2:
        return None
    rk = str(outs[1])
    rule = (program.get("outputs") or {}).get(rk) or {}
    if rule.get("form") not in ("remainder", "mod_affine"):
        return None
    if "modulus" in rule:
        m = Fraction(str(rule["modulus"]))
        return (rk, m) if m > 0 else None
    if "modulus_field" in rule:
        return (rk, None)
    return None


def _emit_python_invariants(
    invariants: Sequence[Mapping[str, Any]],
    program: Mapping[str, Any] | None = None,
) -> list[str]:
    lines = [
        "",
        "def verify_invariants(out: dict[str, Any]) -> list[str]:",
        '    """Check discovered exact conservation laws on computed outputs; returns list of violations."""',
        "    violations: list[str] = []",
    ]
    emitted = 0
    for inv in invariants:
        kind = inv.get("kind")
        eq = str(inv.get("equation", ""))
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            names = [n for _, n in inv["terms"]]
            present = " and ".join(f"_is_num(out.get({n!r}))" for n in names)
            lhs = " + ".join(f"({_frac_lit_py(c)} * out[{n!r}])" for c, n in inv["terms"])
            rhs = _frac_lit_py(inv.get("rhs", 0))
            lines.append(f"    if {present}:")
            lines.append(f"        if ({lhs}) != {rhs}:")
            lines.append(f"            violations.append({eq!r})")
            emitted += 1
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            present = " and ".join(f"type(out.get({k!r})) is bool" for k in bouts)
            bsum = " + ".join(f"int(out[{k!r}])" for k in bouts)
            lines.append(f"    if {present}:")
            lines.append(f"        if ({bsum}) != 1:")
            lines.append(f"            violations.append({eq!r})")
            emitted += 1
        elif kind == "quadratic_conservation" and inv.get("terms"):
            names = [n for _, n in inv["terms"]]
            present = " and ".join(f"_is_num(out.get({n!r}))" for n in names)
            lhs = " + ".join(f"({_frac_lit_py(c)} * out[{n!r}] * out[{n!r}])" for c, n in inv["terms"])
            rhs = _frac_lit_py(inv.get("rhs", 0))
            lines.append(f"    if {present}:")
            lines.append(f"        if ({lhs}) != {rhs}:")
            lines.append(f"            violations.append({eq!r})")
            emitted += 1
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            names = sorted({n for _, n in exps})
            present = " and ".join(f"_is_num(out.get({n!r}))" for n in names)
            pos = [f"(out[{n!r}] ** {e})" if e != 1 else f"out[{n!r}]" for e, n in exps if e > 0]
            neg = [f"(out[{n!r}] ** {-e})" if e != -1 else f"out[{n!r}]" for e, n in exps if e < 0]
            l_expr = " * ".join(pos) if pos else "Fraction(1)"
            r_base = " * ".join(neg) if neg else "Fraction(1)"
            rhs_val = _frac_lit_py(inv.get("rhs", 1))
            lines.append(f"    if {present}:")
            lines.append(f"        if ({l_expr}) != ({rhs_val} * ({r_base})):")
            lines.append(f"            violations.append({eq!r})")
            emitted += 1
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                if mod_b is not None:
                    lines.append(f"    if _is_num(out.get({rk!r})) and not (Fraction(0) <= out[{rk!r}] < {_frac_lit_py(mod_b)}):")
                else:
                    lines.append(f"    if _is_num(out.get({rk!r})) and out[{rk!r}] < 0:")
                lines.append(f"        violations.append({eq!r})")
                emitted += 1
    if emitted == 0:
        lines.append("    _ = out")
    lines.append("    return violations")
    return lines


def _emit_python(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    defaults = program.get("defaults") or {}
    lines = [
        f'"""Synthesized from Prism .AC domain `{domain}` — exact stdlib Fraction + conservation contracts."""',
        "from __future__ import annotations",
        "",
        "from fractions import Fraction",
        "from typing import Any, Mapping",
        "",
        f"DEFAULTS: dict[str, Any] = {defaults!r}",
        "",
        "",
        "def _is_num(v: Any) -> bool:",
        "    return isinstance(v, (int, Fraction)) and not isinstance(v, bool)",
        "",
        "",
        "def _is_num_like(v: Any) -> bool:",
        "    if _is_num(v):",
        "        return True",
        "    if isinstance(v, str):",
        "        s = v.strip()",
        "        if not s:",
        "            return False",
        "        try:",
        "            Fraction(s)",
        "            return True",
        "        except (ValueError, ZeroDivisionError):",
        "            return False",
        "    return False",
        "",
        "",
        "def _coerce(raw: Mapping[str, Any]) -> dict[str, Any]:",
        "    out: dict[str, Any] = {}",
        "    for k, v in {**DEFAULTS, **raw}.items():",
        "        if isinstance(v, bool) or isinstance(v, str) or v is None:",
        "            out[k] = v",
        "        elif isinstance(v, (int, Fraction)):",
        "            out[k] = Fraction(v)",
        "        else:",
        "            out[k] = Fraction(str(v))",
        "    return out",
        "",
        "",
        "def evaluate(raw: Mapping[str, Any]) -> dict[str, Any]:",
        "    x = _coerce(raw)",
        "    out: dict[str, Any] = {}",
    ]
    for name, rule in sorted((program.get("outputs") or {}).items()):
        if _is_supported_rule(rule):
            lines.extend(_emit_python_rule(name, rule))
    lines.append("    return out")
    lines.extend(_emit_python_invariants(invariants, program))
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Julia Codegen (Rational{BigInt} scientific reference)
# ---------------------------------------------------------------------------


def _jl_str(raw: str) -> str:
    return json.dumps(raw).replace("$", "\\$")


def _jl_decision_test(test: Sequence[Any]) -> str:
    op, key, arg = test
    jk = _jl_str(str(key))
    if op == "given":
        return f"haskey(x, {jk})"
    if op == "present":
        return f"(get(x, {jk}, nothing) !== nothing)"
    if op == "numeric":
        return f"_is_num_like(get(x, {jk}, nothing))"
    if op == "greater":
        ja = _jl_str(str(arg))
        return f"(_is_num(get(x, {jk}, nothing)) && _is_num(get(x, {ja}, nothing)) && x[{jk}] > x[{ja}])"
    if isinstance(arg, bool):
        return f"(haskey(x, {jk}) && x[{jk}] === {'true' if arg else 'false'})"
    if arg is None:
        return f"(haskey(x, {jk}) && x[{jk}] === nothing)"
    if isinstance(arg, (int, float, Fraction)):
        return f"(_is_num(get(x, {jk}, nothing)) && x[{jk}] == {_frac_lit_jl(arg)})"
    return f"(get(x, {jk}, nothing) isa String && x[{jk}] == {_jl_str(str(arg))})"


def _emit_jl_decision_tree(jn: str, node: Mapping[str, Any], indent: str) -> list[str]:
    if "unknown" in node:
        return [f"{indent}nothing"]
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            jv = _jl_str(str(val))
            return [f"{indent}if haskey(x, {jv}); out[{jn}] = x[{jv}]; end"]
        if isinstance(val, bool):
            lit = "true" if val else "false"
        elif val is None:
            lit = "nothing"
        elif isinstance(val, str):
            lit = _jl_str(val)
        else:
            lit = _frac_lit_jl(val)
        return [f"{indent}out[{jn}] = {lit}"]
    cond = _jl_decision_test(node["test"])
    lines = [f"{indent}if {cond}"]
    lines.extend(_emit_jl_decision_tree(jn, node["branches"][1], indent + "    "))
    lines.append(f"{indent}else")
    lines.extend(_emit_jl_decision_tree(jn, node["branches"][0], indent + "    "))
    lines.append(f"{indent}end")
    return lines


def _emit_julia_rule(name: str, rule: Mapping[str, Any]) -> list[str]:
    form = rule["form"]
    req = sorted(fields(rule))
    lines: list[str] = []
    jn = json.dumps(name)
    if form == "decision":
        prog = rule["program"]
        dreq = list(prog.get("required") or ())
        if dreq:
            rcond = " && ".join(f"haskey(x, {_jl_str(str(k))})" for k in dreq)
            lines.append(f"    if {rcond}")
            lines.extend(_emit_jl_decision_tree(jn, prog["tree"], "        "))
            lines.append("    end")
        else:
            lines.extend(_emit_jl_decision_tree(jn, prog["tree"], "    "))
        return lines
    if form == "dispatch":
        ck = list(rule["cat_keys"])
        cond = " && ".join(f"(haskey(x, {json.dumps(k)}) && (x[{json.dumps(k)}] isa String || x[{json.dumps(k)}] isa Bool))" for k in ck)
        lines.append(f"    if {cond}")
        for idx, (cvals, br) in enumerate(rule["cases"]):
            kw = "if" if idx == 0 else "elseif"
            checks = " && ".join(
                f"(x[{_jl_str(str(k))}] === {('true' if cv else 'false') if isinstance(cv, bool) else _jl_str(str(cv))})"
                for k, cv in zip(ck, cvals)
            )
            lines.append(f"        {kw} {checks}")
            if br["kind"] == "null":
                lines.append(f"            out[{jn}] = nothing")
            else:
                nkeys = sorted({k for _, t in br["terms"] for k in t})
                if nkeys:
                    ncond = " && ".join(f"_is_num(get(x, {json.dumps(k)}, nothing))" for k in nkeys)
                    lines.append(f"            if {ncond}")
                    lines.append(f"                out[{jn}] = {_poly_jl(br['terms'])}")
                    lines.append("            end")
                else:
                    lines.append(f"            out[{jn}] = {_poly_jl(br['terms'])}")
        lines.append("        end")
        lines.append("    end")
        return lines

    if form == "predicate" and rule["op"] in ("bool_and", "bool_or"):
        cond = " && ".join(f"(get(x, {json.dumps(k)}, nothing) isa Bool)" for k in req) or "true"
        joiner = " && " if rule["op"] == "bool_and" else " || "
        expr = joiner.join(f"(x[{json.dumps(k)}] === {'true' if pol else 'false'})" for k, pol in rule["literals"])
        lines.append(f"    if {cond}")
        lines.append(f"        out[{jn}] = ({expr})")
        lines.append("    end")
        return lines

    cond = " && ".join(f"_is_num(get(x, {json.dumps(k)}, nothing))" for k in req) or "true"
    lines.append(f"    if {cond}")
    if form == "polynomial":
        lines.append(f"        out[{jn}] = {_poly_jl(rule['terms'])}")
    elif form == "guarded":
        lines.append(f"        _val = {_poly_jl(rule['terms'])}")
        emitted_g = False
        for g in rule.get("guards") or ():
            subj = "_val" if g.get("field") is None else f"x[{json.dumps(g['field'])}]"
            tests = []
            if g.get("low") is not None:
                tests.append(f"({subj} < {_frac_lit_jl(g['low'])})")
            if g.get("high") is not None:
                tests.append(f"({subj} > {_frac_lit_jl(g['high'])})")
            if tests:
                kw = "elseif" if emitted_g else "if"
                lines.append(f"        {kw} {' || '.join(tests)}")
                lines.append(f"            _val = {_frac_lit_jl(g['value'])}")
                emitted_g = True
        if emitted_g:
            lines.append("        end")
        lines.append(f"        out[{jn}] = _val")
    elif form == "rational":
        lines.append(f"        _num = {_poly_jl(rule['numerator'])}")
        lines.append(f"        _den = {_poly_jl(rule['denominator'])}")
        lines.append("        if _den != 0")
        lines.append(f"            out[{jn}] = _num // _den")
        lines.append("        end")
    elif form == "piecewise":
        fld = json.dumps(rule["field"])
        if "high_threshold" in rule:
            lines.append(f"        if x[{fld}] <= {_frac_lit_jl(rule['threshold'])}")
            lines.append(f"            out[{jn}] = {_poly_jl(rule['left'])}")
            lines.append(f"        elseif x[{fld}] >= {_frac_lit_jl(rule['high_threshold'])}")
            lines.append(f"            out[{jn}] = {_poly_jl(rule['right'])}")
            lines.append("        else")
            lines.append(f"            out[{jn}] = {_poly_jl(rule['mid'])}")
            lines.append("        end")
        else:
            lines.append(f"        if x[{fld}] <= {_frac_lit_jl(rule['threshold'])}")
            lines.append(f"            out[{jn}] = {_poly_jl(rule['left'])}")
            lines.append("        else")
            lines.append(f"            out[{jn}] = {_poly_jl(rule['right'])}")
            lines.append("        end")
    elif form == "minmax":
        op = "<=" if rule["op"] == "min" else ">="
        lines.append(f"        _lv = {_poly_jl(rule['left'])}")
        lines.append(f"        _rv = {_poly_jl(rule['right'])}")
        lines.append(f"        out[{jn}] = (_lv {op} _rv) ? _lv : _rv")
    elif form in ("mod_affine", "div_affine"):
        mod_expr = f"x[{json.dumps(rule['modulus_field'])}]" if "modulus_field" in rule else _frac_lit_jl(rule["modulus"])
        fn = "mod" if form == "mod_affine" else "fld"
        lines.append(f"        _val = {_poly_jl(rule['terms'])}")
        lines.append(f"        _mod = {mod_expr}")
        lines.append("        if _mod > 0")
        lines.append(f"            out[{jn}] = Rational{{BigInt}}({fn}(_val, _mod))")
        lines.append("        end")
    elif form in ("remainder", "quotient"):
        fn = "mod" if form == "remainder" else "fld"
        off = int(rule.get("offset", 0))
        mod = int(rule["modulus"])
        lines.append(f"        out[{jn}] = Rational{{BigInt}}({fn}(x[{json.dumps(rule['field'])}] + (big({off}) // big(1)), big({mod}) // big(1)))")
    elif form == "predicate":
        op = rule["op"]
        if op == "eq_zero":
            lines.append(f"        out[{jn}] = ({_poly_jl(rule['terms'])} == 0)")
        elif op == "ne_zero":
            lines.append(f"        out[{jn}] = ({_poly_jl(rule['terms'])} != 0)")
        elif op == "le_zero":
            lines.append(f"        out[{jn}] = ({_poly_jl(rule['terms'])} <= 0)")
        elif op == "lt_zero":
            lines.append(f"        out[{jn}] = ({_poly_jl(rule['terms'])} < 0)")
        elif op in ("abs_le", "abs_lt"):
            cmp_op = "<=" if op == "abs_le" else "<"
            rhs = f"x[{json.dumps(rule['right'])}]" if rule.get("right") else "(big(0) // big(1))"
            lines.append(f"        out[{jn}] = (abs(x[{json.dumps(rule['left'])}] - {rhs}) {cmp_op} x[{json.dumps(rule['radius'])}])")
        elif op == "interval":
            lines.append(
                f"        out[{jn}] = ({_frac_lit_jl(rule['low'])} <= x[{json.dumps(rule['field'])}] && x[{json.dumps(rule['field'])}] <= {_frac_lit_jl(rule['high'])})"
            )
        elif op == "ge":
            lines.append(f"        out[{jn}] = (x[{json.dumps(rule['field'])}] >= {_frac_lit_jl(rule['threshold'])})")
        elif op == "le":
            lines.append(f"        out[{jn}] = (x[{json.dumps(rule['field'])}] <= {_frac_lit_jl(rule['threshold'])})")
    lines.append("    end")
    return lines


def _emit_julia(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    mod_name = "PrismAC_" + _safe_ident(domain)
    raw_defaults = program.get("defaults") or {}
    def_pairs = []
    for k, v in sorted(raw_defaults.items()):
        if isinstance(v, bool):
            jv = "true" if v else "false"
        elif isinstance(v, str):
            jv = _jl_str(v)
        elif v is None:
            jv = "nothing"
        else:
            jv = _frac_lit_jl(v)
        def_pairs.append(f"{_jl_str(str(k))} => {jv}")
    def_dict = "Dict{String, Any}(" + ", ".join(def_pairs) + ")"
    lines = [
        f"# Synthesized from Prism .AC domain `{domain}` -- exact Julia Rational{{BigInt}} + conservation contracts.",
        f"module {mod_name}",
        "",
        "export evaluate, verify_invariants",
        "",
        f"const DEFAULTS = {def_dict}",
        "_is_num(v) = v isa Rational{BigInt}",
        "function _is_num_like(v)",
        "    if _is_num(v); return true; end",
        "    if v isa AbstractString",
        "        s = strip(v)",
        "        return !isempty(s) && occursin(r\"^[+-]?(?:\\d+(?:\\.\\d+)?|\\d+/\\d+)$\", s)",
        "    end",
        "    return false",
        "end",
        "",
        "function _coerce(raw::AbstractDict)",
        "    x = copy(DEFAULTS)",
        "    for (k, v) in raw",
        "        ks = String(k)",
        "        if v isa Bool || v isa AbstractString || v === nothing",
        "            x[ks] = v",
        "        elseif v isa Integer",
        "            x[ks] = Rational{BigInt}(big(v), big(1))",
        "        elseif v isa Rational",
        "            x[ks] = Rational{BigInt}(big(numerator(v)), big(denominator(v)))",
        "        end",
        "    end",
        "    return x",
        "end",
        "",
        "function evaluate(raw::AbstractDict)",
        "    x = _coerce(raw)",
        "    out = Dict{String, Any}()",
    ]
    for name, rule in sorted((program.get("outputs") or {}).items()):
        if _is_supported_rule(rule):
            lines.extend(_emit_julia_rule(name, rule))
    lines.append("    return out")
    lines.append("end")
    lines.append("")
    lines.append("function verify_invariants(out::AbstractDict)")
    lines.append("    violations = String[]")
    for inv in invariants:
        kind = inv.get("kind")
        eq = _jl_str(str(inv.get("equation", "")))
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            present = " && ".join(f"_is_num(get(out, {_jl_str(str(n))}, nothing))" for _, n in inv["terms"])
            lhs = " + ".join(f"({_frac_lit_jl(c)} * out[{_jl_str(str(n))}])" for c, n in inv["terms"])
            rhs = _frac_lit_jl(inv.get("rhs", 0))
            lines.append(f"    if {present} && (({lhs}) != {rhs}); push!(violations, {eq}); end")
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            present = " && ".join(f"(get(out, {_jl_str(k)}, nothing) isa Bool)" for k in bouts)
            bsum = " + ".join(f"(out[{_jl_str(k)}] ? 1 : 0)" for k in bouts)
            lines.append(f"    if {present} && (({bsum}) != 1); push!(violations, {eq}); end")
        elif kind == "quadratic_conservation" and inv.get("terms"):
            present = " && ".join(f"_is_num(get(out, {_jl_str(str(n))}, nothing))" for _, n in inv["terms"])
            lhs = " + ".join(f"({_frac_lit_jl(c)} * out[{_jl_str(str(n))}] * out[{_jl_str(str(n))}])" for c, n in inv["terms"])
            rhs = _frac_lit_jl(inv.get("rhs", 0))
            lines.append(f"    if {present} && (({lhs}) != {rhs}); push!(violations, {eq}); end")
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            names = sorted({n for _, n in exps})
            present = " && ".join(f"_is_num(get(out, {_jl_str(n)}, nothing))" for n in names)
            pos = [f"(out[{_jl_str(n)}] ^ {e})" if e != 1 else f"out[{_jl_str(n)}]" for e, n in exps if e > 0]
            neg = [f"(out[{_jl_str(n)}] ^ {-e})" if e != -1 else f"out[{_jl_str(n)}]" for e, n in exps if e < 0]
            l_expr = " * ".join(pos) if pos else "(big(1) // big(1))"
            r_base = " * ".join(neg) if neg else "(big(1) // big(1))"
            rhs_val = _frac_lit_jl(inv.get("rhs", 1))
            lines.append(f"    if {present} && (({l_expr}) != ({rhs_val} * ({r_base}))); push!(violations, {eq}); end")
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                jrk = _jl_str(str(rk))
                if mod_b is not None:
                    lines.append(f"    if _is_num(get(out, {jrk}, nothing)) && !(0 <= out[{jrk}] && out[{jrk}] < {_frac_lit_jl(mod_b)}); push!(violations, {eq}); end")
                else:
                    lines.append(f"    if _is_num(get(out, {jrk}, nothing)) && (out[{jrk}] < 0); push!(violations, {eq}); end")
    lines.append("    return violations")
    lines.append("end")
    lines.append("")
    lines.append(f"end # module {mod_name}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# JavaScript Codegen (exact BigInt Q rational arithmetic — zero float drift!)
# ---------------------------------------------------------------------------


def _js_decision_test(test: Sequence[Any]) -> str:
    op, key, arg = test
    jk = json.dumps(str(key))
    if op == "given":
        return f"Object.prototype.hasOwnProperty.call(x, {jk})"
    if op == "present":
        return f"(Object.prototype.hasOwnProperty.call(x, {jk}) && x[{jk}] !== undefined && x[{jk}] !== null)"
    if op == "numeric":
        return f"isNumLike(x[{jk}])"
    if op == "greater":
        ja = json.dumps(str(arg))
        return f"(isQ(x[{jk}]) && isQ(x[{ja}]) && qCmp(x[{jk}], x[{ja}]) > 0)"
    if isinstance(arg, bool):
        return f"(x[{jk}] === {'true' if arg else 'false'})"
    if arg is None:
        return f"({jk} in x && x[{jk}] === null)"
    if isinstance(arg, (int, float, Fraction)):
        return f"(isQ(x[{jk}]) && qEq(x[{jk}], {_frac_lit_js(arg)}))"
    return f"(x[{jk}] === {json.dumps(str(arg))})"


def _emit_js_decision_tree(jn: str, node: Mapping[str, Any], indent: str) -> list[str]:
    if "unknown" in node:
        return []
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            jv = json.dumps(str(val))
            return [f"{indent}if (Object.prototype.hasOwnProperty.call(x, {jv})) out[{jn}] = x[{jv}];"]
        if isinstance(val, (int, float, Fraction)) and not isinstance(val, bool):
            lit = _frac_lit_js(val)
        else:
            lit = json.dumps(val)
        return [f"{indent}out[{jn}] = {lit};"]
    cond = _js_decision_test(node["test"])
    lines = [f"{indent}if ({cond}) {{"]
    lines.extend(_emit_js_decision_tree(jn, node["branches"][1], indent + "  "))
    lines.append(f"{indent}}} else {{")
    lines.extend(_emit_js_decision_tree(jn, node["branches"][0], indent + "  "))
    lines.append(f"{indent}}}")
    return lines


def _emit_js_rule(name: str, rule: Mapping[str, Any]) -> list[str]:
    form = rule["form"]
    req = sorted(fields(rule))
    jn = json.dumps(name)
    lines: list[str] = []
    if form == "decision":
        prog = rule["program"]
        dreq = list(prog.get("required") or ())
        if dreq:
            rcond = " && ".join(f"({json.dumps(str(k))} in x)" for k in dreq)
            lines.append(f"  if ({rcond}) {{")
            lines.extend(_emit_js_decision_tree(jn, prog["tree"], "    "))
            lines.append("  }")
        else:
            lines.extend(_emit_js_decision_tree(jn, prog["tree"], "  "))
        return lines
    if form == "dispatch":
        ck = list(rule["cat_keys"])
        cond = " && ".join(f"(typeof x[{json.dumps(k)}] === 'string' || typeof x[{json.dumps(k)}] === 'boolean')" for k in ck)
        lines.append(f"  if ({cond}) {{")
        for idx, (cvals, br) in enumerate(rule["cases"]):
            kw = "if" if idx == 0 else "else if"
            checks = " && ".join(f"(x[{json.dumps(k)}] === {json.dumps(cv)})" for k, cv in zip(ck, cvals))
            lines.append(f"    {kw} ({checks}) {{")
            if br["kind"] == "null":
                lines.append(f"      out[{jn}] = null;")
            else:
                nkeys = sorted({k for _, t in br["terms"] for k in t})
                if nkeys:
                    ncond = " && ".join(f"isQ(x[{json.dumps(k)}])" for k in nkeys)
                    lines.append(f"      if ({ncond}) out[{jn}] = {_poly_js(br['terms'])};")
                else:
                    lines.append(f"      out[{jn}] = {_poly_js(br['terms'])};")
            lines.append("    }")
        lines.append("  }")
        return lines

    if form == "predicate" and rule["op"] in ("bool_and", "bool_or"):
        cond = " && ".join(f"(typeof x[{json.dumps(k)}] === 'boolean')" for k in req) or "true"
        joiner = " && " if rule["op"] == "bool_and" else " || "
        expr = joiner.join(f"(x[{json.dumps(k)}] === {'true' if pol else 'false'})" for k, pol in rule["literals"])
        lines.append(f"  if ({cond}) out[{jn}] = Boolean({expr});")
        return lines

    cond = " && ".join(f"isQ(x[{json.dumps(k)}])" for k in req) or "true"
    lines.append(f"  if ({cond}) {{")
    if form == "polynomial":
        lines.append(f"    out[{jn}] = {_poly_js(rule['terms'])};")
    elif form == "guarded":
        lines.append(f"    let _val = {_poly_js(rule['terms'])};")
        emitted_g = False
        for g in rule.get("guards") or ():
            subj = "_val" if g.get("field") is None else f"x[{json.dumps(g['field'])}]"
            tests = []
            if g.get("low") is not None:
                tests.append(f"(qCmp({subj}, {_frac_lit_js(g['low'])}) < 0)")
            if g.get("high") is not None:
                tests.append(f"(qCmp({subj}, {_frac_lit_js(g['high'])}) > 0)")
            if tests:
                kw = "else if" if emitted_g else "if"
                lines.append(f"    {kw} ({' || '.join(tests)}) _val = {_frac_lit_js(g['value'])};")
                emitted_g = True
        lines.append(f"    out[{jn}] = _val;")
    elif form == "rational":
        lines.append(f"    const _num = {_poly_js(rule['numerator'])};")
        lines.append(f"    const _den = {_poly_js(rule['denominator'])};")
        lines.append(f"    if (_den.n !== 0n) out[{jn}] = qDiv(_num, _den);")
    elif form == "piecewise":
        fld = json.dumps(rule["field"])
        if "high_threshold" in rule:
            lines.append(f"    if (qCmp(x[{fld}], {_frac_lit_js(rule['threshold'])}) <= 0) out[{jn}] = {_poly_js(rule['left'])};")
            lines.append(f"    else if (qCmp(x[{fld}], {_frac_lit_js(rule['high_threshold'])}) >= 0) out[{jn}] = {_poly_js(rule['right'])};")
            lines.append(f"    else out[{jn}] = {_poly_js(rule['mid'])};")
        else:
            lines.append(f"    if (qCmp(x[{fld}], {_frac_lit_js(rule['threshold'])}) <= 0) out[{jn}] = {_poly_js(rule['left'])};")
            lines.append(f"    else out[{jn}] = {_poly_js(rule['right'])};")
    elif form == "minmax":
        cmp_check = "<= 0" if rule["op"] == "min" else ">= 0"
        lines.append(f"    const _lv = {_poly_js(rule['left'])};")
        lines.append(f"    const _rv = {_poly_js(rule['right'])};")
        lines.append(f"    out[{jn}] = qCmp(_lv, _rv) {cmp_check} ? _lv : _rv;")
    elif form in ("mod_affine", "div_affine"):
        mod_expr = f"x[{json.dumps(rule['modulus_field'])}]" if "modulus_field" in rule else _frac_lit_js(rule["modulus"])
        fn = "qMod" if form == "mod_affine" else "qFloorDiv"
        lines.append(f"    const _val = {_poly_js(rule['terms'])};")
        lines.append(f"    const _mod = {mod_expr};")
        lines.append(f"    if (_mod.n > 0n) out[{jn}] = {fn}(_val, _mod);")
    elif form in ("remainder", "quotient"):
        fn = "qMod" if form == "remainder" else "qFloorDiv"
        off = int(rule.get("offset", 0))
        mod = int(rule["modulus"])
        lines.append(f"    out[{jn}] = {fn}(qAdd(x[{json.dumps(rule['field'])}], Q({off}n, 1n)), Q({mod}n, 1n));")
    elif form == "predicate":
        op = rule["op"]
        if op == "eq_zero":
            lines.append(f"    out[{jn}] = ({_poly_js(rule['terms'])}).n === 0n;")
        elif op == "ne_zero":
            lines.append(f"    out[{jn}] = ({_poly_js(rule['terms'])}).n !== 0n;")
        elif op == "le_zero":
            lines.append(f"    out[{jn}] = ({_poly_js(rule['terms'])}).n <= 0n;")
        elif op == "lt_zero":
            lines.append(f"    out[{jn}] = ({_poly_js(rule['terms'])}).n < 0n;")
        elif op in ("abs_le", "abs_lt"):
            cmp_check = "<= 0" if op == "abs_le" else "< 0"
            rhs = f"x[{json.dumps(rule['right'])}]" if rule.get("right") else "Q(0n, 1n)"
            lines.append(f"    out[{jn}] = qCmp(qAbs(qSub(x[{json.dumps(rule['left'])}], {rhs})), x[{json.dumps(rule['radius'])}]) {cmp_check};")
        elif op == "interval":
            fld = json.dumps(rule["field"])
            lines.append(
                f"    out[{jn}] = qCmp({_frac_lit_js(rule['low'])}, x[{fld}]) <= 0 && qCmp(x[{fld}], {_frac_lit_js(rule['high'])}) <= 0;"
            )
        elif op == "ge":
            lines.append(f"    out[{jn}] = qCmp(x[{json.dumps(rule['field'])}], {_frac_lit_js(rule['threshold'])}) >= 0;")
        elif op == "le":
            lines.append(f"    out[{jn}] = qCmp(x[{json.dumps(rule['field'])}], {_frac_lit_js(rule['threshold'])}) <= 0;")
    lines.append("  }")
    return lines


def _emit_javascript(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    raw_defaults = program.get("defaults") or {}
    ser_defaults = {
        k: ({"$rational": f"{v.numerator}/{v.denominator}"} if isinstance(v, Fraction) else v)
        for k, v in raw_defaults.items()
    }
    defaults = json.dumps(ser_defaults)
    lines = [
        f"// Synthesized from Prism .AC domain `{domain}` — exact BigInt rational arithmetic + conservation contracts.",
        '"use strict";',
        "",
        "function bigGcd(a, b) {",
        "  a = a < 0n ? -a : a; b = b < 0n ? -b : b;",
        "  while (b !== 0n) { const t = a % b; a = b; b = t; }",
        "  return a || 1n;",
        "}",
        "function Q(n, d = 1n) {",
        "  if (d === 0n) throw new RangeError('Zero denominator');",
        "  if (d < 0n) { n = -n; d = -d; }",
        "  const g = bigGcd(n, d);",
        "  return { __q: true, n: n / g, d: d / g };",
        "}",
        "const isQ = (v) => Boolean(v && v.__q === true);",
        "const qAdd = (a, b) => Q(a.n * b.d + b.n * a.d, a.d * b.d);",
        "const qSub = (a, b) => Q(a.n * b.d - b.n * a.d, a.d * b.d);",
        "const qMul = (a, b) => Q(a.n * b.n, a.d * b.d);",
        "const qDiv = (a, b) => Q(a.n * b.d, a.d * b.n);",
        "const qAbs = (a) => Q(a.n < 0n ? -a.n : a.n, a.d);",
        "const qCmp = (a, b) => { const diff = a.n * b.d - b.n * a.d; return diff < 0n ? -1 : (diff > 0n ? 1 : 0); };",
        "const qEq = (a, b) => a.n === b.n && a.d === b.d;",
        "function qFloorDiv(a, b) {",
        "  const num = a.n * b.d, den = a.d * b.n;",
        "  let q = num / den;",
        "  const r = num % den;",
        "  if (r !== 0n && ((r < 0n) !== (den < 0n))) q -= 1n;",
        "  return Q(q, 1n);",
        "}",
        "const qMod = (a, b) => qSub(a, qMul(b, qFloorDiv(a, b)));",
        "function qStr(v) { return isQ(v) ? (v.d === 1n ? v.n.toString() : `${v.n}/${v.d}`) : v; }",
        "function parseQ(v) {",
        "  if (isQ(v)) return v;",
        "  if (typeof v === 'boolean' || typeof v === 'string' || v === null) return v;",
        "  if (v && typeof v === 'object' && typeof v.$rational === 'string') {",
        "    const parts = v.$rational.split('/');",
        "    return parts.length === 2 ? Q(BigInt(parts[0]), BigInt(parts[1])) : Q(BigInt(parts[0]), 1n);",
        "  }",
        "  if (typeof v === 'number' && Number.isInteger(v)) return Q(BigInt(v), 1n);",
        "  if (typeof v === 'bigint') return Q(v, 1n);",
        "  return v;",
        "}",
        "function isNumLike(v) { return isQ(v) || (typeof v === 'string' && /^[+-]?(?:\\d+(?:\\.\\d+)?|\\d+\\/\\d+)$/.test(v.trim())); }",
        f"const DEFAULTS = {defaults};",
        "",
        "function evaluate(raw) {",
        "  const merged = Object.assign(Object.create(null), DEFAULTS, raw);",
        "  const x = Object.create(null);",
        "  for (const [k, v] of Object.entries(merged)) x[k] = parseQ(v);",
        "  const out = {};",
    ]
    for name, rule in sorted((program.get("outputs") or {}).items()):
        if _is_supported_rule(rule):
            lines.extend(_emit_js_rule(name, rule))
    lines.append("  return out;")
    lines.append("}")
    lines.append("")
    lines.append("function verifyInvariants(out) {")
    lines.append("  const violations = [];")
    for inv in invariants:
        kind = inv.get("kind")
        eq = json.dumps(str(inv.get("equation", "")))
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            present = " && ".join(f"isQ(out[{json.dumps(n)}])" for _, n in inv["terms"])
            acc = f"qMul({_frac_lit_js(inv['terms'][0][0])}, out[{json.dumps(inv['terms'][0][1])}])"
            for c, n in inv["terms"][1:]:
                acc = f"qAdd({acc}, qMul({_frac_lit_js(c)}, out[{json.dumps(n)}]))"
            rhs = _frac_lit_js(inv.get("rhs", 0))
            lines.append(f"  if ({present} && !qEq({acc}, {rhs})) violations.push({eq});")
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            present = " && ".join(f"typeof out[{json.dumps(k)}] === 'boolean'" for k in bouts)
            bsum = " + ".join(f"(out[{json.dumps(k)}] ? 1 : 0)" for k in bouts)
            lines.append(f"  if ({present} && (({bsum}) !== 1)) violations.push({eq});")
        elif kind == "quadratic_conservation" and inv.get("terms"):
            present = " && ".join(f"isQ(out[{json.dumps(n)}])" for _, n in inv["terms"])
            c0, n0 = inv["terms"][0]
            acc = f"qMul({_frac_lit_js(c0)}, qMul(out[{json.dumps(n0)}], out[{json.dumps(n0)}]))"
            for c, n in inv["terms"][1:]:
                acc = f"qAdd({acc}, qMul({_frac_lit_js(c)}, qMul(out[{json.dumps(n)}], out[{json.dumps(n)}])))"
            rhs = _frac_lit_js(inv.get("rhs", 0))
            lines.append(f"  if ({present} && !qEq({acc}, {rhs})) violations.push({eq});")
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            names = sorted({n for _, n in exps})
            present = " && ".join(f"isQ(out[{json.dumps(n)}])" for n in names)
            pos_factors = [f"out[{json.dumps(n)}]" for e, n in exps if e > 0 for _ in range(e)]
            neg_factors = [f"out[{json.dumps(n)}]" for e, n in exps if e < 0 for _ in range(-e)]
            l_acc = pos_factors[0] if pos_factors else "Q(1n, 1n)"
            for f in pos_factors[1:]:
                l_acc = f"qMul({l_acc}, {f})"
            r_acc = _frac_lit_js(inv.get("rhs", 1))
            for f in neg_factors:
                r_acc = f"qMul({r_acc}, {f})"
            lines.append(f"  if ({present} && !qEq({l_acc}, {r_acc})) violations.push({eq});")
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                jrk = json.dumps(rk)
                if mod_b is not None:
                    lines.append(f"  if (isQ(out[{jrk}]) && (out[{jrk}].n < 0n || qCmp(out[{jrk}], {_frac_lit_js(mod_b)}) >= 0)) violations.push({eq});")
                else:
                    lines.append(f"  if (isQ(out[{jrk}]) && out[{jrk}].n < 0n) violations.push({eq});")
    lines.append("  return violations;")
    lines.append("}")
    lines.append("")
    lines.append("module.exports = { Q, qStr, evaluate, verifyInvariants };")
    lines.append("")
    return "\n".join(lines)


def _stratified_cases(
    laws: Sequence[Any],
    limit: int = 48,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[tuple[dict[str, Any], dict[str, Any]]]]:
    """Return `(stratified_sample, all_cases)` ensuring every law output signature is covered."""
    _, raw_cases = combine(laws)
    all_cases = list(raw_cases)
    groups: dict[tuple[str, ...], list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for row in all_cases:
        sig = tuple(sorted(row[1].keys()))
        groups.setdefault(sig, []).append(row)
    cap = max(limit, len(groups))
    strat: list[tuple[dict[str, Any], dict[str, Any]]] = []
    buckets = list(groups.values())
    idx = 0
    while len(strat) < cap:
        added = False
        for b in buckets:
            if idx < len(b) and len(strat) < cap:
                strat.append(b[idx])
                added = True
        if not added:
            break
        idx += 1
    return strat, all_cases


def _select_mutation_probes(
    invariants: Sequence[Mapping[str, Any]],
    all_cases: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]],
    supported_outputs: set[str],
    out_is_bool: Mapping[str, bool] | None = None,
    program: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Select up to 5 non-vacuous mutation probes (affine/lattice, quadratic, product, bool partition, euclidean)."""
    def _is_bool_out(name: str) -> bool:
        return bool(out_is_bool.get(name, False)) if out_is_bool is not None else False

    def _is_exact_num(v: Any) -> bool:
        return isinstance(v, (int, Fraction)) and not isinstance(v, bool)

    probes: list[dict[str, Any]] = []
    seen_buckets: set[str] = set()
    for inv in invariants:
        kind = inv.get("kind")
        if kind in ("affine_conservation", "lattice_conservation") and "affine" not in seen_buckets and inv.get("terms"):
            req_outs = [str(n) for _, n in inv["terms"]]
            if not all(r in supported_outputs and not _is_bool_out(r) for r in req_outs):
                continue
            target = req_outs[0]
            match = next(
                ((inp, exp) for inp, exp in all_cases if all(r in exp and _is_exact_num(exp[r]) for r in req_outs)),
                None,
            )
            if match is not None:
                probes.append({"kind": "affine", "inputs": match[0], "target": target, "mode": "add", "delta": 1})
                seen_buckets.add("affine")
        elif kind == "quadratic_conservation" and "quadratic" not in seen_buckets and inv.get("terms"):
            req_outs = [str(n) for _, n in inv["terms"]]
            if not all(r in supported_outputs and not _is_bool_out(r) for r in req_outs):
                continue
            target = req_outs[0]
            match = next(
                ((inp, exp) for inp, exp in all_cases if all(r in exp and _is_exact_num(exp[r]) for r in req_outs)),
                None,
            )
            if match is not None:
                # Step away from 0 so |x + delta| = |x| + 1 > |x| always breaks x^2 (avoids x = -1/2 trap).
                delta = 1 if Fraction(match[1][target]) >= 0 else -1
                probes.append({"kind": "quadratic", "inputs": match[0], "target": target, "mode": "add", "delta": delta})
                seen_buckets.add("quadratic")
        elif kind == "product_conservation" and "product" not in seen_buckets and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            req_outs = sorted({n for _, n in exps})
            if not exps or not all(r in supported_outputs and not _is_bool_out(r) for r in req_outs):
                continue
            target = exps[0][1]
            match = next(
                (
                    (inp, exp)
                    for inp, exp in all_cases
                    if all(r in exp and _is_exact_num(exp[r]) and Fraction(exp[r]) != 0 for r in req_outs)
                ),
                None,
            )
            if match is not None:
                delta = 1 if Fraction(match[1][target]) >= 0 else -1
                probes.append({"kind": "product", "inputs": match[0], "target": target, "mode": "add", "delta": delta})
                seen_buckets.add("product")
        elif kind == "boolean_partition" and "boolean_partition" not in seen_buckets and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            if not all(k in supported_outputs for k in bouts):
                continue
            if out_is_bool is not None and not all(out_is_bool.get(k, False) for k in bouts):
                continue
            match = next(
                (
                    (inp, exp)
                    for inp, exp in all_cases
                    if all(k in exp and isinstance(exp[k], bool) for k in bouts)
                ),
                None,
            )
            if match is not None:
                probes.append({"kind": "boolean_partition", "inputs": match[0], "target": bouts[0], "mode": "flip_bool", "delta": 0})
                seen_buckets.add("boolean_partition")
        elif kind == "euclidean_decomposition" and "euclidean" not in seen_buckets:
            eb = _euclidean_remainder_bound(inv, program)
            if eb is None:
                continue
            rk, _ = eb
            if rk not in supported_outputs or _is_bool_out(rk):
                continue
            match = next(
                ((inp, exp) for inp, exp in all_cases if rk in exp and _is_exact_num(exp[rk])),
                None,
            )
            if match is not None:
                probes.append({"kind": "euclidean", "inputs": match[0], "target": rk, "mode": "set_neg_one", "delta": -1})
                seen_buckets.add("euclidean")
    return probes


def _emit_python_self_tests(
    program: Mapping[str, Any],
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    sample_cases, all_cases = _stratified_cases(laws, limit=48)
    lines = [
        "",
        "def run_self_tests() -> dict[str, int]:",
        '    """Self-verify stratified law witnesses, empty-space poles, guard knees, and multi-class mutation checks."""',
        "    checked_cases = 0",
        "    checked_poles = 0",
        "    checked_knees = 0",
        "    mutation_checks = 0",
    ]
    supported = {n for n, r in (program.get("outputs") or {}).items() if _is_supported_rule(r)}
    for inputs, expected in sample_cases:
        inp_repr = "{" + ", ".join(
            f"{k!r}: {_frac_lit_py(v) if isinstance(v, (int, Fraction)) and not isinstance(v, bool) else repr(v)}"
            for k, v in sorted(inputs.items())
        ) + "}"
        lines.append(f"    _o = evaluate({inp_repr})")
        for ek, ev in sorted(expected.items()):
            if ek not in supported:
                continue
            if ev is None:
                lines.append(f'    assert {ek!r} in _o and _o[{ek!r}] is None, "case mismatch on {ek}"')
            else:
                ev_s = _frac_lit_py(ev) if isinstance(ev, (int, Fraction)) and not isinstance(ev, bool) else repr(ev)
                lines.append(f'    assert _o.get({ek!r}) == {ev_s}, "case mismatch on {ek}"')
        lines.append("    assert verify_invariants(_o) == [], f'invariant violation: {verify_invariants(_o)}'")
        lines.append("    checked_cases += 1")
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        inp_repr = "{" + ", ".join(
            f"{k!r}: {_frac_lit_py(v) if isinstance(v, (int, Fraction)) and not isinstance(v, bool) else repr(v)}"
            for k, v in sorted(pinp.items())
        ) + "}"
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in supported]
            lines.append(f"    _po = evaluate({inp_repr})")
            for h in holes[:4]:
                lines.append(f"    assert {h!r} not in _po, 'pole output {h} should be omitted'")
            lines.append("    checked_poles += 1")
        elif kind == "guard_knee":
            lines.append(f"    _ko = evaluate({inp_repr})")
            lines.append("    assert verify_invariants(_ko) == [], f'knee invariant violation: {verify_invariants(_ko)}'")
            lines.append("    checked_knees += 1")
    for mp in _select_mutation_probes(invariants, all_cases, supported, program=program):
        inp_repr = "{" + ", ".join(
            f"{k!r}: {_frac_lit_py(v) if isinstance(v, (int, Fraction)) and not isinstance(v, bool) else repr(v)}"
            for k, v in sorted(mp["inputs"].items())
        ) + "}"
        target_out = mp["target"]
        lines.append(f"    _mut = dict(evaluate({inp_repr}))")
        if mp["mode"] == "flip_bool":
            lines.append(f"    _mut[{target_out!r}] = not _mut[{target_out!r}]")
        elif mp["mode"] == "set_neg_one":
            lines.append(f"    _mut[{target_out!r}] = Fraction(-1)")
        else:
            lines.append(f"    _mut[{target_out!r}] = _mut[{target_out!r}] + Fraction({mp['delta']})")
        lines.append("    assert verify_invariants(_mut), 'mutation must trigger invariant violation'")
        lines.append("    mutation_checks += 1")
    lines.extend([
        '    return {"cases": checked_cases, "poles": checked_poles, "knees": checked_knees, "mutations": mutation_checks}',
        "",
        'if __name__ == "__main__":',
        '    print("PRISM_AC_SELF_TEST_OK", run_self_tests())',
        "",
    ])
    return "\n".join(lines)


def _emit_js_self_tests(
    program: Mapping[str, Any],
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    sample_cases, all_cases = _stratified_cases(laws, limit=48)
    supported = {n for n, r in (program.get("outputs") or {}).items() if _is_supported_rule(r)}
    lines = [
        "",
        "function runSelfTests() {",
        "  let cases = 0, poles = 0, knees = 0, mutations = 0;",
    ]
    def _js_in(d: Mapping[str, Any]) -> str:
        return "{" + ", ".join(
            f"{json.dumps(k)}: {_frac_lit_js(v) if isinstance(v, (int, Fraction)) and not isinstance(v, bool) else json.dumps(v)}"
            for k, v in sorted(d.items())
        ) + "}"
    for inputs, expected in sample_cases:
        lines.append(f"  {{ const o = evaluate({_js_in(inputs)});")
        for ek, ev in sorted(expected.items()):
            if ek not in supported:
                continue
            if isinstance(ev, (int, Fraction)) and not isinstance(ev, bool):
                lines.append(f"    if (!isQ(o[{json.dumps(ek)}]) || !qEq(o[{json.dumps(ek)}], {_frac_lit_js(ev)})) throw new Error('mismatch {ek}');")
            else:
                lines.append(f"    if (o[{json.dumps(ek)}] !== {json.dumps(ev)}) throw new Error('mismatch {ek}');")
        lines.append("    if (verifyInvariants(o).length !== 0) throw new Error('invariant violation');")
        lines.append("    cases++; }")
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in supported]
            lines.append(f"  {{ const po = evaluate({_js_in(pinp)});")
            for h in holes[:4]:
                lines.append(f"    if ({json.dumps(h)} in po) throw new Error('pole {h} should be omitted');")
            lines.append("    poles++; }")
        elif kind == "guard_knee":
            lines.append(f"  {{ const ko = evaluate({_js_in(pinp)}); if (verifyInvariants(ko).length !== 0) throw new Error('knee inv'); knees++; }}")
    for mp in _select_mutation_probes(invariants, all_cases, supported, program=program):
        jt = json.dumps(mp["target"])
        lines.append(f"  {{ const m = Object.assign({{}}, evaluate({_js_in(mp['inputs'])}));")
        if mp["mode"] == "flip_bool":
            lines.append(f"    m[{jt}] = !m[{jt}];")
        elif mp["mode"] == "set_neg_one":
            lines.append(f"    m[{jt}] = Q(-1n, 1n);")
        else:
            lines.append(f"    m[{jt}] = qAdd(m[{jt}], Q({mp['delta']}n, 1n));")
        lines.append("    if (verifyInvariants(m).length === 0) throw new Error('mutation missed');")
        lines.append("    mutations++; }")
    lines.extend([
        "  return { cases, poles, knees, mutations };",
        "}",
        "if (require.main === module) { console.log('PRISM_AC_SELF_TEST_OK', JSON.stringify(runSelfTests())); }",
        "",
    ])
    return "\n".join(lines)


def _emit_c11_self_tests(
    program: Mapping[str, Any],
    domain: str,
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    prefix = _safe_ident(domain, "prism_ac")
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]
    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x')}" for k in sorted(bool_inputs | num_inputs)}
    out_ids = {n: f"o_{_safe_ident(n, 'y')}" for n, _ in sup_outputs}
    sample_cases, all_cases = _stratified_cases(laws, limit=48)

    def _fill_in(d: Mapping[str, Any]) -> list[str]:
        st = [f"    {prefix}_in_t inp = {{0}};"]
        for k, v in sorted(d.items()):
            if k not in field_ids:
                continue
            fid = field_ids[k]
            if k in bool_inputs and isinstance(v, bool):
                st.append(f"    inp.has_{fid} = true; inp.{fid} = {'true' if v else 'false'};")
            elif k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool):
                st.append(f"    inp.has_{fid} = true; inp.{fid} = {_frac_lit_c(v)};")
        return st

    lines = [
        "",
        "#ifdef PRISM_AC_SELF_TEST",
        "#include <stdio.h>",
        "int main(void) {",
        "  int cases = 0, poles = 0, knees = 0, mutations = 0;",
    ]
    for inputs, expected in sample_cases:
        lines.append("  {")
        lines.extend(_fill_in(inputs))
        lines.append(f"    {prefix}_out_t out = {prefix}_evaluate(&inp);")
        for ek, ev in sorted(expected.items()):
            if ek not in out_ids:
                continue
            oid = out_ids[ek]
            if ev is None:
                lines.append(f"    if (out.has_{oid}) return 11;")
            else:
                lines.append(f"    if (!out.has_{oid}) return 11;")
                if out_is_bool[ek] and isinstance(ev, bool):
                    lines.append(f"    if (out.{oid} != {'true' if ev else 'false'}) return 12;")
                elif not out_is_bool[ek] and isinstance(ev, (int, Fraction)) and not isinstance(ev, bool):
                    lines.append(f"    if (!q_eq(out.{oid}, {_frac_lit_c(ev)})) return 13;")
        lines.append(f"    if ({prefix}_verify_invariants(&out) != 0) return 14;")
        lines.append("    cases++;")
        lines.append("  }")
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in out_ids]
            lines.append("  {")
            lines.extend(_fill_in(pinp))
            lines.append(f"    {prefix}_out_t out = {prefix}_evaluate(&inp);")
            lines.append("    (void)out;")
            for h in holes[:4]:
                lines.append(f"    if (out.has_{out_ids[h]}) return 21;")
            lines.append("    poles++;")
            lines.append("  }")
        elif kind == "guard_knee":
            lines.append("  {")
            lines.extend(_fill_in(pinp))
            lines.append(f"    {prefix}_out_t out = {prefix}_evaluate(&inp);")
            lines.append(f"    if ({prefix}_verify_invariants(&out) != 0) return 22;")
            lines.append("    knees++;")
            lines.append("  }")
    for mp in _select_mutation_probes(invariants, all_cases, set(out_ids), out_is_bool, program=program):
        oid = out_ids[mp["target"]]
        lines.append("  {")
        lines.extend(_fill_in(mp["inputs"]))
        lines.append(f"    {prefix}_out_t out = {prefix}_evaluate(&inp);")
        if mp["mode"] == "flip_bool":
            lines.append(f"    out.{oid} = !out.{oid};")
        elif mp["mode"] == "set_neg_one":
            lines.append(f"    out.{oid} = q_make(-1LL, 1LL);")
        else:
            lines.append(f"    out.{oid} = q_add(out.{oid}, q_make({mp['delta']}LL, 1LL));")
        lines.append(f"    if ({prefix}_verify_invariants(&out) == 0) return 31;")
        lines.append("    mutations++;")
        lines.append("  }")
    lines.extend([
        '  printf("PRISM_AC_SELF_TEST_OK cases=%d poles=%d knees=%d mutations=%d\\n", cases, poles, knees, mutations);',
        "  return 0;",
        "}",
        "#endif",
        "",
    ])
    return "\n".join(lines)


def _emit_rust_self_tests(
    program: Mapping[str, Any],
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]
    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x').lower()}" for k in sorted(bool_inputs | num_inputs)}
    out_ids = {n: f"o_{_safe_ident(n, 'y').lower()}" for n, _ in sup_outputs}
    sample_cases, all_cases = _stratified_cases(laws, limit=48)

    def _fill_rs(d: Mapping[str, Any]) -> list[str]:
        used = [k for k in sorted(d) if k in field_ids]
        st = ["        let mut inp = Inputs::default();" if used else "        let inp = Inputs::default();"]
        for k in used:
            v = d[k]
            fid = field_ids[k]
            if k in bool_inputs and isinstance(v, bool):
                st.append(f"        inp.{fid} = Some({'true' if v else 'false'});")
            elif k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool):
                st.append(f"        inp.{fid} = Some({_frac_lit_rs(v)});")
        return st

    lines = [
        "",
        "#[cfg(test)]",
        "mod tests {",
        "    use super::*;",
        "",
        "    #[test]",
        "    fn declared_law_witnesses_and_invariants() {",
    ]
    for inputs, expected in sample_cases:
        lines.append("        {")
        lines.extend(_fill_rs(inputs))
        lines.append("        let out = evaluate(&inp);")
        for ek, ev in sorted(expected.items()):
            if ek not in out_ids:
                continue
            oid = out_ids[ek]
            if ev is None:
                lines.append(f"        assert!(out.{oid}.is_none());")
            elif out_is_bool[ek] and isinstance(ev, bool):
                lines.append(f"        assert_eq!(out.{oid}, Some({'true' if ev else 'false'}));")
            elif not out_is_bool[ek] and isinstance(ev, (int, Fraction)) and not isinstance(ev, bool):
                lines.append(f"        assert_eq!(out.{oid}, Some({_frac_lit_rs(ev)}));")
        lines.append("        assert!(verify_invariants(&out).is_empty());")
        lines.append("        }")
    lines.extend([
        "    }",
        "",
        "    #[test]",
        "    fn empty_space_poles_and_guard_knees() {",
    ])
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in out_ids]
            lines.append("        {")
            lines.extend(_fill_rs(pinp))
            lines.append("        let out = evaluate(&inp);")
            lines.append("        let _ = &out;")
            for h in holes[:4]:
                lines.append(f"        assert!(out.{out_ids[h]}.is_none());")
            lines.append("        }")
        elif kind == "guard_knee":
            lines.append("        {")
            lines.extend(_fill_rs(pinp))
            lines.append("        let out = evaluate(&inp);")
            lines.append("        assert!(verify_invariants(&out).is_empty());")
            lines.append("        }")
    lines.extend([
        "    }",
        "",
        "    #[test]",
        "    fn conservation_mutation_is_detected() {",
    ])
    for mp in _select_mutation_probes(invariants, all_cases, set(out_ids), out_is_bool, program=program):
        oid = out_ids[mp["target"]]
        lines.append("        {")
        lines.extend(_fill_rs(mp["inputs"]))
        lines.append("        let mut out = evaluate(&inp);")
        if mp["mode"] == "flip_bool":
            lines.append(f"        out.{oid} = Some(!out.{oid}.unwrap());")
        elif mp["mode"] == "set_neg_one":
            lines.append(f"        out.{oid} = Some(Q::new(-1i128, 1i128));")
        else:
            lines.append(f"        out.{oid} = Some(out.{oid}.unwrap().add(Q::new({mp['delta']}i128, 1i128)));")
        lines.append("        assert!(!verify_invariants(&out).is_empty());")
        lines.append("        }")
    lines.extend([
        "    }",
        "}",
        "",
    ])
    return "\n".join(lines)


def _emit_julia_self_tests(
    program: Mapping[str, Any],
    domain: str,
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    mod_name = "PrismAC_" + _safe_ident(domain)
    sample_cases, all_cases = _stratified_cases(laws, limit=48)
    supported = {n for n, r in (program.get("outputs") or {}).items() if _is_supported_rule(r)}

    def _jl_val(v: Any) -> str:
        if isinstance(v, bool):
            return "true" if v else "false"
        if v is None:
            return "nothing"
        if isinstance(v, str):
            return _jl_str(v)
        if isinstance(v, (int, Fraction)):
            return _frac_lit_jl(v)
        return _jl_str(str(v))

    def _jl_in(d: Mapping[str, Any]) -> str:
        pairs = ", ".join(f"{_jl_str(k)} => {_jl_val(v)}" for k, v in sorted(d.items()))
        return f"Dict{{String, Any}}({pairs})"

    lines = [
        "",
        "using Test",
        f"using .{mod_name}",
        "",
        f"@testset {_jl_str(f'Prism .AC {domain} self-tests')} begin",
        "    cases = 0",
        "    poles = 0",
        "    knees = 0",
        "    mutations = 0",
        '    @testset "declared_law_witnesses_and_invariants" begin',
    ]
    for inputs, expected in sample_cases:
        lines.append(f"        out = evaluate({_jl_in(inputs)})")
        for ek, ev in sorted(expected.items()):
            if ek not in supported:
                continue
            jek = _jl_str(ek)
            if isinstance(ev, bool):
                lines.append(f"        @test get(out, {jek}, nothing) === {'true' if ev else 'false'}")
            elif ev is None:
                lines.append(f"        @test haskey(out, {jek}) && out[{jek}] === nothing")
            elif isinstance(ev, str):
                lines.append(f"        @test get(out, {jek}, nothing) == {_jl_str(ev)}")
            elif isinstance(ev, (int, Fraction)):
                lines.append(f"        @test get(out, {jek}, nothing) == {_frac_lit_jl(ev)}")
        lines.append("        @test isempty(verify_invariants(out))")
        lines.append("        cases += 1")
    lines.extend([
        "    end",
        '    @testset "empty_space_poles_and_guard_knees" begin',
    ])
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in supported]
            lines.append(f"        po = evaluate({_jl_in(pinp)})")
            for h in holes[:4]:
                lines.append(f"        @test !haskey(po, {_jl_str(h)})")
            lines.append("        poles += 1")
        elif kind == "guard_knee":
            lines.append(f"        ko = evaluate({_jl_in(pinp)})")
            lines.append("        @test isempty(verify_invariants(ko))")
            lines.append("        knees += 1")
    lines.extend([
        "    end",
        '    @testset "conservation_mutation_is_detected" begin',
    ])
    for mp in _select_mutation_probes(invariants, all_cases, supported, program=program):
        jt = _jl_str(mp["target"])
        lines.append(f"        mut = copy(evaluate({_jl_in(mp['inputs'])}))")
        if mp["mode"] == "flip_bool":
            lines.append(f"        mut[{jt}] = !mut[{jt}]")
        elif mp["mode"] == "set_neg_one":
            lines.append(f"        mut[{jt}] = (big(-1) // big(1))")
        else:
            lines.append(f"        mut[{jt}] = mut[{jt}] + (big({mp['delta']}) // big(1))")
        lines.append("        @test !isempty(verify_invariants(mut))")
        lines.append("        mutations += 1")
    lines.extend([
        "    end",
        '    println("PRISM_AC_SELF_TEST_OK cases=$(cases) poles=$(poles) knees=$(knees) mutations=$(mutations)")',
        "end",
        "",
    ])
    return "\n".join(lines)


def _emit_fortran_self_tests(
    program: Mapping[str, Any],
    domain: str,
    laws: Sequence[Any],
    invariants: Sequence[Mapping[str, Any]],
    probes: Sequence[Mapping[str, Any]],
) -> str:
    prefix = _safe_ident(domain, "prism_ac").lower()[:44]
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]
    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x').lower()}" for k in sorted(bool_inputs | num_inputs)}
    out_ids = {n: f"o_{_safe_ident(n, 'y').lower()}" for n, _ in sup_outputs}
    sample_cases, all_cases = _stratified_cases(laws, limit=48)

    def _fill_f(d: Mapping[str, Any]) -> list[str]:
        st = [f"  inp = {prefix}_in_t()"]
        for k, v in sorted(d.items()):
            if k not in field_ids:
                continue
            fid = field_ids[k]
            if k in bool_inputs and isinstance(v, bool):
                st.append(f"  inp%has_{fid} = .true.")
                st.append(f"  inp%{fid} = {'.true.' if v else '.false.'}")
            elif k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool):
                st.append(f"  inp%has_{fid} = .true.")
                st.append(f"  inp%{fid} = {_frac_lit_f(v)}")
        return st

    raw_lines = [
        "",
        f"program {prefix}_self_test",
        "  use, intrinsic :: iso_fortran_env, only: int64",
        f"  use {prefix}_ac",
        "  implicit none",
        f"  type({prefix}_in_t) :: inp",
        f"  type({prefix}_out_t) :: out",
        "  integer :: cases, poles, knees, mutations",
        "  cases = 0",
        "  poles = 0",
        "  knees = 0",
        "  mutations = 0",
    ]
    for inputs, expected in sample_cases:
        raw_lines.extend(_fill_f(inputs))
        raw_lines.append(f"  out = {prefix}_evaluate(inp)")
        for ek, ev in sorted(expected.items()):
            if ek not in out_ids:
                continue
            oid = out_ids[ek]
            if ev is None:
                raw_lines.append(f"  if (out%has_{oid}) error stop 11")
            else:
                raw_lines.append(f"  if (.not. out%has_{oid}) error stop 11")
                if out_is_bool[ek] and isinstance(ev, bool):
                    raw_lines.append(f"  if (out%{oid} .neqv. {'.true.' if ev else '.false.'}) error stop 12")
                elif not out_is_bool[ek] and isinstance(ev, (int, Fraction)) and not isinstance(ev, bool):
                    raw_lines.append(f"  if (.not. q_eq(out%{oid}, {_frac_lit_f(ev)})) error stop 13")
        raw_lines.append(f"  if ({prefix}_verify_invariants(out) /= 0) error stop 14")
        raw_lines.append("  cases = cases + 1")
    for pr in probes[:16]:
        kind = pr.get("kind")
        pinp = pr.get("inputs") or {}
        if not isinstance(pinp, Mapping) or not pinp:
            continue
        if kind == "rational_pole":
            holes = [h for h in (pr.get("unknown_holes") or []) if h in out_ids]
            raw_lines.extend(_fill_f(pinp))
            raw_lines.append(f"  out = {prefix}_evaluate(inp)")
            for h in holes[:4]:
                raw_lines.append(f"  if (out%has_{out_ids[h]}) error stop 21")
            raw_lines.append("  poles = poles + 1")
        elif kind == "guard_knee":
            raw_lines.extend(_fill_f(pinp))
            raw_lines.append(f"  out = {prefix}_evaluate(inp)")
            raw_lines.append(f"  if ({prefix}_verify_invariants(out) /= 0) error stop 22")
            raw_lines.append("  knees = knees + 1")
    for mp in _select_mutation_probes(invariants, all_cases, set(out_ids), out_is_bool, program=program):
        oid = out_ids[mp["target"]]
        raw_lines.extend(_fill_f(mp["inputs"]))
        raw_lines.append(f"  out = {prefix}_evaluate(inp)")
        if mp["mode"] == "flip_bool":
            raw_lines.append(f"  out%{oid} = .not. out%{oid}")
        elif mp["mode"] == "set_neg_one":
            raw_lines.append(f"  out%{oid} = q_make(-1_int64, 1_int64)")
        else:
            raw_lines.append(f"  out%{oid} = q_add(out%{oid}, q_make({mp['delta']}_int64, 1_int64))")
        raw_lines.append(f"  if ({prefix}_verify_invariants(out) == 0) error stop 31")
        raw_lines.append("  mutations = mutations + 1")
    raw_lines.extend([
        '  print "(A,I0,A,I0,A,I0,A,I0)", &',
        '      "PRISM_AC_SELF_TEST_OK cases=", cases, " poles=", poles, &',
        '      " knees=", knees, " mutations=", mutations',
        f"end program {prefix}_self_test",
        "",
    ])
    wrapped: list[str] = []
    for ln in raw_lines:
        wrapped.extend(_wrap_f2008(ln))
    return "\n".join(wrapped)


def emit_code(
    program: Mapping[str, Any],
    domain: str = "domain",
    *,
    language: str = "python",
    invariants: Sequence[Mapping[str, Any]] | None = None,
    with_tests: bool = False,
    laws: Sequence[Any] | None = None,
    probes: Sequence[Mapping[str, Any]] | None = None,
) -> str:
    """Synthesize standalone exact-rational code + conservation checks (+ optional self-tests) from a compiled `.ac` program."""
    lang = str(language or "python").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported language {language!r}; choose from {', '.join(SUPPORTED_LANGUAGES)}")
    invs = list(invariants or [])
    if lang == "python":
        code = _emit_python(program, domain, invs)
        if with_tests and laws:
            code += _emit_python_self_tests(program, laws, invs, list(probes or []))
        return code
    if lang == "julia":
        code = _emit_julia(program, domain, invs)
        if with_tests and laws:
            code += _emit_julia_self_tests(program, domain, laws, invs, list(probes or []))
        return code
    if lang == "c":
        code = _emit_c11(program, domain, invs)
        if with_tests and laws:
            code += _emit_c11_self_tests(program, domain, laws, invs, list(probes or []))
        return code
    if lang == "fortran":
        code = _emit_fortran2008(program, domain, invs)
        if with_tests and laws:
            code += _emit_fortran_self_tests(program, domain, laws, invs, list(probes or []))
        return code
    if lang == "rust":
        code = _emit_rust2021(program, domain, invs)
        if with_tests and laws:
            code += _emit_rust_self_tests(program, laws, invs, list(probes or []))
        return code
    code = _emit_javascript(program, domain, invs)
    if with_tests and laws:
        code += _emit_js_self_tests(program, laws, invs, list(probes or []))
    return code


# ---------------------------------------------------------------------------
# ISO C11 Codegen (strict -std=c11 -Wall -Wextra -Werror, exact int64_t Q)
# ---------------------------------------------------------------------------


_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1
_I128_MIN = -(1 << 127)
_I128_MAX = (1 << 127) - 1


def _int64_lit_c(n: int) -> str:
    if n < _INT64_MIN or n > _INT64_MAX:
        raise ValueError(f"integer literal {n} exceeds 64-bit signed int64_t range for C11 codegen")
    if n == _INT64_MIN:
        return "(-9223372036854775807LL - 1LL)"
    return f"{n}LL"


def _frac_lit_c(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"q_make({_int64_lit_c(f.numerator)}, {_int64_lit_c(f.denominator)})"


def _poly_c(terms: Sequence[Sequence[Any]], field_ids: Mapping[str, str]) -> str:
    if not terms:
        return "q_make(0LL, 1LL)"
    parts = []
    for c, names in terms:
        expr = _frac_lit_c(c)
        for k in names:
            expr = f"q_mul({expr}, in->{field_ids[k]})"
        parts.append(expr)
    acc = parts[0]
    for p in parts[1:]:
        acc = f"q_add({acc}, {p})"
    return acc


def _c_decision_info(rule: Mapping[str, Any]) -> tuple[bool, set[str], set[str]] | None:
    """Return `(out_is_bool, bool_fields, num_fields)` if a decision tree compiles cleanly to C11/Fortran/Rust."""
    if not _is_supported_decision(rule):
        return None
    tree = rule["program"]["tree"]
    bool_fields: set[str] = set()
    num_fields: set[str] = set()
    copied_fields: set[str] = set()
    leaf_kinds: set[str] = set()
    stack = [tree]
    while stack:
        node = stack.pop()
        if "unknown" in node:
            continue
        if "test" in node:
            op, key, arg = node["test"]
            if op == "greater":
                num_fields.add(key)
                num_fields.add(arg)
            elif op == "equals":
                if isinstance(arg, bool):
                    bool_fields.add(key)
                elif isinstance(arg, (int, float, Fraction)):
                    num_fields.add(key)
                else:
                    return None
            else:
                # C11/Fortran/Rust gate rules on all inputs present and use typed structs;
                # omit given/present/numeric (string-parsing) decision trees cleanly.
                return None
            stack.extend(node["branches"])
        elif "emit" in node:
            op, val = node["emit"][0]
            if op == "copy":
                copied_fields.add(val)
                leaf_kinds.add("num")
            elif op == "literal":
                if isinstance(val, bool):
                    leaf_kinds.add("bool")
                elif val is None:
                    continue
                elif isinstance(val, (int, float, Fraction)):
                    leaf_kinds.add("num")
                else:
                    return None
            else:
                return None
    # Only accept `copy` leaves when every copied field is already proven numeric by a test in this tree
    # (prevents miscompiling string or bool copies as PrismQ).
    if not copied_fields.issubset(num_fields):
        return None
    if (bool_fields & num_fields) or len(leaf_kinds) != 1:
        return None
    return (next(iter(leaf_kinds)) == "bool", bool_fields, num_fields)


def _is_c_supported_rule(rule: Mapping[str, Any]) -> bool:
    form = rule.get("form")
    if form in ("polynomial", "guarded", "rational", "piecewise", "minmax", "mod_affine", "div_affine", "remainder", "quotient"):
        return True
    if form == "predicate":
        return rule.get("op") in (
            "bool_and", "bool_or", "eq_zero", "ne_zero", "le_zero", "lt_zero",
            "abs_le", "abs_lt", "interval", "ge", "le",
        )
    if form == "decision":
        return _c_decision_info(rule) is not None
    return False


def _c_collect_io(sup_outputs: Sequence[tuple[str, Mapping[str, Any]]]) -> tuple[set[str], set[str], dict[str, bool]]:
    bool_inputs: set[str] = set()
    num_inputs: set[str] = set()
    out_is_bool: dict[str, bool] = {}
    for n, rule in sup_outputs:
        form = rule.get("form")
        if form == "predicate":
            out_is_bool[n] = True
            if rule.get("op") in ("bool_and", "bool_or"):
                bool_inputs.update(fields(rule))
            else:
                num_inputs.update(fields(rule))
        elif form == "decision":
            info = _c_decision_info(rule)
            assert info is not None
            out_is_bool[n] = info[0]
            bool_inputs.update(info[1])
            num_inputs.update(info[2])
        else:
            out_is_bool[n] = False
            num_inputs.update(fields(rule))
    num_inputs -= bool_inputs
    return bool_inputs, num_inputs, out_is_bool


def _emit_c_decision_tree(oid: str, node: Mapping[str, Any], field_ids: Mapping[str, str], indent: str) -> list[str]:
    if "unknown" in node:
        return [f"{indent}(void)0;"]
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            return [f"{indent}out.{oid} = in->{field_ids[val]};", f"{indent}out.has_{oid} = true;"]
        if val is None:
            return [f"{indent}out.has_{oid} = false;"]
        if isinstance(val, bool):
            return [f"{indent}out.{oid} = {'true' if val else 'false'};", f"{indent}out.has_{oid} = true;"]
        return [f"{indent}out.{oid} = {_frac_lit_c(val)};", f"{indent}out.has_{oid} = true;"]
    op, key, arg = node["test"]
    if op == "greater":
        cond = f"q_cmp(in->{field_ids[key]}, in->{field_ids[arg]}) > 0"
    elif op == "equals":
        if isinstance(arg, bool):
            cond = f"(in->{field_ids[key]} == {'true' if arg else 'false'})"
        else:
            cond = f"q_eq(in->{field_ids[key]}, {_frac_lit_c(arg)})"
    else:
        cond = f"in->has_{field_ids[key]}"
    lo_b, hi_b = node["branches"]
    lines = [f"{indent}if ({cond}) {{"]
    lines.extend(_emit_c_decision_tree(oid, hi_b, field_ids, indent + "    "))
    lines.append(f"{indent}}} else {{")
    lines.extend(_emit_c_decision_tree(oid, lo_b, field_ids, indent + "    "))
    lines.append(f"{indent}}}")
    return lines


def _emit_f_decision_tree(oid: str, node: Mapping[str, Any], field_ids: Mapping[str, str], indent: str) -> list[str]:
    if "unknown" in node:
        return [f"{indent}! unknown leaf"]
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            return [f"{indent}out%{oid} = inp%{field_ids[val]}", f"{indent}out%has_{oid} = .true."]
        if val is None:
            return [f"{indent}out%has_{oid} = .false."]
        if isinstance(val, bool):
            return [f"{indent}out%{oid} = {'.true.' if val else '.false.'}", f"{indent}out%has_{oid} = .true."]
        return [f"{indent}out%{oid} = {_frac_lit_f(val)}", f"{indent}out%has_{oid} = .true."]
    op, key, arg = node["test"]
    if op == "greater":
        cond = f"q_cmp(inp%{field_ids[key]}, inp%{field_ids[arg]}) > 0"
    elif op == "equals":
        if isinstance(arg, bool):
            cond = f"(inp%{field_ids[key]} .eqv. {'.true.' if arg else '.false.'})"
        else:
            cond = f"q_eq(inp%{field_ids[key]}, {_frac_lit_f(arg)})"
    else:
        cond = f"inp%has_{field_ids[key]}"
    lo_b, hi_b = node["branches"]
    lines = [f"{indent}if ({cond}) then"]
    lines.extend(_emit_f_decision_tree(oid, hi_b, field_ids, indent + "  "))
    lines.append(f"{indent}else")
    lines.extend(_emit_f_decision_tree(oid, lo_b, field_ids, indent + "  "))
    lines.append(f"{indent}end if")
    return lines


def _emit_rs_decision_tree(oid: str, node: Mapping[str, Any], field_ids: Mapping[str, str], indent: str) -> list[str]:
    if "unknown" in node:
        return [f"{indent}// unknown leaf"]
    if "emit" in node:
        op, val = node["emit"][0]
        if op == "copy":
            return [f"{indent}out.{oid} = inp.{field_ids[val]};"]
        if val is None:
            return [f"{indent}out.{oid} = None;"]
        if isinstance(val, bool):
            return [f"{indent}out.{oid} = Some({'true' if val else 'false'});"]
        return [f"{indent}out.{oid} = Some({_frac_lit_rs(val)});"]
    op, key, arg = node["test"]
    if op == "greater":
        cond = f"inp.{field_ids[key]}.unwrap().cmp_q(inp.{field_ids[arg]}.unwrap()) > 0"
    elif op == "equals":
        if isinstance(arg, bool):
            cond = f"inp.{field_ids[key]}.unwrap() == {'true' if arg else 'false'}"
        else:
            cond = f"inp.{field_ids[key]}.unwrap() == {_frac_lit_rs(arg)}"
    else:
        cond = f"inp.{field_ids[key]}.is_some()"
    lo_b, hi_b = node["branches"]
    lines = [f"{indent}if {cond} {{"]
    lines.extend(_emit_rs_decision_tree(oid, hi_b, field_ids, indent + "    "))
    lines.append(f"{indent}}} else {{")
    lines.extend(_emit_rs_decision_tree(oid, lo_b, field_ids, indent + "    "))
    lines.append(f"{indent}}}")
    return lines


def _emit_c11(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    prefix = _safe_ident(domain, "prism_ac")
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]

    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    all_inputs = sorted(bool_inputs | num_inputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x')}" for k in all_inputs}
    out_ids = {n: f"o_{_safe_ident(n, 'y')}" for n, _ in sup_outputs}

    lines = [
        f"/* Synthesized from Prism .AC domain `{domain}` — ISO C11 exact int64_t rational + conservation contracts. */",
        "#ifndef PRISM_AC_" + prefix.upper() + "_H",
        "#define PRISM_AC_" + prefix.upper() + "_H",
        "",
        "#include <stdbool.h>",
        "#include <stdint.h>",
        "",
        "#if defined(__GNUC__) || defined(__clang__)",
        "#define PRISM_AC_UNUSED __attribute__((unused))",
        "#else",
        "#define PRISM_AC_UNUSED",
        "#endif",
        "",
        "typedef struct { int64_t n; int64_t d; } PrismQ;",
        "",
        "PRISM_AC_UNUSED static inline uint64_t prism_u64_abs(int64_t x) {",
        "    return x < 0 ? (uint64_t)(-(x + 1)) + 1ULL : (uint64_t)x;",
        "}",
        "PRISM_AC_UNUSED static inline int64_t prism_q_gcd(int64_t a, int64_t b) {",
        "    uint64_t ua = prism_u64_abs(a), ub = prism_u64_abs(b);",
        "    while (ub != 0ULL) { uint64_t t = ua % ub; ua = ub; ub = t; }",
        "    return ua ? (int64_t)ua : 1LL;",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_make(int64_t n, int64_t d) {",
        "    if (d < 0) { n = -n; d = -d; }",
        "    int64_t g = prism_q_gcd(n, d);",
        "    PrismQ r = { n / g, d / g };",
        "    return r;",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_add(PrismQ a, PrismQ b) {",
        "    int64_t g = prism_q_gcd(a.d, b.d);",
        "    int64_t bd = b.d / g, ad = a.d / g;",
        "    return q_make(a.n * bd + b.n * ad, ad * b.d);",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_sub(PrismQ a, PrismQ b) {",
        "    int64_t g = prism_q_gcd(a.d, b.d);",
        "    int64_t bd = b.d / g, ad = a.d / g;",
        "    return q_make(a.n * bd - b.n * ad, ad * b.d);",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_mul(PrismQ a, PrismQ b) {",
        "    int64_t g1 = prism_q_gcd(a.n, b.d), g2 = prism_q_gcd(b.n, a.d);",
        "    return q_make((a.n / g1) * (b.n / g2), (a.d / g2) * (b.d / g1));",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_div(PrismQ a, PrismQ b) {",
        "    int64_t g1 = prism_q_gcd(a.n, b.n), g2 = prism_q_gcd(a.d, b.d);",
        "    return q_make((a.n / g1) * (b.d / g2), (a.d / g2) * (b.n / g1));",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_abs(PrismQ a) { PrismQ r = { a.n < 0 ? -a.n : a.n, a.d }; return r; }",
        "PRISM_AC_UNUSED static inline int q_cmp(PrismQ a, PrismQ b) {",
        "    int64_t lhs = a.n * b.d, rhs = b.n * a.d;",
        "    return lhs < rhs ? -1 : (lhs > rhs ? 1 : 0);",
        "}",
        "PRISM_AC_UNUSED static inline bool q_eq(PrismQ a, PrismQ b) { return a.n == b.n && a.d == b.d; }",
        "PRISM_AC_UNUSED static inline PrismQ q_floor_div(PrismQ a, PrismQ b) {",
        "    int64_t num = a.n * b.d, den = a.d * b.n;",
        "    int64_t q = num / den, r = num % den;",
        "    if (r != 0 && ((r < 0) != (den < 0))) q -= 1;",
        "    return q_make(q, 1);",
        "}",
        "PRISM_AC_UNUSED static inline PrismQ q_mod(PrismQ a, PrismQ b) { return q_sub(a, q_mul(b, q_floor_div(a, b))); }",
        "PRISM_AC_UNUSED static inline PrismQ q_pow(PrismQ a, int e) {",
        "    PrismQ r = q_make(1, 1);",
        "    for (int i = 0; i < e; ++i) r = q_mul(r, a);",
        "    return r;",
        "}",
        "",
        f"typedef struct {{",
    ]
    if all_inputs:
        for k in all_inputs:
            fid = field_ids[k]
            ctype = "bool" if k in bool_inputs else "PrismQ"
            lines.append(f"    bool has_{fid}; {ctype} {fid};")
    else:
        lines.append("    int _unused;")
    lines.append(f"}} {prefix}_in_t;")
    lines.append("")
    lines.append("typedef struct {")
    if sup_outputs:
        for n, _ in sup_outputs:
            oid = out_ids[n]
            ctype = "bool" if out_is_bool[n] else "PrismQ"
            lines.append(f"    bool has_{oid}; {ctype} {oid};")
    else:
        lines.append("    int _unused;")
    lines.append(f"}} {prefix}_out_t;")
    lines.append("")
    lines.append(f"PRISM_AC_UNUSED static inline {prefix}_out_t {prefix}_evaluate(const {prefix}_in_t *in_raw) {{")
    lines.append(f"    {prefix}_in_t _in_local = *in_raw;")
    for k, v in sorted((program.get("defaults") or {}).items()):
        if k not in field_ids:
            continue
        fid = field_ids[k]
        if k in bool_inputs and isinstance(v, bool):
            lines.append(f"    if (!_in_local.has_{fid}) {{ _in_local.has_{fid} = true; _in_local.{fid} = {'true' if v else 'false'}; }}")
        elif k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool):
            lines.append(f"    if (!_in_local.has_{fid}) {{ _in_local.has_{fid} = true; _in_local.{fid} = {_frac_lit_c(v)}; }}")
    lines.append(f"    const {prefix}_in_t *in = &_in_local;")
    lines.append(f"    {prefix}_out_t out = {{0}};")
    lines.append("    (void)in;")

    for n, rule in sup_outputs:
        oid = out_ids[n]
        form = rule["form"]
        req = sorted(fields(rule))
        cond = " && ".join(f"in->has_{field_ids[k]}" for k in req) or "true"
        lines.append(f"    if ({cond}) {{")
        if form == "polynomial":
            lines.append(f"        out.{oid} = {_poly_c(rule['terms'], field_ids)};")
            lines.append(f"        out.has_{oid} = true;")
        elif form == "guarded":
            lines.append(f"        PrismQ _val = {_poly_c(rule['terms'], field_ids)};")
            emitted_g = False
            for g in rule.get("guards") or ():
                subj = "_val" if g.get("field") is None else f"in->{field_ids[g['field']]}"
                tests = []
                if g.get("low") is not None:
                    tests.append(f"(q_cmp({subj}, {_frac_lit_c(g['low'])}) < 0)")
                if g.get("high") is not None:
                    tests.append(f"(q_cmp({subj}, {_frac_lit_c(g['high'])}) > 0)")
                if tests:
                    kw = "else if" if emitted_g else "if"
                    lines.append(f"        {kw} ({' || '.join(tests)}) _val = {_frac_lit_c(g['value'])};")
                    emitted_g = True
            lines.append(f"        out.{oid} = _val;")
            lines.append(f"        out.has_{oid} = true;")
        elif form == "rational":
            lines.append(f"        PrismQ _num = {_poly_c(rule['numerator'], field_ids)};")
            lines.append(f"        PrismQ _den = {_poly_c(rule['denominator'], field_ids)};")
            lines.append(f"        if (_den.n != 0) {{ out.{oid} = q_div(_num, _den); out.has_{oid} = true; }}")
        elif form == "piecewise":
            fid = field_ids[rule["field"]]
            if "high_threshold" in rule:
                lines.append(f"        if (q_cmp(in->{fid}, {_frac_lit_c(rule['threshold'])}) <= 0) out.{oid} = {_poly_c(rule['left'], field_ids)};")
                lines.append(f"        else if (q_cmp(in->{fid}, {_frac_lit_c(rule['high_threshold'])}) >= 0) out.{oid} = {_poly_c(rule['right'], field_ids)};")
                lines.append(f"        else out.{oid} = {_poly_c(rule['mid'], field_ids)};")
            else:
                lines.append(f"        if (q_cmp(in->{fid}, {_frac_lit_c(rule['threshold'])}) <= 0) out.{oid} = {_poly_c(rule['left'], field_ids)};")
                lines.append(f"        else out.{oid} = {_poly_c(rule['right'], field_ids)};")
            lines.append(f"        out.has_{oid} = true;")
        elif form == "minmax":
            cmp_check = "<= 0" if rule["op"] == "min" else ">= 0"
            lines.append(f"        PrismQ _lv = {_poly_c(rule['left'], field_ids)};")
            lines.append(f"        PrismQ _rv = {_poly_c(rule['right'], field_ids)};")
            lines.append(f"        out.{oid} = q_cmp(_lv, _rv) {cmp_check} ? _lv : _rv;")
            lines.append(f"        out.has_{oid} = true;")
        elif form in ("mod_affine", "div_affine"):
            mod_expr = f"in->{field_ids[rule['modulus_field']]}" if "modulus_field" in rule else _frac_lit_c(rule["modulus"])
            fn = "q_mod" if form == "mod_affine" else "q_floor_div"
            lines.append(f"        PrismQ _val = {_poly_c(rule['terms'], field_ids)};")
            lines.append(f"        PrismQ _mod = {mod_expr};")
            lines.append(f"        if (_mod.n > 0) {{ out.{oid} = {fn}(_val, _mod); out.has_{oid} = true; }}")
        elif form in ("remainder", "quotient"):
            fn = "q_mod" if form == "remainder" else "q_floor_div"
            off = int(rule.get("offset", 0))
            mod = int(rule["modulus"])
            lines.append(f"        out.{oid} = {fn}(q_add(in->{field_ids[rule['field']]}, q_make({off}LL, 1LL)), q_make({mod}LL, 1LL));")
            lines.append(f"        out.has_{oid} = true;")
        elif form == "predicate":
            op = rule["op"]
            if op in ("bool_and", "bool_or"):
                joiner = " && " if op == "bool_and" else " || "
                expr = joiner.join(f"(in->{field_ids[k]} == {'true' if pol else 'false'})" for k, pol in rule["literals"])
                lines.append(f"        out.{oid} = ({expr});")
            elif op == "eq_zero":
                lines.append(f"        out.{oid} = ({_poly_c(rule['terms'], field_ids)}).n == 0;")
            elif op == "ne_zero":
                lines.append(f"        out.{oid} = ({_poly_c(rule['terms'], field_ids)}).n != 0;")
            elif op == "le_zero":
                lines.append(f"        out.{oid} = ({_poly_c(rule['terms'], field_ids)}).n <= 0;")
            elif op == "lt_zero":
                lines.append(f"        out.{oid} = ({_poly_c(rule['terms'], field_ids)}).n < 0;")
            elif op in ("abs_le", "abs_lt"):
                cmp_check = "<= 0" if op == "abs_le" else "< 0"
                rhs = f"in->{field_ids[rule['right']]}" if rule.get("right") else "q_make(0LL, 1LL)"
                lines.append(f"        out.{oid} = q_cmp(q_abs(q_sub(in->{field_ids[rule['left']]}, {rhs})), in->{field_ids[rule['radius']]}) {cmp_check};")
            elif op == "interval":
                fid = field_ids[rule["field"]]
                lines.append(f"        out.{oid} = q_cmp({_frac_lit_c(rule['low'])}, in->{fid}) <= 0 && q_cmp(in->{fid}, {_frac_lit_c(rule['high'])}) <= 0;")
            elif op == "ge":
                lines.append(f"        out.{oid} = q_cmp(in->{field_ids[rule['field']]}, {_frac_lit_c(rule['threshold'])}) >= 0;")
            elif op == "le":
                lines.append(f"        out.{oid} = q_cmp(in->{field_ids[rule['field']]}, {_frac_lit_c(rule['threshold'])}) <= 0;")
            lines.append(f"        out.has_{oid} = true;")
        elif form == "decision":
            lines.extend(_emit_c_decision_tree(oid, rule["program"]["tree"], field_ids, "        "))
        lines.append("    }")

    lines.append("    return out;")
    lines.append("}")
    lines.append("")
    lines.append(f"PRISM_AC_UNUSED static inline int {prefix}_verify_invariants(const {prefix}_out_t *out) {{")
    lines.append("    int violations = 0;")
    lines.append("    (void)out;")
    for inv in invariants:
        kind = inv.get("kind")
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " && ".join(f"out->has_{out_ids[n]}" for _, n in inv["terms"])
            acc = f"q_mul({_frac_lit_c(inv['terms'][0][0])}, out->{out_ids[inv['terms'][0][1]]})"
            for c, n in inv["terms"][1:]:
                acc = f"q_add({acc}, q_mul({_frac_lit_c(c)}, out->{out_ids[n]}))"
            rhs = _frac_lit_c(inv.get("rhs", 0))
            lines.append(f"    if ({present} && !q_eq({acc}, {rhs})) violations++;")
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            if all(k in out_ids and out_is_bool[k] for k in bouts):
                present = " && ".join(f"out->has_{out_ids[k]}" for k in bouts)
                bsum = " + ".join(f"(out->{out_ids[k]} ? 1 : 0)" for k in bouts)
                lines.append(f"    if ({present} && (({bsum}) != 1)) violations++;")
        elif kind == "quadratic_conservation" and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " && ".join(f"out->has_{out_ids[n]}" for _, n in inv["terms"])
            c0, n0 = inv["terms"][0]
            acc = f"q_mul({_frac_lit_c(c0)}, q_mul(out->{out_ids[n0]}, out->{out_ids[n0]}))"
            for c, n in inv["terms"][1:]:
                acc = f"q_add({acc}, q_mul({_frac_lit_c(c)}, q_mul(out->{out_ids[n]}, out->{out_ids[n]})))"
            rhs = _frac_lit_c(inv.get("rhs", 0))
            lines.append(f"    if ({present} && !q_eq({acc}, {rhs})) violations++;")
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            if not all(n in out_ids and not out_is_bool[n] for _, n in exps):
                continue
            names = sorted({n for _, n in exps})
            present = " && ".join(f"out->has_{out_ids[n]}" for n in names)
            pos = [f"q_pow(out->{out_ids[n]}, {e})" if e != 1 else f"out->{out_ids[n]}" for e, n in exps if e > 0]
            neg = [f"q_pow(out->{out_ids[n]}, {-e})" if e != -1 else f"out->{out_ids[n]}" for e, n in exps if e < 0]
            l_acc = pos[0] if pos else "q_make(1LL, 1LL)"
            for f in pos[1:]:
                l_acc = f"q_mul({l_acc}, {f})"
            r_acc = _frac_lit_c(inv.get("rhs", 1))
            for f in neg:
                r_acc = f"q_mul({r_acc}, {f})"
            lines.append(f"    if ({present} && !q_eq({l_acc}, {r_acc})) violations++;")
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                if rk in out_ids and not out_is_bool[rk]:
                    oid = out_ids[rk]
                    if mod_b is not None:
                        lines.append(f"    if (out->has_{oid} && (out->{oid}.n < 0 || q_cmp(out->{oid}, {_frac_lit_c(mod_b)}) >= 0)) violations++;")
                    else:
                        lines.append(f"    if (out->has_{oid} && out->{oid}.n < 0) violations++;")
    lines.append("    return violations;")
    lines.append("}")
    lines.append("")
    lines.append("#endif")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# ISO Fortran 2008 Codegen (pure functions, -std=f2008 -Wall -Werror, int64 Q)
# ---------------------------------------------------------------------------


def _wrap_f2008(line: str, limit: int = 110) -> list[str]:
    """Wrap a free-form Fortran 2008 line cleanly within 132-column ISO standard limit."""
    if line.lstrip().startswith("!"):
        return [line[:120]]
    if len(line) <= limit:
        return [line]
    lead = len(line) - len(line.lstrip(" "))
    # Clamp indentation on deeply nested trees so continuation lines always make forward progress.
    if lead >= limit - 16:
        line = " " * 20 + line.lstrip(" ")
        if len(line) <= limit:
            return [line]
    indent = " " * min(lead + 4, 24)
    out: list[str] = []
    cur = line
    while len(cur) > limit:
        cut = -1
        for sep in (" .and. ", " .or. ", ", ", " + "):
            pos = cur.rfind(sep, 0, limit - 2)
            if pos > len(indent):
                cut = pos + len(sep)
                break
        if cut <= 0:
            pos = cur.rfind(" ", 0, limit - 2)
            cut = pos + 1 if pos > len(indent) else limit - 2
        head = cur[:cut].rstrip()
        tail = cur[cut:].lstrip()
        if not head or not tail or len(indent) + len(tail) >= len(cur):
            break
        out.append(head + " &")
        cur = indent + tail
    out.append(cur)
    return out


def _int64_lit_f(n: int) -> str:
    if n < _INT64_MIN or n > _INT64_MAX:
        raise ValueError(f"integer literal {n} exceeds 64-bit signed int64 range for Fortran 2008 codegen")
    if n == _INT64_MIN:
        return "(-9223372036854775807_int64 - 1_int64)"
    return f"{n}_int64"


def _frac_lit_f(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"q_make({_int64_lit_f(f.numerator)}, {_int64_lit_f(f.denominator)})"


def _poly_f(terms: Sequence[Sequence[Any]], field_ids: Mapping[str, str]) -> str:
    if not terms:
        return "q_make(0_int64, 1_int64)"
    parts = []
    for c, names in terms:
        expr = _frac_lit_f(c)
        for k in names:
            expr = f"q_mul({expr}, inp%{field_ids[k]})"
        parts.append(expr)
    acc = parts[0]
    for p in parts[1:]:
        acc = f"q_add({acc}, {p})"
    return acc


def _emit_fortran2008(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    prefix = _safe_ident(domain, "prism_ac").lower()[:44]
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]

    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    all_inputs = sorted(bool_inputs | num_inputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x').lower()}" for k in all_inputs}
    out_ids = {n: f"o_{_safe_ident(n, 'y').lower()}" for n, _ in sup_outputs}

    raw_lines = [
        f"! Synthesized from Prism .AC domain `{domain}` -- ISO Fortran 2008 pure int64 rational module.",
        f"module {prefix}_ac",
        "  use, intrinsic :: iso_fortran_env, only: int64",
        "  implicit none",
        "  private",
        f"  public :: prism_q, q_make, q_add, q_sub, q_mul, q_div, q_abs, q_cmp, q_eq, q_floor_div, q_mod, q_pow, {prefix}_in_t, {prefix}_out_t, {prefix}_evaluate, {prefix}_verify_invariants",
        "",
        "  type :: prism_q",
        "    integer(int64) :: n = 0_int64",
        "    integer(int64) :: d = 1_int64",
        "  end type prism_q",
        "",
        f"  type :: {prefix}_in_t",
    ]
    if all_inputs:
        for k in all_inputs:
            fid = field_ids[k]
            ftype = "logical" if k in bool_inputs else "type(prism_q)"
            default = ".false." if k in bool_inputs else "prism_q(0_int64, 1_int64)"
            raw_lines.append(f"    logical :: has_{fid} = .false.")
            raw_lines.append(f"    {ftype} :: {fid} = {default}")
    else:
        raw_lines.append("    integer :: unused = 0")
    raw_lines.append(f"  end type {prefix}_in_t")
    raw_lines.append("")
    raw_lines.append(f"  type :: {prefix}_out_t")
    if sup_outputs:
        for n, _ in sup_outputs:
            oid = out_ids[n]
            ftype = "logical" if out_is_bool[n] else "type(prism_q)"
            default = ".false." if out_is_bool[n] else "prism_q(0_int64, 1_int64)"
            raw_lines.append(f"    logical :: has_{oid} = .false.")
            raw_lines.append(f"    {ftype} :: {oid} = {default}")
    else:
        raw_lines.append("    integer :: unused = 0")
    raw_lines.append(f"  end type {prefix}_out_t")
    raw_lines.extend([
        "",
        "contains",
        "",
        "  pure integer(int64) function q_gcd(a_in, b_in) result(g)",
        "    integer(int64), intent(in) :: a_in, b_in",
        "    integer(int64) :: a, b, t",
        "    a = abs(a_in)",
        "    b = abs(b_in)",
        "    do while (b /= 0_int64)",
        "      t = mod(a, b)",
        "      a = b",
        "      b = t",
        "    end do",
        "    if (a == 0_int64) then",
        "      g = 1_int64",
        "    else",
        "      g = a",
        "    end if",
        "  end function q_gcd",
        "",
        "  pure type(prism_q) function q_make(n_in, d_in) result(r)",
        "    integer(int64), intent(in) :: n_in, d_in",
        "    integer(int64) :: nn, dd, g",
        "    nn = n_in",
        "    dd = d_in",
        "    if (dd < 0_int64) then",
        "      nn = -nn",
        "      dd = -dd",
        "    end if",
        "    g = q_gcd(nn, dd)",
        "    r = prism_q(nn / g, dd / g)",
        "  end function q_make",
        "",
        "  pure type(prism_q) function q_add(a, b) result(r)",
        "    type(prism_q), intent(in) :: a, b",
        "    r = q_make(a%n * b%d + b%n * a%d, a%d * b%d)",
        "  end function q_add",
        "",
        "  pure type(prism_q) function q_sub(a, b) result(r)",
        "    type(prism_q), intent(in) :: a, b",
        "    r = q_make(a%n * b%d - b%n * a%d, a%d * b%d)",
        "  end function q_sub",
        "",
        "  pure type(prism_q) function q_mul(a, b) result(r)",
        "    type(prism_q), intent(in) :: a, b",
        "    r = q_make(a%n * b%n, a%d * b%d)",
        "  end function q_mul",
        "",
        "  pure type(prism_q) function q_div(a, b) result(r)",
        "    type(prism_q), intent(in) :: a, b",
        "    r = q_make(a%n * b%d, a%d * b%n)",
        "  end function q_div",
        "",
        "  pure type(prism_q) function q_abs(a) result(r)",
        "    type(prism_q), intent(in) :: a",
        "    r = prism_q(abs(a%n), a%d)",
        "  end function q_abs",
        "",
        "  pure integer function q_cmp(a, b) result(c)",
        "    type(prism_q), intent(in) :: a, b",
        "    integer(int64) :: lhs, rhs",
        "    lhs = a%n * b%d",
        "    rhs = b%n * a%d",
        "    if (lhs < rhs) then",
        "      c = -1",
        "    else if (lhs > rhs) then",
        "      c = 1",
        "    else",
        "      c = 0",
        "    end if",
        "  end function q_cmp",
        "",
        "  pure logical function q_eq(a, b) result(eq)",
        "    type(prism_q), intent(in) :: a, b",
        "    eq = (a%n == b%n) .and. (a%d == b%d)",
        "  end function q_eq",
        "",
        "  pure type(prism_q) function q_floor_div(a, b) result(res)",
        "    type(prism_q), intent(in) :: a, b",
        "    integer(int64) :: num, den, q, rem",
        "    num = a%n * b%d",
        "    den = a%d * b%n",
        "    q = num / den",
        "    rem = mod(num, den)",
        "    if (rem /= 0_int64 .and. ((rem < 0_int64) .neqv. (den < 0_int64))) q = q - 1_int64",
        "    res = q_make(q, 1_int64)",
        "  end function q_floor_div",
        "",
        "  pure type(prism_q) function q_mod(a, b) result(res)",
        "    type(prism_q), intent(in) :: a, b",
        "    res = q_sub(a, q_mul(b, q_floor_div(a, b)))",
        "  end function q_mod",
        "",
        "  pure type(prism_q) function q_pow(a, e) result(res)",
        "    type(prism_q), intent(in) :: a",
        "    integer, intent(in) :: e",
        "    integer :: i",
        "    res = q_make(1_int64, 1_int64)",
        "    do i = 1, e",
        "      res = q_mul(res, a)",
        "    end do",
        "  end function q_pow",
        "",
        f"  pure type({prefix}_out_t) function {prefix}_evaluate(inp_raw) result(out)",
        f"    type({prefix}_in_t), intent(in) :: inp_raw",
        f"    type({prefix}_in_t) :: inp",
        "    type(prism_q) :: v_tmp, num_tmp, den_tmp, lv_tmp, rv_tmp, mod_tmp",
    ])
    raw_lines.append("    inp = inp_raw")
    for k, v in sorted((program.get("defaults") or {}).items()):
        if k not in field_ids:
            continue
        fid = field_ids[k]
        if k in bool_inputs and isinstance(v, bool):
            raw_lines.append(f"    if (.not. inp%has_{fid}) then")
            raw_lines.append(f"      inp%has_{fid} = .true.; inp%{fid} = {'.true.' if v else '.false.'}")
            raw_lines.append("    end if")
        elif k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool):
            raw_lines.append(f"    if (.not. inp%has_{fid}) then")
            raw_lines.append(f"      inp%has_{fid} = .true.; inp%{fid} = {_frac_lit_f(v)}")
            raw_lines.append("    end if")
    raw_lines.append("    v_tmp = q_make(0_int64, 1_int64)")
    raw_lines.append("    num_tmp = v_tmp; den_tmp = v_tmp; lv_tmp = v_tmp; rv_tmp = v_tmp; mod_tmp = v_tmp")
    if not all_inputs:
        raw_lines.append("    if (inp%unused /= 0) v_tmp = q_make(0_int64, 1_int64)")
    elif not sup_outputs:
        raw_lines.append(f"    if (inp%has_{field_ids[all_inputs[0]]}) v_tmp = q_make(0_int64, 1_int64)")

    for n, rule in sup_outputs:
        oid = out_ids[n]
        form = rule["form"]
        req = sorted(fields(rule))
        cond = " .and. ".join(f"inp%has_{field_ids[k]}" for k in req) or ".true."
        raw_lines.append(f"    if ({cond}) then")
        if form == "polynomial":
            raw_lines.append(f"      out%{oid} = {_poly_f(rule['terms'], field_ids)}")
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form == "guarded":
            raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
            emitted_g = False
            for g in rule.get("guards") or ():
                subj = "v_tmp" if g.get("field") is None else f"inp%{field_ids[g['field']]}"
                tests = []
                if g.get("low") is not None:
                    tests.append(f"(q_cmp({subj}, {_frac_lit_f(g['low'])}) < 0)")
                if g.get("high") is not None:
                    tests.append(f"(q_cmp({subj}, {_frac_lit_f(g['high'])}) > 0)")
                if tests:
                    kw = "else if" if emitted_g else "if"
                    raw_lines.append(f"      {kw} ({' .or. '.join(tests)}) then")
                    raw_lines.append(f"        v_tmp = {_frac_lit_f(g['value'])}")
                    emitted_g = True
            if emitted_g:
                raw_lines.append("      end if")
            raw_lines.append(f"      out%{oid} = v_tmp")
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form == "rational":
            raw_lines.append(f"      num_tmp = {_poly_f(rule['numerator'], field_ids)}")
            raw_lines.append(f"      den_tmp = {_poly_f(rule['denominator'], field_ids)}")
            raw_lines.append("      if (den_tmp%n /= 0_int64) then")
            raw_lines.append(f"        out%{oid} = q_div(num_tmp, den_tmp)")
            raw_lines.append(f"        out%has_{oid} = .true.")
            raw_lines.append("      end if")
        elif form == "piecewise":
            fid = field_ids[rule["field"]]
            if "high_threshold" in rule:
                raw_lines.append(f"      if (q_cmp(inp%{fid}, {_frac_lit_f(rule['threshold'])}) <= 0) then")
                raw_lines.append(f"        out%{oid} = {_poly_f(rule['left'], field_ids)}")
                raw_lines.append(f"      else if (q_cmp(inp%{fid}, {_frac_lit_f(rule['high_threshold'])}) >= 0) then")
                raw_lines.append(f"        out%{oid} = {_poly_f(rule['right'], field_ids)}")
                raw_lines.append("      else")
                raw_lines.append(f"        out%{oid} = {_poly_f(rule['mid'], field_ids)}")
                raw_lines.append("      end if")
            else:
                raw_lines.append(f"      if (q_cmp(inp%{fid}, {_frac_lit_f(rule['threshold'])}) <= 0) then")
                raw_lines.append(f"        out%{oid} = {_poly_f(rule['left'], field_ids)}")
                raw_lines.append("      else")
                raw_lines.append(f"        out%{oid} = {_poly_f(rule['right'], field_ids)}")
                raw_lines.append("      end if")
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form == "minmax":
            cmp_check = "<= 0" if rule["op"] == "min" else ">= 0"
            raw_lines.append(f"      lv_tmp = {_poly_f(rule['left'], field_ids)}")
            raw_lines.append(f"      rv_tmp = {_poly_f(rule['right'], field_ids)}")
            raw_lines.append(f"      if (q_cmp(lv_tmp, rv_tmp) {cmp_check}) then")
            raw_lines.append(f"        out%{oid} = lv_tmp")
            raw_lines.append("      else")
            raw_lines.append(f"        out%{oid} = rv_tmp")
            raw_lines.append("      end if")
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form in ("mod_affine", "div_affine"):
            mod_expr = f"inp%{field_ids[rule['modulus_field']]}" if "modulus_field" in rule else _frac_lit_f(rule["modulus"])
            fn = "q_mod" if form == "mod_affine" else "q_floor_div"
            raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
            raw_lines.append(f"      mod_tmp = {mod_expr}")
            raw_lines.append("      if (mod_tmp%n > 0_int64) then")
            raw_lines.append(f"        out%{oid} = {fn}(v_tmp, mod_tmp)")
            raw_lines.append(f"        out%has_{oid} = .true.")
            raw_lines.append("      end if")
        elif form in ("remainder", "quotient"):
            fn = "q_mod" if form == "remainder" else "q_floor_div"
            off = int(rule.get("offset", 0))
            mod = int(rule["modulus"])
            raw_lines.append(
                f"      out%{oid} = {fn}(q_add(inp%{field_ids[rule['field']]}, q_make({off}_int64, 1_int64)), q_make({mod}_int64, 1_int64))"
            )
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form == "predicate":
            op = rule["op"]
            if op in ("bool_and", "bool_or"):
                joiner = " .and. " if op == "bool_and" else " .or. "
                expr = joiner.join(
                    f"(inp%{field_ids[k]} .eqv. {'.true.' if pol else '.false.'})"
                    for k, pol in rule["literals"]
                )
                raw_lines.append(f"      out%{oid} = ({expr})")
            elif op == "eq_zero":
                raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
                raw_lines.append(f"      out%{oid} = (v_tmp%n == 0_int64)")
            elif op == "ne_zero":
                raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
                raw_lines.append(f"      out%{oid} = (v_tmp%n /= 0_int64)")
            elif op == "le_zero":
                raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
                raw_lines.append(f"      out%{oid} = (v_tmp%n <= 0_int64)")
            elif op == "lt_zero":
                raw_lines.append(f"      v_tmp = {_poly_f(rule['terms'], field_ids)}")
                raw_lines.append(f"      out%{oid} = (v_tmp%n < 0_int64)")
            elif op in ("abs_le", "abs_lt"):
                cmp_check = "<= 0" if op == "abs_le" else "< 0"
                rhs = f"inp%{field_ids[rule['right']]}" if rule.get("right") else "q_make(0_int64, 1_int64)"
                raw_lines.append(
                    f"      out%{oid} = (q_cmp(q_abs(q_sub(inp%{field_ids[rule['left']]}, {rhs})), inp%{field_ids[rule['radius']]}) {cmp_check})"
                )
            elif op == "interval":
                fid = field_ids[rule["field"]]
                raw_lines.append(
                    f"      out%{oid} = (q_cmp({_frac_lit_f(rule['low'])}, inp%{fid}) <= 0 .and. q_cmp(inp%{fid}, {_frac_lit_f(rule['high'])}) <= 0)"
                )
            elif op == "ge":
                raw_lines.append(f"      out%{oid} = (q_cmp(inp%{field_ids[rule['field']]}, {_frac_lit_f(rule['threshold'])}) >= 0)")
            elif op == "le":
                raw_lines.append(f"      out%{oid} = (q_cmp(inp%{field_ids[rule['field']]}, {_frac_lit_f(rule['threshold'])}) <= 0)")
            raw_lines.append(f"      out%has_{oid} = .true.")
        elif form == "decision":
            raw_lines.extend(_emit_f_decision_tree(oid, rule["program"]["tree"], field_ids, "      "))
        raw_lines.append("    end if")

    raw_lines.append(f"  end function {prefix}_evaluate")
    raw_lines.append("")
    raw_lines.append(f"  pure integer function {prefix}_verify_invariants(out) result(violations)")
    raw_lines.append(f"    type({prefix}_out_t), intent(in) :: out")
    raw_lines.append("    violations = 0")
    emitted_f_inv = 0
    for inv in invariants:
        kind = inv.get("kind")
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " .and. ".join(f"out%has_{out_ids[n]}" for _, n in inv["terms"])
            acc = f"q_mul({_frac_lit_f(inv['terms'][0][0])}, out%{out_ids[inv['terms'][0][1]]})"
            for c, n in inv["terms"][1:]:
                acc = f"q_add({acc}, q_mul({_frac_lit_f(c)}, out%{out_ids[n]}))"
            rhs = _frac_lit_f(inv.get("rhs", 0))
            raw_lines.append(f"    if ({present}) then")
            raw_lines.append(f"      if (.not. q_eq({acc}, {rhs})) violations = violations + 1")
            raw_lines.append("    end if")
            emitted_f_inv += 1
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            if all(k in out_ids and out_is_bool[k] for k in bouts):
                present = " .and. ".join(f"out%has_{out_ids[k]}" for k in bouts)
                bsum = " + ".join(f"merge(1, 0, out%{out_ids[k]})" for k in bouts)
                raw_lines.append(f"    if ({present}) then")
                raw_lines.append(f"      if (({bsum}) /= 1) violations = violations + 1")
                raw_lines.append("    end if")
                emitted_f_inv += 1
        elif kind == "quadratic_conservation" and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " .and. ".join(f"out%has_{out_ids[n]}" for _, n in inv["terms"])
            c0, n0 = inv["terms"][0]
            acc = f"q_mul({_frac_lit_f(c0)}, q_mul(out%{out_ids[n0]}, out%{out_ids[n0]}))"
            for c, n in inv["terms"][1:]:
                acc = f"q_add({acc}, q_mul({_frac_lit_f(c)}, q_mul(out%{out_ids[n]}, out%{out_ids[n]})))"
            rhs = _frac_lit_f(inv.get("rhs", 0))
            raw_lines.append(f"    if ({present}) then")
            raw_lines.append(f"      if (.not. q_eq({acc}, {rhs})) violations = violations + 1")
            raw_lines.append("    end if")
            emitted_f_inv += 1
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            if not all(n in out_ids and not out_is_bool[n] for _, n in exps):
                continue
            names = sorted({n for _, n in exps})
            present = " .and. ".join(f"out%has_{out_ids[n]}" for n in names)
            pos = [f"q_pow(out%{out_ids[n]}, {e})" if e != 1 else f"out%{out_ids[n]}" for e, n in exps if e > 0]
            neg = [f"q_pow(out%{out_ids[n]}, {-e})" if e != -1 else f"out%{out_ids[n]}" for e, n in exps if e < 0]
            l_acc = pos[0] if pos else "q_make(1_int64, 1_int64)"
            for f in pos[1:]:
                l_acc = f"q_mul({l_acc}, {f})"
            r_acc = _frac_lit_f(inv.get("rhs", 1))
            for f in neg:
                r_acc = f"q_mul({r_acc}, {f})"
            raw_lines.append(f"    if ({present}) then")
            raw_lines.append(f"      if (.not. q_eq({l_acc}, {r_acc})) violations = violations + 1")
            raw_lines.append("    end if")
            emitted_f_inv += 1
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                if rk in out_ids and not out_is_bool[rk]:
                    oid = out_ids[rk]
                    raw_lines.append(f"    if (out%has_{oid}) then")
                    if mod_b is not None:
                        raw_lines.append(f"      if (out%{oid}%n < 0_int64 .or. q_cmp(out%{oid}, {_frac_lit_f(mod_b)}) >= 0) violations = violations + 1")
                    else:
                        raw_lines.append(f"      if (out%{oid}%n < 0_int64) violations = violations + 1")
                    raw_lines.append("    end if")
                    emitted_f_inv += 1
    if emitted_f_inv == 0:
        if sup_outputs:
            raw_lines.append(f"    if (out%has_{out_ids[sup_outputs[0][0]]}) violations = violations + 0")
        else:
            raw_lines.append("    if (out%unused /= 0) violations = violations + 0")
    raw_lines.append(f"  end function {prefix}_verify_invariants")
    raw_lines.append("")
    raw_lines.append(f"end module {prefix}_ac")
    raw_lines.append("")

    wrapped: list[str] = []
    for ln in raw_lines:
        wrapped.extend(_wrap_f2008(ln))
    return "\n".join(wrapped)


# ---------------------------------------------------------------------------
# Safe Rust 2021 Codegen (#![forbid(unsafe_code)], -D warnings, i128 Option<Q>)
# ---------------------------------------------------------------------------


def _i128_lit_rs(n: int) -> str:
    if n < _I128_MIN or n > _I128_MAX:
        raise ValueError(f"integer literal {n} exceeds 128-bit signed i128 range for Rust codegen")
    if n == _I128_MIN:
        return "(-170141183460469231731687303715884105727i128 - 1i128)"
    return f"{n}i128"


def _frac_lit_rs(raw: str | int | Fraction) -> str:
    f = Fraction(str(raw))
    return f"Q::new({_i128_lit_rs(f.numerator)}, {_i128_lit_rs(f.denominator)})"


def _poly_rs(terms: Sequence[Sequence[Any]], field_ids: Mapping[str, str]) -> str:
    if not terms:
        return "Q::new(0i128, 1i128)"
    parts = []
    for c, names in terms:
        expr = _frac_lit_rs(c)
        for k in names:
            expr = f"{expr}.mul(inp.{field_ids[k]}.unwrap())"
        parts.append(expr)
    acc = parts[0]
    for p in parts[1:]:
        acc = f"{acc}.add({p})"
    return acc


def _emit_rust2021(program: Mapping[str, Any], domain: str, invariants: Sequence[Mapping[str, Any]]) -> str:
    prefix = _safe_ident(domain, "prism_ac").lower()
    outputs = sorted((program.get("outputs") or {}).items())
    sup_outputs = [(n, r) for n, r in outputs if _is_c_supported_rule(r)]

    bool_inputs, num_inputs, out_is_bool = _c_collect_io(sup_outputs)
    all_inputs = sorted(bool_inputs | num_inputs)
    field_ids = {k: f"f_{_safe_ident(k, 'x').lower()}" for k in all_inputs}
    out_ids = {n: f"o_{_safe_ident(n, 'y').lower()}" for n, _ in sup_outputs}

    lines = [
        f"// Synthesized from Prism .AC domain `{domain}` -- safe Rust 2021 exact i128 Option<Q> + conservation contracts.",
        "#![forbid(unsafe_code)]",
        "",
        "#[derive(Clone, Copy, Debug, PartialEq, Eq)]",
        "pub struct Q { pub n: i128, pub d: i128 }",
        "",
        "#[allow(dead_code)]",
        "impl Q {",
        "    pub fn gcd(mut a: i128, mut b: i128) -> i128 {",
        "        a = a.abs(); b = b.abs();",
        "        while b != 0 { let t = a % b; a = b; b = t; }",
        "        if a == 0 { 1 } else { a }",
        "    }",
        "    pub fn new(mut n: i128, mut d: i128) -> Self {",
        "        assert!(d != 0, \"zero denominator\");",
        "        if d < 0 { n = -n; d = -d; }",
        "        let g = Self::gcd(n, d);",
        "        Self { n: n / g, d: d / g }",
        "    }",
        "    pub fn add(self, o: Self) -> Self { Self::new(self.n * o.d + o.n * self.d, self.d * o.d) }",
        "    pub fn sub(self, o: Self) -> Self { Self::new(self.n * o.d - o.n * self.d, self.d * o.d) }",
        "    pub fn mul(self, o: Self) -> Self { Self::new(self.n * o.n, self.d * o.d) }",
        "    pub fn div(self, o: Self) -> Self { Self::new(self.n * o.d, self.d * o.n) }",
        "    pub fn abs(self) -> Self { Self { n: self.n.abs(), d: self.d } }",
        "    pub fn cmp_q(self, o: Self) -> i8 {",
        "        let lhs = self.n * o.d; let rhs = o.n * self.d;",
        "        if lhs < rhs { -1 } else if lhs > rhs { 1 } else { 0 }",
        "    }",
        "    pub fn floor_div(self, o: Self) -> Self {",
        "        let num = self.n * o.d; let den = self.d * o.n;",
        "        let mut q = num / den; let r = num % den;",
        "        if r != 0 && ((r < 0) != (den < 0)) { q -= 1; }",
        "        Self::new(q, 1)",
        "    }",
        "    pub fn modulo(self, o: Self) -> Self { self.sub(o.mul(self.floor_div(o))) }",
        "    pub fn pow_u(self, e: u32) -> Self {",
        "        let mut r = Self::new(1, 1);",
        "        for _ in 0..e { r = r.mul(self); }",
        "        r",
        "    }",
        "}",
        "",
        "#[derive(Default, Clone, Debug)]",
        "pub struct Inputs {",
    ]
    for k in all_inputs:
        rt = "Option<bool>" if k in bool_inputs else "Option<Q>"
        lines.append(f"    pub {field_ids[k]}: {rt},")
    lines.append("}")
    lines.append("")
    lines.append("#[derive(Default, Clone, Debug)]")
    lines.append("pub struct Outputs {")
    for n, _ in sup_outputs:
        rt = "Option<bool>" if out_is_bool[n] else "Option<Q>"
        lines.append(f"    pub {out_ids[n]}: {rt},")
    lines.append("}")
    lines.append("")
    rs_defaults = [
        (k, v)
        for k, v in sorted((program.get("defaults") or {}).items())
        if k in field_ids and (
            (k in bool_inputs and isinstance(v, bool))
            or (k in num_inputs and isinstance(v, (int, Fraction)) and not isinstance(v, bool))
        )
    ]
    lines.append("pub fn evaluate(inp_raw: &Inputs) -> Outputs {")
    if rs_defaults:
        lines.append("    let mut inp_val = inp_raw.clone();")
        for k, v in rs_defaults:
            fid = field_ids[k]
            if k in bool_inputs:
                lines.append(f"    if inp_val.{fid}.is_none() {{ inp_val.{fid} = Some({'true' if v else 'false'}); }}")
            else:
                lines.append(f"    if inp_val.{fid}.is_none() {{ inp_val.{fid} = Some({_frac_lit_rs(v)}); }}")
        lines.append("    let inp = &inp_val;")
    else:
        lines.append("    let inp = inp_raw;")
    lines.append("    let mut out = Outputs::default();" if sup_outputs else "    let out = Outputs::default();")
    lines.append("    let _ = inp;")

    for n, rule in sup_outputs:
        oid = out_ids[n]
        form = rule["form"]
        req = sorted(fields(rule))
        cond = " && ".join(f"inp.{field_ids[k]}.is_some()" for k in req) or "true"
        lines.append(f"    if {cond} {{")
        if form == "polynomial":
            lines.append(f"        out.{oid} = Some({_poly_rs(rule['terms'], field_ids)});")
        elif form == "guarded":
            lines.append(f"        let mut v = {_poly_rs(rule['terms'], field_ids)};")
            emitted_g = False
            for g in rule.get("guards") or ():
                subj = "v" if g.get("field") is None else f"inp.{field_ids[g['field']]}.unwrap()"
                tests = []
                if g.get("low") is not None:
                    tests.append(f"{subj}.cmp_q({_frac_lit_rs(g['low'])}) < 0")
                if g.get("high") is not None:
                    tests.append(f"{subj}.cmp_q({_frac_lit_rs(g['high'])}) > 0")
                if tests:
                    kw = "else if" if emitted_g else "if"
                    lines.append(f"        {kw} {' || '.join(tests)} {{ v = {_frac_lit_rs(g['value'])}; }}")
                    emitted_g = True
            lines.append(f"        out.{oid} = Some(v);")
        elif form == "rational":
            lines.append(f"        let num = {_poly_rs(rule['numerator'], field_ids)};")
            lines.append(f"        let den = {_poly_rs(rule['denominator'], field_ids)};")
            lines.append(f"        if den.n != 0 {{ out.{oid} = Some(num.div(den)); }}")
        elif form == "piecewise":
            fid = field_ids[rule["field"]]
            if "high_threshold" in rule:
                lines.append(f"        out.{oid} = Some(if inp.{fid}.unwrap().cmp_q({_frac_lit_rs(rule['threshold'])}) <= 0 {{ {_poly_rs(rule['left'], field_ids)} }} else if inp.{fid}.unwrap().cmp_q({_frac_lit_rs(rule['high_threshold'])}) >= 0 {{ {_poly_rs(rule['right'], field_ids)} }} else {{ {_poly_rs(rule['mid'], field_ids)} }});")
            else:
                lines.append(f"        out.{oid} = Some(if inp.{fid}.unwrap().cmp_q({_frac_lit_rs(rule['threshold'])}) <= 0 {{ {_poly_rs(rule['left'], field_ids)} }} else {{ {_poly_rs(rule['right'], field_ids)} }});")
        elif form == "minmax":
            cmp_check = "<= 0" if rule["op"] == "min" else ">= 0"
            lines.append(f"        let lv = {_poly_rs(rule['left'], field_ids)};")
            lines.append(f"        let rv = {_poly_rs(rule['right'], field_ids)};")
            lines.append(f"        out.{oid} = Some(if lv.cmp_q(rv) {cmp_check} {{ lv }} else {{ rv }});")
        elif form in ("mod_affine", "div_affine"):
            mod_expr = f"inp.{field_ids[rule['modulus_field']]}.unwrap()" if "modulus_field" in rule else _frac_lit_rs(rule["modulus"])
            fn = "modulo" if form == "mod_affine" else "floor_div"
            lines.append(f"        let val = {_poly_rs(rule['terms'], field_ids)};")
            lines.append(f"        let m = {mod_expr};")
            lines.append(f"        if m.n > 0 {{ out.{oid} = Some(val.{fn}(m)); }}")
        elif form in ("remainder", "quotient"):
            fn = "modulo" if form == "remainder" else "floor_div"
            off = int(rule.get("offset", 0))
            mod = int(rule["modulus"])
            lines.append(f"        out.{oid} = Some(inp.{field_ids[rule['field']]}.unwrap().add(Q::new({off}i128, 1i128)).{fn}(Q::new({mod}i128, 1i128)));")
        elif form == "predicate":
            op = rule["op"]
            if op in ("bool_and", "bool_or"):
                joiner = " && " if op == "bool_and" else " || "
                expr = joiner.join(f"(inp.{field_ids[k]}.unwrap() == {'true' if pol else 'false'})" for k, pol in rule["literals"])
                lines.append(f"        out.{oid} = Some({expr});")
            elif op == "eq_zero":
                lines.append(f"        out.{oid} = Some({_poly_rs(rule['terms'], field_ids)}.n == 0);")
            elif op == "ne_zero":
                lines.append(f"        out.{oid} = Some({_poly_rs(rule['terms'], field_ids)}.n != 0);")
            elif op == "le_zero":
                lines.append(f"        out.{oid} = Some({_poly_rs(rule['terms'], field_ids)}.n <= 0);")
            elif op == "lt_zero":
                lines.append(f"        out.{oid} = Some({_poly_rs(rule['terms'], field_ids)}.n < 0);")
            elif op in ("abs_le", "abs_lt"):
                cmp_check = "<= 0" if op == "abs_le" else "< 0"
                rhs = f"inp.{field_ids[rule['right']]}.unwrap()" if rule.get("right") else "Q::new(0i128, 1i128)"
                lines.append(f"        out.{oid} = Some(inp.{field_ids[rule['left']]}.unwrap().sub({rhs}).abs().cmp_q(inp.{field_ids[rule['radius']]}.unwrap()) {cmp_check});")
            elif op == "interval":
                fid = field_ids[rule["field"]]
                lines.append(f"        out.{oid} = Some({_frac_lit_rs(rule['low'])}.cmp_q(inp.{fid}.unwrap()) <= 0 && inp.{fid}.unwrap().cmp_q({_frac_lit_rs(rule['high'])}) <= 0);")
            elif op == "ge":
                lines.append(f"        out.{oid} = Some(inp.{field_ids[rule['field']]}.unwrap().cmp_q({_frac_lit_rs(rule['threshold'])}) >= 0);")
            elif op == "le":
                lines.append(f"        out.{oid} = Some(inp.{field_ids[rule['field']]}.unwrap().cmp_q({_frac_lit_rs(rule['threshold'])}) <= 0);")
        elif form == "decision":
            lines.extend(_emit_rs_decision_tree(oid, rule["program"]["tree"], field_ids, "        "))
        lines.append("    }")

    lines.append("    out")
    lines.append("}")
    lines.append("")
    lines.append("pub fn verify_invariants(out: &Outputs) -> Vec<&'static str> {")
    inv_lines: list[str] = []
    for inv in invariants:
        kind = inv.get("kind")
        eq = json.dumps(str(inv.get("equation", "")))
        if kind in ("affine_conservation", "lattice_conservation") and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " && ".join(f"out.{out_ids[n]}.is_some()" for _, n in inv["terms"])
            acc = f"{_frac_lit_rs(inv['terms'][0][0])}.mul(out.{out_ids[inv['terms'][0][1]]}.unwrap())"
            for c, n in inv["terms"][1:]:
                acc = f"{acc}.add({_frac_lit_rs(c)}.mul(out.{out_ids[n]}.unwrap()))"
            rhs = _frac_lit_rs(inv.get("rhs", 0))
            inv_lines.append(f"    if {present} && {acc} != {rhs} {{ violations.push({eq}); }}")
        elif kind == "boolean_partition" and len(inv.get("outputs") or []) >= 2:
            bouts = [str(k) for k in inv["outputs"]]
            if all(k in out_ids and out_is_bool[k] for k in bouts):
                present = " && ".join(f"out.{out_ids[k]}.is_some()" for k in bouts)
                bsum = " + ".join(f"(if out.{out_ids[k]}.unwrap() {{ 1i32 }} else {{ 0i32 }})" for k in bouts)
                inv_lines.append(f"    if {present} && ({bsum}) != 1 {{ violations.push({eq}); }}")
        elif kind == "quadratic_conservation" and inv.get("terms"):
            if not all(n in out_ids and not out_is_bool[n] for _, n in inv["terms"]):
                continue
            present = " && ".join(f"out.{out_ids[n]}.is_some()" for _, n in inv["terms"])
            c0, n0 = inv["terms"][0]
            acc = f"{_frac_lit_rs(c0)}.mul(out.{out_ids[n0]}.unwrap().mul(out.{out_ids[n0]}.unwrap()))"
            for c, n in inv["terms"][1:]:
                acc = f"{acc}.add({_frac_lit_rs(c)}.mul(out.{out_ids[n]}.unwrap().mul(out.{out_ids[n]}.unwrap())))"
            rhs = _frac_lit_rs(inv.get("rhs", 0))
            inv_lines.append(f"    if {present} && {acc} != {rhs} {{ violations.push({eq}); }}")
        elif kind == "product_conservation" and inv.get("exponents"):
            exps = [(int(e), str(n)) for e, n in inv["exponents"]]
            if not all(n in out_ids and not out_is_bool[n] for _, n in exps):
                continue
            names = sorted({n for _, n in exps})
            present = " && ".join(f"out.{out_ids[n]}.is_some()" for n in names)
            pos = [f"out.{out_ids[n]}.unwrap().pow_u({e})" if e != 1 else f"out.{out_ids[n]}.unwrap()" for e, n in exps if e > 0]
            neg = [f"out.{out_ids[n]}.unwrap().pow_u({-e})" if e != -1 else f"out.{out_ids[n]}.unwrap()" for e, n in exps if e < 0]
            l_acc = pos[0] if pos else "Q::new(1i128, 1i128)"
            for f in pos[1:]:
                l_acc = f"{l_acc}.mul({f})"
            r_acc = _frac_lit_rs(inv.get("rhs", 1))
            for f in neg:
                r_acc = f"{r_acc}.mul({f})"
            inv_lines.append(f"    if {present} && {l_acc} != {r_acc} {{ violations.push({eq}); }}")
        elif kind == "euclidean_decomposition":
            eb = _euclidean_remainder_bound(inv, program)
            if eb is not None:
                rk, mod_b = eb
                if rk in out_ids and not out_is_bool[rk]:
                    oid = out_ids[rk]
                    if mod_b is not None:
                        inv_lines.append(f"    if let Some(r) = out.{oid} {{ if r.n < 0 || r.cmp_q({_frac_lit_rs(mod_b)}) >= 0 {{ violations.push({eq}); }} }}")
                    else:
                        inv_lines.append(f"    if let Some(r) = out.{oid} {{ if r.n < 0 {{ violations.push({eq}); }} }}")
    lines.append("    let mut violations: Vec<&'static str> = Vec::new();" if inv_lines else "    let violations: Vec<&'static str> = Vec::new();")
    lines.append("    let _ = out;")
    lines.extend(inv_lines)
    lines.append("    violations")
    lines.append("}")
    lines.append(f"// domain: {prefix}")
    lines.append("")
    return "\n".join(lines)
