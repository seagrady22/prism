"""Cold-start `.ac` blueprint scaffolder (topology templates + Python AST guard extractor).

Generates Round-1-clean Prism `.ac` contracts that embed top pre-flight hindsight
rules as `#` header comments and pass `diagnose_ac` with 0 FAIL and 0 WARN.

Layer L6: imports only `doctor`, `hindsight`, and Python 3.10+ stdlib (zero
dependency on `prism.skeleton`, `prism.glue`, or `prism.ac.learning`; 0 cycles).
"""
from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
import json
import keyword
import os
from pathlib import Path
import re
import stat
from typing import Any

from .doctor import diagnose_ac
from .hindsight import _anchor_path, _check_path_str, advise_ac

BLUEPRINT_SCHEMA = "prism-ac-blueprint-v1"

MAX_PYTHON_SOURCE_CHARS = 262_144  # 256 KiB
MAX_PYTHON_AST_NODES = 25_000
MAX_CUSTOM_AXES = 5
MAX_IDENT_LEN = 64

# Canonical 7 PRISM_VIZ_RULES.md topologies
TOPOLOGIES: tuple[str, ...] = (
    "equivalence",
    "conservation",
    "state_machine",
    "precedence",
    "boundary",
    "paradox",
    "classification",
)

# Normalized lookup mapping both canonical topologies and practical aliases -> (template_key, hindsight_topology)
_TOPOLOGY_SPEC: dict[str, tuple[str, str]] = {
    # 7 PRISM_VIZ_RULES.md canonical topologies
    "equivalence": ("equivalence", "bool_cube"),
    "conservation": ("conservation", "numeric_law"),
    "state_machine": ("state_machine", "state_gate"),
    "state-machine": ("state_machine", "state_gate"),
    "precedence": ("precedence", "state_gate"),
    "boundary": ("boundary", "bool_cube"),
    "paradox": ("paradox", "knowledge_contract"),
    "classification": ("classification", "categorical_dispatch"),
    # Practical & hindsight aliases
    "bool_cube": ("equivalence", "bool_cube"),
    "bool-cube": ("equivalence", "bool_cube"),
    "numeric_law": ("conservation", "numeric_law"),
    "numeric-law": ("conservation", "numeric_law"),
    "categorical_dispatch": ("classification", "categorical_dispatch"),
    "categorical-dispatch": ("classification", "categorical_dispatch"),
    "dispatch": ("classification", "categorical_dispatch"),
    "state_gate": ("precedence", "state_gate"),
    "state-gate": ("precedence", "state_gate"),
    "multi_domain": ("multi_domain", "multi_domain"),
    "multi-domain": ("multi_domain", "multi_domain"),
    "knowledge_contract": ("knowledge_contract", "knowledge_contract"),
    "knowledge-contract": ("knowledge_contract", "knowledge_contract"),
    "knowledge": ("knowledge_contract", "knowledge_contract"),
}

_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_COMPOUND_RE = re.compile(r"_(?:or|and)_")
_RESERVED_IDENTS: frozenset[str] = frozenset({
    "true",
    "false",
    "null",
    "domain",
    "law",
    "for",
    "given",
    "default",
    "expect",
    "where",
    "in",
})
_SUPPORTS_CREATE_DIR_FD = (
    os.open in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.unlink in os.supports_dir_fd
)


def _normalize_topology_spec(topology: str) -> tuple[str, str]:
    if type(topology) is not str or not topology.strip():
        raise ValueError(f"invalid topology: {topology!r}")
    key = topology.strip().lower()
    spec = _TOPOLOGY_SPEC.get(key)
    if spec is None:
        valid = ", ".join(list(TOPOLOGIES) + ["bool_cube", "numeric_law", "categorical_dispatch", "state_gate", "multi_domain", "knowledge_contract"])
        raise ValueError(f"unknown topology {topology!r} (valid: {valid})")
    return spec


def _validate_ident(name: str, *, kind: str) -> str:
    if type(name) is not str:
        raise ValueError(f"{kind} name must be a string, got {type(name).__name__}")
    if not _IDENT_RE.fullmatch(name):
        raise ValueError(
            f"invalid {kind} identifier {name!r}: must match ^[a-z][a-z0-9_]{{0,{MAX_IDENT_LEN - 1}}}$"
        )
    if name in _RESERVED_IDENTS or keyword.iskeyword(name):
        raise ValueError(f"reserved {kind} identifier: {name!r}")
    if kind == "axis":
        if name.startswith(("true_", "false_")):
            raise ValueError(f"axis {name!r} must not start with reserved prefix 'true_' or 'false_'")
        if _COMPOUND_RE.search(name):
            raise ValueError(
                f"axis {name!r} contains compound '_or_'/'_and_'; split into orthogonal axes"
            )
    return name


def _validate_axes(axes: Sequence[str]) -> list[str]:
    if isinstance(axes, (str, bytes, bytearray)):
        raise ValueError("axes must be a sequence of axis names, not a bare string/bytes")
    out: list[str] = []
    seen: set[str] = set()
    for raw in axes:
        ident = _validate_ident(raw, kind="axis")
        if ident in seen:
            raise ValueError(f"duplicate axis name: {ident!r}")
        seen.add(ident)
        out.append(ident)
    if out and len(out) < 2:
        raise ValueError(
            "at least 2 orthogonal axes are required when specifying custom axes "
            "(1-axis laws trigger PER_LAW_1D_CHECKLIST)"
        )
    if len(out) > MAX_CUSTOM_AXES:
        raise ValueError(f"at most {MAX_CUSTOM_AXES} custom axes are supported (got {len(out)})")
    return out


def _sanitize_ident(raw: str, *, fallback: str, is_axis: bool = False) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw.strip())
    s = re.sub(r"[^A-Za-z0-9_]+", "_", s).lower()
    s = re.sub(r"_+", "_", s).strip("_")
    if is_axis:
        while s.startswith(("true_", "false_")):
            s = s.split("_", 1)[1] if "_" in s else ""
        # Break compound `_or_`/`_and_` without losing readability
        while _COMPOUND_RE.search(s):
            s = _COMPOUND_RE.sub("_", s)
        s = re.sub(r"_+", "_", s).strip("_")
    if not s or not s[0].isalpha():
        s = f"{fallback}_{s}" if s else fallback
    s = s[:40].rstrip("_")
    if not s or s in _RESERVED_IDENTS or keyword.iskeyword(s):
        s = f"flag_{s}" if s else fallback
    if is_axis and (s.startswith(("true_", "false_")) or _COMPOUND_RE.search(s)):
        s = fallback
    return s[:MAX_IDENT_LEN]


def _pick_output_name(preferred: str, forbidden: set[str]) -> str:
    if preferred not in forbidden:
        return preferred
    for suffix in ("_out", "_result", "_verdict", "_val"):
        cand = (preferred[: MAX_IDENT_LEN - len(suffix)] + suffix)
        if cand not in forbidden:
            return cand
    i = 1
    while f"out_{i}" in forbidden:
        i += 1
    return f"out_{i}"


def _header_comments(
    *,
    title: str,
    topology: str,
    advice: Mapping[str, Any],
) -> list[str]:
    lines = [
        f"# Prism .ac blueprint ({title}; topology={topology})",
        "# Pre-flight hindsight rules:",
    ]
    for sc in (advice.get("scars") or [])[:3]:
        tag = sc.get("doctor_code") or "epistemic"
        lines.append(f"#   - [{sc['id']}] ({tag}): {sc['preflight_rule']}")
    lines.append("")
    return lines


def _render_custom_bool_precedence(
    domain: str,
    axes: list[str],
    *,
    law_name: str = "decision_grid",
    equivalence_pair: bool = False,
) -> str:
    used = set(axes)
    if equivalence_pair and len(axes) == 2:
        a, b = axes
        agree_out = _pick_output_name("paths_agree", used)
        used.add(agree_out)
        outcome_out = _pick_output_name("outcome", used)
        return (
            f"domain {domain}\n"
            f"  law {law_name}\n"
            f"    for {a} in [false, true]\n"
            f"    for {b} in [false, true]\n"
            f"    expect {agree_out} = ({a} == {b})\n"
            f'    expect {outcome_out} = "both_pass" if ({a} and {b}) else '
            f'("left_only" if {a} else ("right_only" if {b} else "both_reject"))\n'
        )

    compact_labels = sum(len(ax) for ax in axes) > 120
    allow_out = _pick_output_name("allow_exec", used)
    used.add(allow_out)
    decision_out = _pick_output_name("decision", used)

    expr = '"ok_allow"'
    used_labels: set[str] = {"ok_allow"}
    labels: list[str] = []
    for idx, ax in enumerate(axes):
        lbl = f"deny_{idx + 1}" if compact_labels else f"deny_{ax[:20]}"
        if lbl in used_labels:
            lbl = f"deny_{idx + 1}"
        used_labels.add(lbl)
        labels.append(lbl)
    for idx in range(len(axes) - 1, -1, -1):
        ax = axes[idx]
        lbl = labels[idx]
        expr = f'"{lbl}" if not {ax} else ({expr})'
    conj = " and ".join(axes)

    lines = [f"domain {domain}", f"  law {law_name}"]
    for ax in axes:
        lines.append(f"    for {ax} in [false, true]")
    lines.append(f"    expect {allow_out} = {conj}")
    lines.append(f"    expect {decision_out} = {expr}")
    return "\n".join(lines) + "\n"


def _render_topology_body(template_key: str, domain: str, custom_axes: list[str]) -> tuple[str, list[str]]:
    """Render `.ac` body for *template_key* and return ``(body_text, used_axes)``."""
    if template_key == "equivalence":
        axes = custom_axes if custom_axes else ["fast_path_ok", "oracle_ok"]
        return _render_custom_bool_precedence(
            domain, axes, law_name="equivalence_check", equivalence_pair=(len(axes) == 2)
        ), axes

    if template_key == "conservation":
        if custom_axes:
            if len(custom_axes) == 2:
                flow_ax, guard_ax = custom_axes
                used = {flow_ax, guard_ax}
                conserved_out = _pick_output_name("net_conserved", used)
                used.add(conserved_out)
                delta_out = _pick_output_name("ledger_delta", used)
                used.add(delta_out)
                comp_out = _pick_output_name("balance_complement", used)
                used.add(comp_out)
                state_out = _pick_output_name("outcome", used)
                body = (
                    f"domain {domain}\n"
                    "  law conservation_balance\n"
                    f'    for {flow_ax} in ["inflow", "neutral", "outflow"]\n'
                    f"    for {guard_ax} in [false, true]\n"
                    f"    expect {conserved_out} = {guard_ax}\n"
                    f'    expect {delta_out} = (1/2) if ({guard_ax} and {flow_ax} == "inflow") '
                    f'else ((-1/2) if ({guard_ax} and {flow_ax} == "outflow") else 0)\n'
                    f'    expect {comp_out} = 10 - ((1/2) if ({guard_ax} and {flow_ax} == "inflow") '
                    f'else ((-1/2) if ({guard_ax} and {flow_ax} == "outflow") else 0))\n'
                    f'    expect {state_out} = "committed_in" if ({guard_ax} and {flow_ax} == "inflow") '
                    f'else ("committed_out" if ({guard_ax} and {flow_ax} == "outflow") '
                    f'else ("no_op" if {guard_ax} else "rejected_guard"))\n'
                )
                return body, custom_axes
            return _render_custom_bool_precedence(domain, custom_axes, law_name="conservation_gate"), custom_axes

        axes = ["transfer_dir", "capacity_ok"]
        body = (
            f"domain {domain}\n"
            "  law conservation_balance\n"
            '    for transfer_dir in ["inflow", "neutral", "outflow"]\n'
            "    for capacity_ok in [false, true]\n"
            "    expect net_conserved = capacity_ok\n"
            '    expect ledger_delta = (1/2) if (capacity_ok and transfer_dir == "inflow") '
            'else ((-1/2) if (capacity_ok and transfer_dir == "outflow") else 0)\n'
            '    expect balance_complement = 10 - ((1/2) if (capacity_ok and transfer_dir == "inflow") '
            'else ((-1/2) if (capacity_ok and transfer_dir == "outflow") else 0))\n'
            '    expect outcome = "committed_in" if (capacity_ok and transfer_dir == "inflow") '
            'else ("committed_out" if (capacity_ok and transfer_dir == "outflow") '
            'else ("no_op" if capacity_ok else "rejected_capacity"))\n'
        )
        return body, axes

    if template_key == "state_machine":
        if custom_axes:
            if len(custom_axes) == 2:
                st_ax, ev_ax = custom_axes
                used = {st_ax, ev_ax}
                valid_out = _pick_output_name("transition_valid", used)
                used.add(valid_out)
                next_out = _pick_output_name("next_state", used)
                body = (
                    f"domain {domain}\n"
                    "  law transition_table\n"
                    f'    for {st_ax} in ["idle", "active", "closed"]\n'
                    f'    for {ev_ax} in ["open", "step", "close"]\n'
                    f'    expect {valid_out} = ({st_ax} == "idle" and {ev_ax} == "open") '
                    f'or ({st_ax} == "active" and {ev_ax} != "open")\n'
                    f'    expect {next_out} = "active" if (({st_ax} == "idle" and {ev_ax} == "open") '
                    f'or ({st_ax} == "active" and {ev_ax} == "step")) '
                    f'else ("closed" if ({st_ax} == "active" and {ev_ax} == "close") else "reject")\n'
                )
                return body, custom_axes
            return _render_custom_bool_precedence(domain, custom_axes, law_name="state_transition"), custom_axes

        axes = ["current_state", "event_kind"]
        body = (
            f"domain {domain}\n"
            "  law transition_table\n"
            '    for current_state in ["idle", "active", "closed"]\n'
            '    for event_kind in ["open", "step", "close"]\n'
            '    expect transition_valid = (current_state == "idle" and event_kind == "open") '
            'or (current_state == "active" and event_kind != "open")\n'
            '    expect next_state = "active" if ((current_state == "idle" and event_kind == "open") '
            'or (current_state == "active" and event_kind == "step")) '
            'else ("closed" if (current_state == "active" and event_kind == "close") else "reject")\n'
        )
        return body, axes

    if template_key == "precedence":
        axes = custom_axes if custom_axes else ["auth_ok", "quota_ok", "payload_ok"]
        return _render_custom_bool_precedence(domain, axes, law_name="priority_cascade"), axes

    if template_key == "boundary":
        if custom_axes:
            if len(custom_axes) == 2:
                reg_ax, inc_ax = custom_axes
                used = {reg_ax, inc_ax}
                acc_out = _pick_output_name("accepted", used)
                used.add(acc_out)
                act_out = _pick_output_name("boundary_action", used)
                body = (
                    f"domain {domain}\n"
                    "  law boundary_regime\n"
                    f'    for {reg_ax} in ["below_min", "on_edge", "in_range", "above_max"]\n'
                    f"    for {inc_ax} in [false, true]\n"
                    f'    expect {acc_out} = ({reg_ax} == "in_range") or ({reg_ax} == "on_edge" and {inc_ax})\n'
                    f'    expect {act_out} = "accept_interior" if {reg_ax} == "in_range" '
                    f'else ("accept_edge" if ({reg_ax} == "on_edge" and {inc_ax}) '
                    f'else ("reject_edge" if {reg_ax} == "on_edge" else '
                    f'("clamp_low" if {reg_ax} == "below_min" else "clamp_high")))\n'
                )
                return body, custom_axes
            return _render_custom_bool_precedence(domain, custom_axes, law_name="boundary_gate"), custom_axes

        axes = ["region", "inclusive_edge"]
        body = (
            f"domain {domain}\n"
            "  law boundary_regime\n"
            '    for region in ["below_min", "on_edge", "in_range", "above_max"]\n'
            "    for inclusive_edge in [false, true]\n"
            '    expect accepted = (region == "in_range") or (region == "on_edge" and inclusive_edge)\n'
            '    expect boundary_action = "accept_interior" if region == "in_range" '
            'else ("accept_edge" if (region == "on_edge" and inclusive_edge) '
            'else ("reject_edge" if region == "on_edge" else '
            '("clamp_low" if region == "below_min" else "clamp_high")))\n'
        )
        return body, axes

    if template_key == "paradox":
        if custom_axes:
            if len(custom_axes) == 2:
                src_ax, emp_ax = custom_axes
                used = {src_ax, emp_ax}
                holds_out = _pick_output_name("claim_holds", used)
                used.add(holds_out)
                outcome_out = _pick_output_name("outcome", used)
                body = (
                    f"domain {domain}\n"
                    "  law paradox_resolution\n"
                    f'    for {src_ax} in ["broad_rule", "strict_rule"]\n'
                    f'    for {emp_ax} in ["confirmed", "exception"]\n'
                    f'    expect {holds_out} = ({emp_ax} == "confirmed")\n'
                    f'    expect {outcome_out} = "empirical_confirmed_broad" if ({src_ax} == "broad_rule" and {emp_ax} == "confirmed") '
                    f'else ("empirical_confirmed_strict" if ({src_ax} == "strict_rule" and {emp_ax} == "confirmed") '
                    f'else ("textual_exception_broad" if {src_ax} == "broad_rule" else "textual_exception_strict"))\n'
                )
                return body, custom_axes
            return _render_custom_bool_precedence(domain, custom_axes, law_name="paradox_resolution"), custom_axes

        axes = ["source_claim", "empirical_check"]
        body = (
            f"domain {domain}\n"
            "  law paradox_resolution\n"
            '    for source_claim in ["broad_rule", "strict_rule"]\n'
            '    for empirical_check in ["confirmed", "exception"]\n'
            '    expect claim_holds = (empirical_check == "confirmed")\n'
            '    expect outcome = "empirical_confirmed_broad" if (source_claim == "broad_rule" and empirical_check == "confirmed") '
            'else ("empirical_confirmed_strict" if (source_claim == "strict_rule" and empirical_check == "confirmed") '
            'else ("textual_exception_broad" if source_claim == "broad_rule" else "textual_exception_strict"))\n'
        )
        return body, axes

    if template_key == "classification":
        if custom_axes:
            if len(custom_axes) == 2:
                kind_ax, mode_ax = custom_axes
                used = {kind_ax, mode_ax}
                val_out = _pick_output_name("requires_validation", used)
                used.add(val_out)
                route_out = _pick_output_name("dispatch_route", used)
                body = (
                    f"domain {domain}\n"
                    "  law dispatch_matrix\n"
                    f'    for {kind_ax} in ["scalar", "sequence", "mapping"]\n'
                    f"    for {mode_ax} in [false, true]\n"
                    f'    expect {val_out} = {mode_ax} or ({kind_ax} == "mapping")\n'
                    f'    expect {route_out} = "strict_scalar" if ({kind_ax} == "scalar" and {mode_ax}) '
                    f'else ("fast_scalar" if {kind_ax} == "scalar" else '
                    f'("strict_seq" if ({kind_ax} == "sequence" and {mode_ax}) else '
                    f'("fast_seq" if {kind_ax} == "sequence" else '
                    f'("strict_map" if {mode_ax} else "checked_map"))))\n'
                )
                return body, custom_axes
            return _render_custom_bool_precedence(domain, custom_axes, law_name="dispatch_matrix"), custom_axes

        axes = ["input_kind", "strict_mode"]
        body = (
            f"domain {domain}\n"
            "  law dispatch_matrix\n"
            '    for input_kind in ["scalar", "sequence", "mapping"]\n'
            "    for strict_mode in [false, true]\n"
            '    expect requires_validation = strict_mode or (input_kind == "mapping")\n'
            '    expect dispatch_route = "strict_scalar" if (input_kind == "scalar" and strict_mode) '
            'else ("fast_scalar" if input_kind == "scalar" else '
            '("strict_seq" if (input_kind == "sequence" and strict_mode) else '
            '("fast_seq" if input_kind == "sequence" else '
            '("strict_map" if strict_mode else "checked_map"))))\n'
        )
        return body, axes

    if template_key == "knowledge_contract":
        # Models Basque Vol. 042 (#67 §2) Round-1 HOLDS recipe:
        # compact 2x2 + 3x2 closed grids, dual-output typed Booleans + epistemic outcome strings.
        if custom_axes:
            return _render_custom_bool_precedence(domain, custom_axes, law_name="empirical_grid"), custom_axes
        stem = domain[:52].rstrip("_") or "knowledge"
        d1 = f"{stem}_primary"
        d2 = f"{stem}_audit"
        axes = ["has_primary_source", "passes_spl_audit", "source_tier", "matches_empirical"]
        body = (
            f"domain {d1}\n"
            "  law primary_vs_counterfactual\n"
            "    for has_primary_source in [false, true]\n"
            "    for passes_spl_audit in [false, true]\n"
            "    expect claim_attested = has_primary_source and passes_spl_audit\n"
            "    expect needs_primary_check = not has_primary_source\n"
            '    expect outcome = "empirical_attested" if (has_primary_source and passes_spl_audit) '
            'else ("empirical_refuted" if has_primary_source else '
            '("counterfactual_unattested" if passes_spl_audit else "counterfactual_rejected"))\n'
            "\n"
            f"domain {d2}\n"
            "  law source_reconciliation\n"
            '    for source_tier in ["primary", "secondary", "derived"]\n'
            "    for matches_empirical in [false, true]\n"
            '    expect authoritative = (source_tier == "primary") and matches_empirical\n'
            "    expect requires_correction = not matches_empirical\n"
            '    expect outcome = "empirical_primary_match" if (source_tier == "primary" and matches_empirical) '
            'else ("empirical_primary_drift" if source_tier == "primary" else '
            '("textual_secondary_match" if (source_tier == "secondary" and matches_empirical) else '
            '("textual_secondary_drift" if source_tier == "secondary" else '
            '("dataset_derived_match" if matches_empirical else "dataset_derived_drift"))))\n'
        )
        return body, axes

    if template_key == "multi_domain":
        if custom_axes:
            return _render_custom_bool_precedence(domain, custom_axes, law_name="primary_gate"), custom_axes
        stem = domain[:54].rstrip("_") or "multi"
        d1 = f"{stem}_gate"
        d2 = f"{stem}_route"
        axes = ["auth_ok", "quota_ok", "route_tier", "strict_mode"]
        body = (
            f"domain {d1}\n"
            "  law admission_gate\n"
            "    for auth_ok in [false, true]\n"
            "    for quota_ok in [false, true]\n"
            "    expect allow_request = auth_ok and quota_ok\n"
            '    expect decision = "deny_auth" if not auth_ok else ("deny_quota" if not quota_ok else "allow_exec")\n'
            "\n"
            f"domain {d2}\n"
            "  law route_dispatch\n"
            '    for route_tier in ["fast", "standard", "fallback"]\n'
            "    for strict_mode in [false, true]\n"
            '    expect audited = strict_mode or (route_tier == "fallback")\n'
            '    expect target = "fast_strict" if (route_tier == "fast" and strict_mode) '
            'else ("fast_open" if route_tier == "fast" else '
            '("std_strict" if (route_tier == "standard" and strict_mode) else '
            '("std_open" if route_tier == "standard" else '
            '("fallback_strict" if strict_mode else "fallback_checked"))))\n'
        )
        return body, axes

    raise ValueError(f"unsupported blueprint template: {template_key!r}")


def blueprint_from_topology(
    topology: str,
    *,
    domain: str = "contract_check",
    axes: Sequence[str] = (),
    ledger_path: str | Path | None = None,
) -> dict[str, Any]:
    """Generate a Round-1-clean `.ac` starter blueprint for *topology* with top-3 hindsight rules."""
    template_key, hs_topology = _normalize_topology_spec(topology)
    valid_domain = _validate_ident(domain, kind="domain")
    custom_axes = _validate_axes(axes)

    advice = advise_ac(
        topology=hs_topology,
        ledger_path=ledger_path,
        limit=3,
        max_tokens=450,
    )
    body, used_axes = _render_topology_body(template_key, valid_domain, custom_axes)
    header = _header_comments(title=f"domain={valid_domain}", topology=template_key, advice=advice)
    ac_text = "\n".join(header) + body

    diag = diagnose_ac(ac_text)
    if diag["summary"]["fail_count"] > 0 or diag["summary"]["warn_count"] > 0:
        raise ValueError(
            f"generated blueprint for {template_key!r} failed self-check: "
            f"verdict={diag['verdict']} ({diag['summary']['fail_count']} FAIL, {diag['summary']['warn_count']} WARN)"
        )

    return {
        "schema": BLUEPRINT_SCHEMA,
        "source_kind": "topology",
        "symbol": None,
        "domain": valid_domain,
        "topology": template_key,
        "hindsight_topology": hs_topology,
        "extracted_axes": [],
        "padded_axes": [],
        "axes": used_axes,
        "ac_text": ac_text,
        "advice": advice,
        "doctor": {
            "verdict": diag["verdict"],
            "fail_count": diag["summary"]["fail_count"],
            "warn_count": diag["summary"]["warn_count"],
            "domains": diag["summary"]["domains"],
            "laws": diag["summary"]["laws"],
            "records": diag["summary"]["records"],
        },
    }


def _collect_functions(tree: ast.AST) -> list[tuple[str, str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    """Collect module-level and class-level function definitions as ``(qualname, bare_name, node)``."""
    found: list[tuple[str, str, ast.FunctionDef | ast.AsyncFunctionDef]] = []

    def _visit_body(stmts: list[ast.stmt], prefix: str) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                found.append((qname, stmt.name, stmt))
            elif isinstance(stmt, ast.ClassDef):
                cprefix = f"{prefix}.{stmt.name}" if prefix else stmt.name
                _visit_body(stmt.body, cprefix)

    if isinstance(tree, ast.Module):
        _visit_body(tree.body, "")
    return found


def _iter_function_local_nodes(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Walk AST nodes inside *fn* without descending into nested `def`/`class` scopes."""
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(reversed(fn.body))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        out.append(node)
        children = list(ast.iter_child_nodes(node))
        for child in reversed(children):
            stack.append(child)
    return out


def _expr_base_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if node.value.id in ("self", "cls"):
            return node.attr
        return f"{node.value.id}_{node.attr}"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "len" and len(node.args) == 1:
        inner = _expr_base_name(node.args[0])
        return f"{inner}_nonempty" if inner else None
    return None


def _extract_guard_signals(
    test_node: ast.AST,
    axes_order: list[str],
    str_enums: dict[str, list[str]],
) -> None:
    """Recursively decompose a Python branch guard into normalized candidate axes & string enums."""
    def _record_axis(raw_name: str) -> str:
        norm = _sanitize_ident(raw_name, fallback="cond", is_axis=True)
        if norm not in axes_order:
            axes_order.append(norm)
        return norm

    def _record_str_enum(raw_name: str, vals: list[str]) -> None:
        norm = _record_axis(raw_name)
        bucket = str_enums.setdefault(norm, [])
        for v in vals:
            if type(v) is str and 1 <= len(v) <= 32 and v.isprintable() and "\n" not in v and "\r" not in v:
                if v not in bucket and len(bucket) < 4:
                    bucket.append(v)

    if isinstance(test_node, ast.BoolOp):
        for val in test_node.values:
            _extract_guard_signals(val, axes_order, str_enums)
        return
    if isinstance(test_node, ast.UnaryOp) and isinstance(test_node.op, ast.Not):
        # Collapse `not x` into the exact positive axis `x`
        _extract_guard_signals(test_node.operand, axes_order, str_enums)
        return
    if isinstance(test_node, ast.Compare) and len(test_node.ops) >= 1:
        lhs_name = _expr_base_name(test_node.left)
        op0 = test_node.ops[0]
        rhs = test_node.comparators[0]
        if lhs_name:
            if isinstance(op0, (ast.Is, ast.IsNot)) and isinstance(rhs, ast.Constant) and rhs.value is None:
                _record_axis(f"has_{lhs_name}")
                return
            if isinstance(op0, (ast.Eq, ast.NotEq)) and isinstance(rhs, ast.Constant):
                if type(rhs.value) is str:
                    _record_str_enum(lhs_name, [rhs.value])
                    return
                if type(rhs.value) is bool:
                    _record_axis(lhs_name)
                    return
                if rhs.value is None:
                    _record_axis(f"has_{lhs_name}")
                    return
            if isinstance(op0, (ast.In, ast.NotIn)) and isinstance(rhs, (ast.Tuple, ast.List, ast.Set)):
                str_vals = [
                    el.value for el in rhs.elts
                    if isinstance(el, ast.Constant) and type(el.value) is str
                ]
                if str_vals:
                    _record_str_enum(lhs_name, str_vals)
                    return
            _record_axis(lhs_name)
            return
        rhs_name = _expr_base_name(rhs)
        if rhs_name:
            _record_axis(rhs_name)
        return
    base = _expr_base_name(test_node)
    if base:
        _record_axis(base)


def blueprint_from_python(
    source: str,
    *,
    symbol: str | None = None,
    domain: str | None = None,
    ledger_path: str | Path | None = None,
) -> dict[str, Any]:
    """Extract parameter & `if`/`elif` branch-guard axes from Python source via stdlib `ast`."""
    if type(source) is not str:
        raise ValueError("source must be a string")
    if "\x00" in source or not source.strip():
        raise ValueError("source must be non-empty Python source without NUL bytes")
    if len(source) > MAX_PYTHON_SOURCE_CHARS:
        raise ValueError(f"Python source exceeds {MAX_PYTHON_SOURCE_CHARS}-char cap")
    if symbol is not None and (type(symbol) is not str or not symbol.strip()):
        raise ValueError("symbol must be a non-empty string when provided")

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError(f"cannot parse Python source: {exc}") from exc

    for idx, _ in enumerate(ast.walk(tree), 1):
        if idx > MAX_PYTHON_AST_NODES:
            raise ValueError(f"Python AST exceeds {MAX_PYTHON_AST_NODES}-node safety cap")

    funcs = _collect_functions(tree)
    if not funcs:
        raise ValueError("no Python function definitions found in source")

    target_qname: str
    target_fn: ast.FunctionDef | ast.AsyncFunctionDef
    if symbol is not None:
        sym = symbol.strip()
        exact = [f for f in funcs if f[0] == sym]
        if len(exact) == 1:
            target_qname, _, target_fn = exact[0]
        else:
            bare = [f for f in funcs if f[1] == sym]
            if len(bare) == 1:
                target_qname, _, target_fn = bare[0]
            elif len(bare) > 1:
                cands = ", ".join(f[0] for f in bare[:6])
                raise ValueError(f"ambiguous symbol {sym!r}; qualify as one of: {cands}")
            else:
                avail = ", ".join(f[0] for f in funcs[:8])
                raise ValueError(f"symbol {sym!r} not found in Python source (available: {avail})")
    else:
        # Prefer first non-private function with guards or parameters
        chosen = None
        for entry in funcs:
            qname, bname, fn = entry
            if not bname.startswith("_"):
                chosen = entry
                break
        target_qname, _, target_fn = chosen if chosen is not None else funcs[0]

    final_domain = (
        _validate_ident(domain, kind="domain")
        if domain is not None
        else _sanitize_ident(target_qname.replace(".", "_"), fallback="py_contract", is_axis=False)
    )

    guard_axes: list[str] = []
    str_enums: dict[str, list[str]] = {}
    branch_count = 0
    for node in _iter_function_local_nodes(target_fn):
        if isinstance(node, (ast.If, ast.IfExp)):
            branch_count += 1
            _extract_guard_signals(node.test, guard_axes, str_enums)
        elif isinstance(node, ast.Assert):
            branch_count += 1
            _extract_guard_signals(node.test, guard_axes, str_enums)

    param_axes: list[str] = []
    all_args = [
        *target_fn.args.posonlyargs,
        *target_fn.args.args,
        *target_fn.args.kwonlyargs,
    ]
    for arg in all_args:
        if arg.arg in ("self", "cls"):
            continue
        norm = _sanitize_ident(arg.arg, fallback="arg", is_axis=True)
        if norm not in param_axes:
            param_axes.append(norm)

    # Guard axes carry highest behavioral signal; follow with remaining parameter axes
    extracted_axes: list[str] = []
    for ax in [*guard_axes, *param_axes]:
        if ax not in extracted_axes:
            extracted_axes.append(ax)

    selected_axes = extracted_axes[:MAX_CUSTOM_AXES]
    padded_axes: list[str] = []
    for pad in ("input_valid", "guard_active"):
        if len(selected_axes) >= 2:
            break
        if pad not in selected_axes:
            selected_axes.append(pad)
            padded_axes.append(pad)

    # Choose topology & render clean Round-1 PASS body
    enum_axis = next((ax for ax in selected_axes if len(str_enums.get(ax, ())) >= 2), None)
    if enum_axis is not None and len(selected_axes) == 2:
        canonical_topo = "classification"
        hs_topo = "categorical_dispatch"
        other_ax = next(ax for ax in selected_axes if ax != enum_axis)
        known_vals = list(str_enums[enum_axis][:3])
        other_lit = "other"
        suffix_i = 1
        while other_lit in known_vals:
            other_lit = f"fallback_other_{suffix_i}"
            suffix_i += 1
        enum_vals = [*known_vals, other_lit]
        vals_lit = ", ".join(json.dumps(v, ensure_ascii=False) for v in enum_vals)
        used = {enum_axis, other_ax}
        flag_out = _pick_output_name("matched_known", used)
        used.add(flag_out)
        route_out = _pick_output_name("outcome", used)
        other_q = json.dumps(other_lit, ensure_ascii=False)
        used_route_lbls: set[str] = {f"{other_lit}_on", f"{other_lit}_off"}
        expr = f'"{other_lit}_on" if {other_ax} else "{other_lit}_off"'
        for idx in range(len(known_vals) - 1, -1, -1):
            v = known_vals[idx]
            vq = json.dumps(v, ensure_ascii=False)
            safe_lbl = _sanitize_ident(v, fallback=f"val_{idx + 1}", is_axis=False)[:18]
            if f"{safe_lbl}_on" in used_route_lbls or f"{safe_lbl}_off" in used_route_lbls:
                safe_lbl = f"val_{idx + 1}"
            used_route_lbls.add(f"{safe_lbl}_on")
            used_route_lbls.add(f"{safe_lbl}_off")
            expr = (
                f'"{safe_lbl}_on" if ({enum_axis} == {vq} and {other_ax}) '
                f'else ("{safe_lbl}_off" if {enum_axis} == {vq} else ({expr}))'
            )
        body = (
            f"domain {final_domain}\n"
            "  law extracted_dispatch\n"
            f"    for {enum_axis} in [{vals_lit}]\n"
            f"    for {other_ax} in [false, true]\n"
            f"    expect {flag_out} = ({enum_axis} != {other_q}) and {other_ax}\n"
            f"    expect {route_out} = {expr}\n"
        )
    elif branch_count >= 2 or len(selected_axes) >= 3:
        canonical_topo = "precedence"
        hs_topo = "state_gate"
        body = _render_custom_bool_precedence(
            final_domain, selected_axes, law_name="extracted_guards", equivalence_pair=False
        )
    else:
        canonical_topo = "equivalence"
        hs_topo = "bool_cube"
        body = _render_custom_bool_precedence(
            final_domain, selected_axes, law_name="extracted_guards", equivalence_pair=(len(selected_axes) == 2)
        )

    advice = advise_ac(
        topology=hs_topo,
        ledger_path=ledger_path,
        limit=3,
        max_tokens=450,
    )
    header = _header_comments(
        title=f"from-python={target_qname}",
        topology=canonical_topo,
        advice=advice,
    )
    ac_text = "\n".join(header) + body

    diag = diagnose_ac(ac_text)
    if diag["summary"]["fail_count"] > 0 or diag["summary"]["warn_count"] > 0:
        raise ValueError(
            f"generated Python blueprint for {target_qname!r} failed self-check: "
            f"verdict={diag['verdict']} ({diag['summary']['fail_count']} FAIL, {diag['summary']['warn_count']} WARN)"
        )

    return {
        "schema": BLUEPRINT_SCHEMA,
        "source_kind": "python",
        "symbol": target_qname,
        "domain": final_domain,
        "topology": canonical_topo,
        "hindsight_topology": hs_topo,
        "extracted_axes": extracted_axes,
        "padded_axes": padded_axes,
        "axes": selected_axes,
        "ac_text": ac_text,
        "advice": advice,
        "doctor": {
            "verdict": diag["verdict"],
            "fail_count": diag["summary"]["fail_count"],
            "warn_count": diag["summary"]["warn_count"],
            "domains": diag["summary"]["domains"],
            "laws": diag["summary"]["laws"],
            "records": diag["summary"]["records"],
        },
    }


def write_new_blueprint_file(output_path: str | Path, content: str) -> Path:
    """Atomically create a brand-new `.ac` file without ever overwriting or following symlinks."""
    if type(content) is not str:
        raise ValueError("blueprint content must be a string")
    if type(output_path) is str and output_path.rstrip() != "" and output_path.endswith(("/", "\\")):
        raise ValueError(f"output path must be a file path, not a directory: {output_path!r}")
    raw_fp = _check_path_str(output_path)
    raw_name = raw_fp.name
    if (
        not raw_name
        or raw_name in (".", "..")
        or os.sep in raw_name
        or (os.altsep is not None and os.altsep in raw_name)
    ):
        raise ValueError(f"invalid output filename: {raw_name!r}")

    fp = _anchor_path(raw_fp)
    if not fp.name or fp.name in (".", ".."):
        raise ValueError(f"invalid output filename: {fp.name!r}")

    parent = fp.parent
    try:
        st_parent = os.lstat(parent)
    except OSError as exc:
        raise ValueError(f"output parent directory does not exist: {parent}") from exc
    if stat.S_ISLNK(st_parent.st_mode):
        raise ValueError(f"output parent directory must not be a symlink: {parent}")
    if not stat.S_ISDIR(st_parent.st_mode):
        raise ValueError(f"output parent is not a directory: {parent}")

    payload = content.encode("utf-8")
    open_flags = (
        os.O_CREAT
        | os.O_EXCL
        | os.O_WRONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_BINARY", 0)
    )

    if os.name == "posix" and _SUPPORTS_CREATE_DIR_FD:
        dflags = (
            os.O_RDONLY
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_DIRECTORY", 0)
        )
        try:
            dir_fd = os.open(os.fspath(parent), dflags)
        except OSError as exc:
            raise ValueError(f"cannot open output directory {parent}: {exc}") from exc
        fd = -1
        created = False
        finished = False
        try:
            st_dir = os.fstat(dir_fd)
            if not stat.S_ISDIR(st_dir.st_mode):
                raise ValueError(f"output parent is not a directory: {parent}")
            st_cur = os.lstat(parent)
            if stat.S_ISLNK(st_cur.st_mode) or (st_cur.st_dev, st_cur.st_ino) != (st_dir.st_dev, st_dir.st_ino):
                raise ValueError(f"output parent directory changed concurrently: {parent}")
            try:
                fd = os.open(fp.name, open_flags, 0o644, dir_fd=dir_fd)
                created = True
            except FileExistsError as exc:
                raise ValueError(f"refusing to overwrite existing path: {fp}") from exc
            except OSError as exc:
                raise ValueError(f"cannot create output file {fp}: {exc}") from exc
            fh = os.fdopen(fd, "wb")
            fd = -1
            with fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            finished = True
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
        finally:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if created and not finished:
                try:
                    os.unlink(fp.name, dir_fd=dir_fd)
                except OSError:
                    pass
            try:
                os.close(dir_fd)
            except OSError:
                pass
        return fp

    # Non-dir_fd / Windows path
    try:
        os.lstat(fp)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise ValueError(f"cannot inspect output path {fp}: {exc}") from exc
    else:
        raise ValueError(f"refusing to overwrite existing path: {fp}")

    fd = -1
    created = False
    finished = False
    try:
        try:
            fd = os.open(os.fspath(fp), open_flags, 0o644)
            created = True
        except FileExistsError as exc:
            raise ValueError(f"refusing to overwrite existing path: {fp}") from exc
        except OSError as exc:
            raise ValueError(f"cannot create output file {fp}: {exc}") from exc
        fh = os.fdopen(fd, "wb")
        fd = -1
        with fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        finished = True
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if created and not finished:
            try:
                os.unlink(fp)
            except OSError:
                pass
    return fp
