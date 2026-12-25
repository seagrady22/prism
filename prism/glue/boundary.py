"""Adversarial Boolean <-> Continuous/Representation boundary prober for Prism AC predicates.

Closes the gap between finite `.ac` laws and real Python/numeric/string inputs by firing
standard boundary vectors (NaN, Inf, bool-as-int, CRLF/NUL/Unicode, negative Decimals, None)
at caller predicate functions and verifying strict booleanity, determinism, and AC alignment.
Zero third-party dependencies.
"""
from __future__ import annotations

from decimal import Decimal
import math
from typing import Any, Callable, Mapping, Sequence

BOUNDARY_VECTORS: dict[str, tuple[Any, ...]] = {
    "float": (
        0.0,
        -0.0,
        1.0,
        -1.0,
        1e-12,
        -1e-12,
        1e12,
        float("nan"),
        float("inf"),
        float("-inf"),
    ),
    "int": (0, 1, -1, 2**31 - 1, -(2**31), True, False),
    "str": ("", " ", "a", "a\nb", "a\r\nb", "a\rb", "a\x00b", "a=b", "a#b", "\u00b2", "\u200b\U0001f525", "NaN", "INF"),
    "bytes": (b"", b"a", b"a\r\nb", b"a\x00b", b"a !="),
    "decimal": (
        Decimal("0"),
        Decimal("0.01"),
        Decimal("-0.01"),
        Decimal("-10.006"),
        Decimal("NaN"),
        Decimal("Infinity"),
    ),
    "nullable": (None,),
}


def _is_nan_value(v: Any) -> bool:
    if isinstance(v, float):
        return math.isnan(v)
    if isinstance(v, Decimal):
        return v.is_nan()
    return False


def _repr_safe(v: Any) -> str:
    if isinstance(v, float) and math.isnan(v):
        return "float('nan')"
    if isinstance(v, float) and math.isinf(v):
        return "float('inf')" if v > 0 else "float('-inf')"
    return repr(v)


def _expand_kinds(kinds: str | Sequence[str]) -> list[str]:
    if isinstance(kinds, str):
        items = [kinds]
    elif isinstance(kinds, Sequence):
        items = list(kinds)
    else:
        raise ValueError(f"invalid boundary kind specification: {kinds!r}")
    if not items:
        raise ValueError("at least one boundary kind is required")
    for k in items:
        if k not in BOUNDARY_VECTORS:
            raise ValueError(
                f"unknown boundary kind {k!r}; supported kinds: {', '.join(sorted(BOUNDARY_VECTORS))}"
            )
    return items


def _has_control_chars(v: Any) -> bool:
    if isinstance(v, str):
        return any(c in v for c in ("\r", "\n", "\x00"))
    if isinstance(v, (bytes, bytearray)):
        return any(b in v for b in (13, 10, 0))
    return False


def probe_boundaries(
    predicates: Mapping[str, tuple[Callable[[Any], Any], str | Sequence[str]]],
    *,
    ac_source: str | None = None,
    domain_cases: Sequence[Mapping[str, Any]] | None = None,
    extra_vectors: Mapping[str, Sequence[Any]] | None = None,
    fail_on_nan_true: bool = True,
    fail_on_bool_as_int: bool = False,
    fail_on_control_chars_true: bool = False,
) -> dict[str, Any]:
    """Probe Python predicate adapters against adversarial boundary vectors and optional `.ac` laws.

    Args:
        predicates: Mapping `{ac_var_name: (predicate_fn, kind_or_kinds)}` where each kind is
            one of `float`, `int`, `str`, `bytes`, `decimal`, `nullable`.
        ac_source: Optional single-domain `.ac` text to check `domain_cases` against.
        domain_cases: Optional list of `{"raw": {var: raw_val}, "actual": {out_var: actual_val}}`
            records checked end-to-end through `predicates` into the compiled `.ac` program.
        extra_vectors: Optional `{ac_var_name: [values...]}` appended to built-in boundary vectors.
        fail_on_nan_true: When True (default), flags any predicate returning `True` on `NaN`
            as a `nan_accepted` boundary trap (fail-closed discipline).
    """
    if not isinstance(predicates, Mapping) or not predicates:
        raise ValueError("predicates must be a non-empty mapping of {name: (fn, kind_or_kinds)}")
    extra = extra_vectors or {}
    traps: list[dict[str, Any]] = []
    matrix: dict[str, list[dict[str, Any]]] = {}
    total_probes = 0

    for var_name, spec in sorted(predicates.items()):
        if not isinstance(spec, tuple) or len(spec) != 2 or not callable(spec[0]):
            raise ValueError(f"predicate spec for {var_name!r} must be (callable, kind_or_kinds)")
        fn, kinds_raw = spec
        kinds = _expand_kinds(kinds_raw)
        vectors: list[Any] = []
        for k in kinds:
            vectors.extend(BOUNDARY_VECTORS[k])
        if var_name in extra:
            vectors.extend(extra[var_name])

        rows_out = []
        for val in vectors:
            total_probes += 1
            v_repr = _repr_safe(val)
            try:
                r1 = fn(val)
                r2 = fn(val)
            except Exception as exc:
                err_txt = f"{type(exc).__name__}: {exc}"
                rows_out.append({"input": v_repr, "status": "crash", "error": err_txt})
                traps.append({
                    "trap_id": f"boundary::{var_name}::crash::{v_repr}",
                    "kind": "boundary_crash",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Predicate {var_name!r} crashed on boundary input {v_repr}: {err_txt}",
                })
                continue

            if type(r1) is not bool:
                rows_out.append({"input": v_repr, "status": "non_bool", "result": repr(r1)})
                traps.append({
                    "trap_id": f"boundary::{var_name}::non_bool::{v_repr}",
                    "kind": "non_boolean_return",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Predicate {var_name!r} returned non-bool {type(r1).__name__} ({r1!r}) on {v_repr}.",
                })
                continue

            if r1 != r2:
                rows_out.append({"input": v_repr, "status": "nondeterministic", "results": [r1, r2]})
                traps.append({
                    "trap_id": f"boundary::{var_name}::nondeterministic::{v_repr}",
                    "kind": "nondeterministic_predicate",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Predicate {var_name!r} returned [{r1}, {r2}] on repeated calls with {v_repr}.",
                })
                continue

            if fail_on_nan_true and _is_nan_value(val) and r1 is True:
                rows_out.append({"input": v_repr, "status": "nan_accepted", "result": True})
                traps.append({
                    "trap_id": f"boundary::{var_name}::nan_accepted::{v_repr}",
                    "kind": "nan_accepted",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Predicate {var_name!r} returned True on NaN ({v_repr}); fails open on NaN comparisons.",
                })
                continue

            if fail_on_bool_as_int and "int" in kinds and isinstance(val, bool) and r1 is True:
                rows_out.append({"input": v_repr, "status": "bool_as_int_accepted", "result": True})
                traps.append({
                    "trap_id": f"boundary::{var_name}::bool_as_int::{v_repr}",
                    "kind": "bool_as_int_accepted",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Int predicate {var_name!r} accepted Python bool {v_repr} as int (isinstance(True, int) == True).",
                })
                continue

            if fail_on_control_chars_true and _has_control_chars(val) and r1 is True:
                rows_out.append({"input": v_repr, "status": "control_chars_accepted", "result": True})
                traps.append({
                    "trap_id": f"boundary::{var_name}::control_chars::{v_repr}",
                    "kind": "control_chars_accepted",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": var_name,
                    "input": v_repr,
                    "why": f"Predicate {var_name!r} returned True on CR/LF/NUL control-character input {v_repr}.",
                })
                continue

            rows_out.append({"input": v_repr, "status": "ok", "result": r1})
        matrix[var_name] = rows_out

    case_checks: list[dict[str, Any]] = []
    if ac_source is not None and domain_cases:
        from prism import ac

        dom, laws = ac.parse(ac_source)
        prog = ac.compile_release(laws)
        for idx, case in enumerate(domain_cases, 1):
            raw_in = case.get("raw") or {}
            actual_out = case.get("actual") or {}
            bool_inputs: dict[str, Any] = {}
            adapter_err = None
            for k, v in raw_in.items():
                if k in predicates:
                    fn, _ = predicates[k]
                    try:
                        b = fn(v)
                    except Exception as exc:
                        adapter_err = f"{k}: {type(exc).__name__}: {exc}"
                        break
                    if type(b) is not bool:
                        adapter_err = f"{k}: non-bool return {b!r}"
                        break
                    bool_inputs[k] = b
                else:
                    bool_inputs[k] = v
            if adapter_err is not None:
                case_checks.append({"case": idx, "passed": False, "error": adapter_err})
                traps.append({
                    "trap_id": f"{dom}::case_{idx}::adapter_error",
                    "kind": "case_adapter_error",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": dom,
                    "input": {k: _repr_safe(v) for k, v in raw_in.items()},
                    "why": f"Predicate adapter failed on case {idx}: {adapter_err}",
                })
                continue
            expected_out = ac.evaluate(prog, bool_inputs)
            mismatches = {
                k: {"expected": expected_out[k], "actual": actual_out.get(k)}
                for k in expected_out
                if k in actual_out and actual_out[k] != expected_out[k]
            }
            passed = not mismatches
            case_checks.append({
                "case": idx,
                "passed": passed,
                "bool_inputs": bool_inputs,
                "expected": expected_out,
                "actual": actual_out,
                "mismatches": mismatches,
            })
            if not passed:
                traps.append({
                    "trap_id": f"{dom}::case_{idx}::ac_divergence",
                    "kind": "ac_divergence",
                    "banner": "RED_CALL_ADMIN",
                    "predicate": dom,
                    "input": {k: _repr_safe(v) for k, v in raw_in.items()},
                    "why": f"Actual implementation diverged from compiled AC {dom}: {mismatches}",
                })

    return {
        "ok": len(traps) == 0,
        "summary": {
            "predicates_probed": len(predicates),
            "total_boundary_probes": total_probes,
            "domain_cases_checked": len(case_checks),
            "boundary_traps": len(traps),
            "boundary_safe": len(traps) == 0,
        },
        "traps": traps,
        "matrix": matrix,
        "case_checks": case_checks,
    }
