"""Cold-start `.ac` blueprint scaffolder (topology templates + Python AST guard extractor).

Generates Round-1-clean Prism `.ac` contracts that embed top pre-flight hindsight
rules as `#` header comments and pass `diagnose_ac` with 0 FAIL and 0 WARN.

Layer L6: imports only `doctor`, `hindsight`, and Python 3.10+ stdlib (zero
dependency on `prism.skeleton`, `prism.glue`, or `prism.ac.learning`; 0 cycles).
"""
from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
import errno
import json
import keyword
import os
from pathlib import Path
import re
import secrets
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
_SUPPORTS_LINK_DIR_FD = _SUPPORTS_CREATE_DIR_FD and (os.link in os.supports_dir_fd)
_LINK_FALLBACK_ERRNOS = frozenset(
    e for e in (
        getattr(errno, "EPERM", None),
        getattr(errno, "EOPNOTSUPP", None),
        getattr(errno, "ENOTSUP", None),
        getattr(errno, "ENOSYS", None),
        getattr(errno, "EXDEV", None),
    )
    if e is not None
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
    if equivalence_pair:
        if len(axes) == 2:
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
        ref = axes[0]
        rest = axes[1:]
        agree_out = _pick_output_name("paths_agree", used)
        used.add(agree_out)
        outcome_out = _pick_output_name("outcome", used)
        agree_expr = " and ".join(f"({ref} == {ax})" for ax in rest)
        out_expr = f'"all_pass" if {ref} else "all_reject"'
        for idx in range(len(rest) - 1, -1, -1):
            ax = rest[idx]
            out_expr = f'"mismatch_{idx + 2}" if ({ax} != {ref}) else ({out_expr})'
        lines = [f"domain {domain}", f"  law {law_name}"]
        for ax in axes:
            lines.append(f"    for {ax} in [false, true]")
        lines.append(f"    expect {agree_out} = {agree_expr}")
        lines.append(f"    expect {outcome_out} = {out_expr}")
        return "\n".join(lines) + "\n"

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
            k = 1
            while f"deny_{k}" in used_labels:
                k += 1
            lbl = f"deny_{k}"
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


def _derive_companion_domain(primary: str, suffix: str, alt_suffix: str) -> str:
    stem = primary[: MAX_IDENT_LEN - len(suffix)].rstrip("_") or "contract"
    cand = f"{stem}{suffix}"
    if cand == primary or not _IDENT_RE.fullmatch(cand):
        stem2 = primary[: MAX_IDENT_LEN - len(alt_suffix)].rstrip("_") or "contract"
        cand = f"{stem2}{alt_suffix}"
    if cand == primary:
        cand = f"{primary[: MAX_IDENT_LEN - 2].rstrip('_') or 'contract'}_2"
    return cand


def _wrap_extra_guard_cascade(extra_guards: list[str], inner_expr: str) -> str:
    if not extra_guards:
        return inner_expr
    compact = sum(len(g) for g in extra_guards) > 90
    used_lbls: set[str] = set()
    labels: list[str] = []
    for idx, g in enumerate(extra_guards):
        lbl = f"guard_deny_{idx + 1}" if compact else f"deny_{g[:18]}"
        if lbl in used_lbls:
            k = 1
            while f"guard_deny_{k}" in used_lbls:
                k += 1
            lbl = f"guard_deny_{k}"
        used_lbls.add(lbl)
        labels.append(lbl)
    expr = inner_expr
    for idx in range(len(extra_guards) - 1, -1, -1):
        expr = f'"{labels[idx]}" if not {extra_guards[idx]} else ({expr})'
    return expr


def _render_epistemic_bool_grid(
    domain: str,
    axes: list[str],
    *,
    law_name: str,
    prefix_ok: str = "empirical",
    prefix_fail: str = "counterfactual",
) -> str:
    used = set(axes)
    attested_out = _pick_output_name("claim_attested", used)
    used.add(attested_out)
    needs_out = _pick_output_name("needs_primary_check", used)
    used.add(needs_out)
    outcome_out = _pick_output_name("outcome", used)
    conj = " and ".join(axes)
    if len(axes) == 2:
        a, b = axes
        out_expr = (
            f'"{prefix_ok}_attested" if ({a} and {b}) '
            f'else ("{prefix_ok}_refuted" if {a} else '
            f'("{prefix_fail}_unattested" if {b} else "{prefix_fail}_rejected"))'
        )
    else:
        compact = sum(len(ax) for ax in axes) > 100
        out_expr = f'"{prefix_ok}_attested"'
        used_lbls: set[str] = {f"{prefix_ok}_attested"}
        labels: list[str] = []
        for idx, ax in enumerate(axes):
            lbl = f"{prefix_fail}_miss_{idx + 1}" if compact else f"{prefix_fail}_{ax[:16]}"
            if lbl in used_lbls:
                k = 1
                while f"{prefix_fail}_miss_{k}" in used_lbls:
                    k += 1
                lbl = f"{prefix_fail}_miss_{k}"
            used_lbls.add(lbl)
            labels.append(lbl)
        for idx in range(len(axes) - 1, -1, -1):
            out_expr = f'"{labels[idx]}" if not {axes[idx]} else ({out_expr})'
    lines = [f"domain {domain}", f"  law {law_name}"]
    for ax in axes:
        lines.append(f"    for {ax} in [false, true]")
    lines.append(f"    expect {attested_out} = {conj}")
    lines.append(f"    expect {needs_out} = not {axes[0]}")
    lines.append(f"    expect {outcome_out} = {out_expr}")
    return "\n".join(lines) + "\n"


def _render_topology_body(template_key: str, domain: str, custom_axes: list[str]) -> tuple[str, list[str], list[str]]:
    """Render `.ac` body for *template_key* and return ``(body_text, used_axes, emitted_domains)``."""
    if template_key == "equivalence":
        axes = custom_axes if custom_axes else ["fast_path_ok", "oracle_ok"]
        return (
            _render_custom_bool_precedence(
                domain, axes, law_name="equivalence_check", equivalence_pair=True
            ),
            axes,
            [domain],
        )

    if template_key == "conservation":
        axes = custom_axes if custom_axes else ["transfer_dir", "capacity_ok"]
        flow_ax, guards = axes[0], axes[1:]
        used = set(axes)
        conserved_out = _pick_output_name("net_conserved", used)
        used.add(conserved_out)
        delta_out = _pick_output_name("ledger_delta", used)
        used.add(delta_out)
        comp_out = _pick_output_name("balance_complement", used)
        used.add(comp_out)
        state_out = _pick_output_name("outcome", used)
        guards_ok = " and ".join(guards)
        guards_expr = f"({guards_ok})" if len(guards) > 1 else guards_ok
        inner_outcome = (
            f'"committed_in" if {flow_ax} == "inflow" '
            f'else ("committed_out" if {flow_ax} == "outflow" else "no_op")'
        )
        outcome_expr = _wrap_extra_guard_cascade(guards, inner_outcome)
        lines = [
            f"domain {domain}",
            "  law conservation_balance",
            f'    for {flow_ax} in ["inflow", "neutral", "outflow"]',
        ]
        for g in guards:
            lines.append(f"    for {g} in [false, true]")
        lines.extend([
            f"    expect {conserved_out} = {guards_ok}",
            f'    expect {delta_out} = 0 if not {guards_expr} else '
            f'((1/2) if {flow_ax} == "inflow" else ((-1/2) if {flow_ax} == "outflow" else 0))',
            f'    expect {comp_out} = 10 if not {guards_expr} else '
            f'((19/2) if {flow_ax} == "inflow" else ((21/2) if {flow_ax} == "outflow" else 10))',
            f"    expect {state_out} = {outcome_expr}",
        ])
        return "\n".join(lines) + "\n", axes, [domain]

    if template_key == "state_machine":
        axes = custom_axes if custom_axes else ["current_state", "event_kind"]
        st_ax, ev_ax, extra = axes[0], axes[1], axes[2:]
        used = set(axes)
        valid_out = _pick_output_name("transition_valid", used)
        used.add(valid_out)
        next_out = _pick_output_name("next_state", used)
        base_valid = f'({st_ax} == "idle" and {ev_ax} == "open") or ({st_ax} == "active" and {ev_ax} != "open")'
        valid_expr = f"({' and '.join(extra)}) and ({base_valid})" if extra else base_valid
        inner_next = (
            f'("active" if {ev_ax} == "open" else "reject") if {st_ax} == "idle" '
            f'else (("active" if {ev_ax} == "step" else ("closed" if {ev_ax} == "close" else "reject")) '
            f'if {st_ax} == "active" else "reject")'
        )
        next_expr = _wrap_extra_guard_cascade(extra, inner_next)
        lines = [
            f"domain {domain}",
            "  law transition_table",
            f'    for {st_ax} in ["idle", "active", "closed"]',
            f'    for {ev_ax} in ["open", "step", "close"]',
        ]
        for g in extra:
            lines.append(f"    for {g} in [false, true]")
        lines.extend([
            f"    expect {valid_out} = {valid_expr}",
            f"    expect {next_out} = {next_expr}",
        ])
        return "\n".join(lines) + "\n", axes, [domain]

    if template_key == "precedence":
        axes = custom_axes if custom_axes else ["auth_ok", "quota_ok", "payload_ok"]
        return _render_custom_bool_precedence(domain, axes, law_name="priority_cascade"), axes, [domain]

    if template_key == "boundary":
        axes = custom_axes if custom_axes else ["region", "inclusive_edge"]
        reg_ax, inc_ax, extra = axes[0], axes[1], axes[2:]
        used = set(axes)
        acc_out = _pick_output_name("accepted", used)
        used.add(acc_out)
        act_out = _pick_output_name("boundary_action", used)
        base_acc = f'({reg_ax} == "in_range") or ({reg_ax} == "on_edge" and {inc_ax})'
        acc_expr = f"({' and '.join(extra)}) and ({base_acc})" if extra else base_acc
        inner_act = (
            f'"accept_interior" if {reg_ax} == "in_range" '
            f'else (("accept_edge" if {inc_ax} else "reject_edge") if {reg_ax} == "on_edge" '
            f'else ("clamp_low" if {reg_ax} == "below_min" else "clamp_high"))'
        )
        act_expr = _wrap_extra_guard_cascade(extra, inner_act)
        lines = [
            f"domain {domain}",
            "  law boundary_regime",
            f'    for {reg_ax} in ["below_min", "on_edge", "in_range", "above_max"]',
            f"    for {inc_ax} in [false, true]",
        ]
        for g in extra:
            lines.append(f"    for {g} in [false, true]")
        lines.extend([
            f"    expect {acc_out} = {acc_expr}",
            f"    expect {act_out} = {act_expr}",
        ])
        return "\n".join(lines) + "\n", axes, [domain]

    if template_key == "paradox":
        axes = custom_axes if custom_axes else ["source_claim", "empirical_check"]
        src_ax, emp_ax, extra = axes[0], axes[1], axes[2:]
        used = set(axes)
        holds_out = _pick_output_name("claim_holds", used)
        used.add(holds_out)
        outcome_out = _pick_output_name("outcome", used)
        holds_expr = f'({" and ".join(extra)}) and ({emp_ax} == "confirmed")' if extra else f'({emp_ax} == "confirmed")'
        inner_out = (
            f'("empirical_confirmed_broad" if {src_ax} == "broad_rule" else "empirical_confirmed_strict") '
            f'if {emp_ax} == "confirmed" '
            f'else ("textual_exception_broad" if {src_ax} == "broad_rule" else "textual_exception_strict")'
        )
        out_expr = _wrap_extra_guard_cascade(extra, inner_out)
        lines = [
            f"domain {domain}",
            "  law paradox_resolution",
            f'    for {src_ax} in ["broad_rule", "strict_rule"]',
            f'    for {emp_ax} in ["confirmed", "exception"]',
        ]
        for g in extra:
            lines.append(f"    for {g} in [false, true]")
        lines.extend([
            f"    expect {holds_out} = {holds_expr}",
            f"    expect {outcome_out} = {out_expr}",
        ])
        return "\n".join(lines) + "\n", axes, [domain]

    if template_key == "classification":
        axes = custom_axes if custom_axes else ["input_kind", "strict_mode"]
        kind_ax, mode_ax, extra = axes[0], axes[1], axes[2:]
        used = set(axes)
        val_out = _pick_output_name("requires_validation", used)
        used.add(val_out)
        route_out = _pick_output_name("dispatch_route", used)
        base_val = f'{mode_ax} or ({kind_ax} == "mapping")'
        val_expr = f"({' and '.join(extra)}) and ({base_val})" if extra else base_val
        inner_route = (
            f'("strict_scalar" if {mode_ax} else "fast_scalar") if {kind_ax} == "scalar" '
            f'else (("strict_seq" if {mode_ax} else "fast_seq") if {kind_ax} == "sequence" '
            f'else ("strict_map" if {mode_ax} else "checked_map"))'
        )
        route_expr = _wrap_extra_guard_cascade(extra, inner_route)
        lines = [
            f"domain {domain}",
            "  law dispatch_matrix",
            f'    for {kind_ax} in ["scalar", "sequence", "mapping"]',
            f"    for {mode_ax} in [false, true]",
        ]
        for g in extra:
            lines.append(f"    for {g} in [false, true]")
        lines.extend([
            f"    expect {val_out} = {val_expr}",
            f"    expect {route_out} = {route_expr}",
        ])
        return "\n".join(lines) + "\n", axes, [domain]

    if template_key == "knowledge_contract":
        # Models Basque Vol. 042 (#67 §2) Round-1 HOLDS recipe:
        # compact 2-domain closed grids, dual-output typed Booleans + epistemic outcome strings.
        d1 = domain
        d2 = _derive_companion_domain(domain, "_audit", "_verify")
        default_d2 = (
            f"domain {d2}\n"
            "  law source_reconciliation\n"
            '    for source_tier in ["primary", "secondary", "derived"]\n'
            "    for matches_empirical in [false, true]\n"
            '    expect authoritative = (source_tier == "primary") and matches_empirical\n'
            "    expect requires_correction = not matches_empirical\n"
            '    expect outcome = ("empirical_primary_match" if matches_empirical else "empirical_primary_drift") '
            'if source_tier == "primary" else (("textual_secondary_match" if matches_empirical else "textual_secondary_drift") '
            'if source_tier == "secondary" else ("dataset_derived_match" if matches_empirical else "dataset_derived_drift"))\n'
        )
        if custom_axes:
            if len(custom_axes) >= 4:
                d1_axes, d2_axes = custom_axes[:2], custom_axes[2:]
                part1 = _render_epistemic_bool_grid(d1, d1_axes, law_name="primary_vs_counterfactual")
                part2 = _render_epistemic_bool_grid(
                    d2, d2_axes, law_name="source_reconciliation", prefix_ok="empirical", prefix_fail="textual"
                )
                return f"{part1}\n{part2}", custom_axes, [d1, d2]
            part1 = _render_epistemic_bool_grid(d1, custom_axes, law_name="primary_vs_counterfactual")
            return f"{part1}\n{default_d2}", [*custom_axes, "source_tier", "matches_empirical"], [d1, d2]

        axes = ["has_primary_source", "passes_spl_audit", "source_tier", "matches_empirical"]
        part1 = _render_epistemic_bool_grid(
            d1, ["has_primary_source", "passes_spl_audit"], law_name="primary_vs_counterfactual"
        )
        return f"{part1}\n{default_d2}", axes, [d1, d2]

    if template_key == "multi_domain":
        d1 = domain
        d2 = _derive_companion_domain(domain, "_route", "_dispatch")
        default_d2 = (
            f"domain {d2}\n"
            "  law route_dispatch\n"
            '    for route_tier in ["fast", "standard", "fallback"]\n'
            "    for strict_mode in [false, true]\n"
            '    expect audited = strict_mode or (route_tier == "fallback")\n'
            '    expect target = ("fast_strict" if strict_mode else "fast_open") if route_tier == "fast" '
            'else (("std_strict" if strict_mode else "std_open") if route_tier == "standard" '
            'else ("fallback_strict" if strict_mode else "fallback_checked"))\n'
        )
        if custom_axes:
            if len(custom_axes) >= 4:
                d1_axes, d2_axes = custom_axes[:2], custom_axes[2:]
                part1 = _render_custom_bool_precedence(d1, d1_axes, law_name="admission_gate")
                part2 = _render_custom_bool_precedence(d2, d2_axes, law_name="route_dispatch")
                return f"{part1}\n{part2}", custom_axes, [d1, d2]
            part1 = _render_custom_bool_precedence(d1, custom_axes, law_name="admission_gate")
            return f"{part1}\n{default_d2}", [*custom_axes, "route_tier", "strict_mode"], [d1, d2]

        axes = ["auth_ok", "quota_ok", "route_tier", "strict_mode"]
        part1 = _render_custom_bool_precedence(d1, ["auth_ok", "quota_ok"], law_name="admission_gate")
        return f"{part1}\n{default_d2}", axes, [d1, d2]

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
    body, used_axes, emitted_domains = _render_topology_body(template_key, valid_domain, custom_axes)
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
        "domain": emitted_domains[0],
        "domains": emitted_domains,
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
    """Iteratively collect module-level and class-level function definitions (zero recursion)."""
    found: list[tuple[str, str, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    if not isinstance(tree, ast.Module):
        return found
    stack: list[tuple[list[ast.stmt], int, str]] = [(tree.body, 0, "")]
    while stack:
        stmts, idx, prefix = stack[-1]
        if idx >= len(stmts):
            stack.pop()
            continue
        stack[-1] = (stmts, idx + 1, prefix)
        stmt = stmts[idx]
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
            found.append((qname, stmt.name, stmt))
        elif isinstance(stmt, ast.ClassDef):
            cprefix = f"{prefix}.{stmt.name}" if prefix else stmt.name
            stack.append((stmt.body, 0, cprefix))
    return found


_NESTED_SCOPE_NODES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def _iter_function_local_nodes(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Walk AST nodes inside *fn* without descending into nested `def`/`class`/`lambda`/comprehension scopes."""
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(reversed(fn.body))
    while stack:
        node = stack.pop()
        if isinstance(node, _NESTED_SCOPE_NODES):
            continue
        out.append(node)
        children = list(ast.iter_child_nodes(node))
        for child in reversed(children):
            stack.append(child)
    return out


def _expr_base_name(node: ast.AST) -> tuple[str, str] | None:
    """Return ``(raw_key, display_base)`` so ``self.ready`` and local ``ready`` stay distinct."""
    cur: ast.AST = node
    wrap_nonempty = False
    while (
        isinstance(cur, ast.Call)
        and isinstance(cur.func, ast.Name)
        and cur.func.id == "len"
        and len(cur.args) == 1
    ):
        wrap_nonempty = True
        cur = cur.args[0]
    raw_key: str | None = None
    display: str | None = None
    if isinstance(cur, ast.Name):
        raw_key = cur.id
        display = cur.id
    elif isinstance(cur, ast.Attribute) and isinstance(cur.value, ast.Name):
        raw_key = f"{cur.value.id}.{cur.attr}"
        display = cur.attr if cur.value.id in ("self", "cls") else f"{cur.value.id}_{cur.attr}"
    if raw_key is None or display is None:
        return None
    if wrap_nonempty:
        return f"len:{raw_key}", f"{display}_nonempty"
    return raw_key, display


def _bind_raw_axis(
    raw_key: str,
    display_base: str,
    raw_to_axis: dict[str, str],
    used_axis_names: set[str],
    *,
    fallback: str,
) -> str:
    """Bind raw Python identifier to a unique sanitized `.ac` axis name without collapsing distinct inputs."""
    existing = raw_to_axis.get(raw_key)
    if existing is not None:
        return existing
    base = _sanitize_ident(display_base, fallback=fallback, is_axis=True)
    cand = base
    if cand in used_axis_names:
        n = 2
        while True:
            suffix = f"_{n}"
            max_stem = max(1, 40 - len(suffix))
            stem = base[:max_stem].rstrip("_")
            while stem.endswith(("_or", "_and")):
                stem = stem.rsplit("_", 1)[0].rstrip("_")
            if not stem or not stem[0].isalpha():
                stem = fallback[:max_stem].rstrip("_") or "x"
            cand = f"{stem}{suffix}"
            if (
                cand not in used_axis_names
                and cand not in _RESERVED_IDENTS
                and not keyword.iskeyword(cand)
                and not cand.startswith(("true_", "false_"))
                and not _COMPOUND_RE.search(cand)
            ):
                break
            n += 1
    used_axis_names.add(cand)
    raw_to_axis[raw_key] = cand
    return cand


def _extract_guard_signals(
    test_node: ast.AST,
    axes_order: list[str],
    str_enums: dict[str, list[str]],
    raw_to_axis: dict[str, str],
    used_axis_names: set[str],
) -> None:
    """Iteratively decompose a Python branch guard into disambiguated axes & string enums (zero recursion)."""
    def _record_axis(raw_key: str, display_base: str) -> str:
        norm = _bind_raw_axis(raw_key, display_base, raw_to_axis, used_axis_names, fallback="cond")
        if norm not in axes_order:
            axes_order.append(norm)
        return norm

    def _record_str_enum(raw_key: str, display_base: str, vals: list[str]) -> None:
        norm = _record_axis(raw_key, display_base)
        bucket = str_enums.setdefault(norm, [])
        for v in vals:
            if type(v) is str and 1 <= len(v) <= 32 and v.isprintable() and "\n" not in v and "\r" not in v:
                if v not in bucket and len(bucket) < 64:
                    bucket.append(v)

    work: list[ast.AST] = [test_node]
    while work:
        cur = work.pop()
        if isinstance(cur, ast.BoolOp):
            for val in reversed(cur.values):
                work.append(val)
            continue
        if isinstance(cur, ast.UnaryOp) and isinstance(cur.op, ast.Not):
            # Collapse arbitrarily deep `not not ... x` chains iteratively to positive `x`
            work.append(cur.operand)
            continue
        if isinstance(cur, ast.Compare) and len(cur.ops) >= 1:
            operands = [cur.left, *cur.comparators]
            for left_n, op_i, right_n in zip(operands, cur.ops, cur.comparators):
                lhs = _expr_base_name(left_n)
                rhs = _expr_base_name(right_n)
                if isinstance(op_i, (ast.Is, ast.IsNot, ast.Eq, ast.NotEq)):
                    var_pair: tuple[str, str] | None = None
                    const_val: Any = None
                    has_const = False
                    if lhs is not None and isinstance(right_n, ast.Constant):
                        var_pair, const_val, has_const = lhs, right_n.value, True
                    elif rhs is not None and isinstance(left_n, ast.Constant):
                        var_pair, const_val, has_const = rhs, left_n.value, True
                    if has_const and var_pair is not None:
                        v_raw, v_disp = var_pair
                        if const_val is None:
                            _record_axis(f"has:{v_raw}", f"has_{v_disp}")
                            continue
                        if isinstance(op_i, (ast.Eq, ast.NotEq)):
                            if type(const_val) is str:
                                _record_str_enum(v_raw, v_disp, [const_val])
                                continue
                            if type(const_val) is bool:
                                _record_axis(v_raw, v_disp)
                                continue
                        _record_axis(v_raw, v_disp)
                        continue
                if (
                    isinstance(op_i, (ast.In, ast.NotIn))
                    and lhs is not None
                    and isinstance(right_n, (ast.Tuple, ast.List, ast.Set))
                ):
                    str_vals = [
                        el.value for el in right_n.elts
                        if isinstance(el, ast.Constant) and type(el.value) is str
                    ]
                    if str_vals:
                        _record_str_enum(lhs[0], lhs[1], str_vals)
                        continue
                if lhs is not None:
                    _record_axis(lhs[0], lhs[1])
                if rhs is not None:
                    _record_axis(rhs[0], rhs[1])
            continue
        base = _expr_base_name(cur)
        if base is not None:
            _record_axis(base[0], base[1])


def _iter_fn_params(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.arg]:
    """Return all declared parameters including `*vararg` and `**kwarg` (skipping `self`/`cls`)."""
    params: list[ast.arg] = [
        *fn.args.posonlyargs,
        *fn.args.args,
        *fn.args.kwonlyargs,
    ]
    if fn.args.vararg is not None:
        params.append(fn.args.vararg)
    if fn.args.kwarg is not None:
        params.append(fn.args.kwarg)
    return [a for a in params if a.arg not in ("self", "cls")]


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
        def _has_signal(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
            if _iter_fn_params(fn):
                return True
            return any(
                isinstance(n, (ast.If, ast.IfExp, ast.Assert))
                for n in _iter_function_local_nodes(fn)
            )

        # Priority: (1) non-private with guards/params, (2) private with guards/params,
        # (3) first non-private, (4) first function in module.
        chosen = (
            next((e for e in funcs if not e[1].startswith("_") and _has_signal(e[2])), None)
            or next((e for e in funcs if _has_signal(e[2])), None)
            or next((e for e in funcs if not e[1].startswith("_")), None)
            or funcs[0]
        )
        target_qname, _, target_fn = chosen

    final_domain = (
        _validate_ident(domain, kind="domain")
        if domain is not None
        else _sanitize_ident(target_qname.replace(".", "_"), fallback="py_contract", is_axis=False)
    )

    guard_axes: list[str] = []
    str_enums: dict[str, list[str]] = {}
    raw_to_axis: dict[str, str] = {}
    used_axis_names: set[str] = set()
    branch_count = 0
    for node in _iter_function_local_nodes(target_fn):
        if isinstance(node, (ast.If, ast.IfExp)):
            branch_count += 1
            _extract_guard_signals(node.test, guard_axes, str_enums, raw_to_axis, used_axis_names)
        elif isinstance(node, ast.Assert):
            branch_count += 1
            _extract_guard_signals(node.test, guard_axes, str_enums, raw_to_axis, used_axis_names)

    param_axes: list[str] = []
    for arg in _iter_fn_params(target_fn):
        norm = _bind_raw_axis(arg.arg, arg.arg, raw_to_axis, used_axis_names, fallback="arg")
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

    # Choose topology & render clean Round-1 PASS body (respecting <= 740c headroom)
    enum_axis = next((ax for ax in selected_axes if len(str_enums.get(ax, ())) >= 2), None)
    body: str | None = None
    canonical_topo = ""
    hs_topo = ""
    if enum_axis is not None and len(selected_axes) == 2:
        other_ax = next(ax for ax in selected_axes if ax != enum_axis)
        all_seen = set(str_enums[enum_axis])
        other_lit = "other"
        suffix_i = 1
        while other_lit in all_seen:
            other_lit = f"fallback_other_{suffix_i}"
            suffix_i += 1
        other_q = json.dumps(other_lit, ensure_ascii=False)
        used = {enum_axis, other_ax}
        flag_out = _pick_output_name("matched_known", used)
        used.add(flag_out)
        route_out = _pick_output_name("outcome", used)
        flag_expr = f"({enum_axis} != {other_q}) and {other_ax}"
        for max_known in (3, 2):
            known_vals = list(str_enums[enum_axis][:max_known])
            if len(known_vals) < 2:
                continue
            enum_vals = [*known_vals, other_lit]
            vals_lit = ", ".join(json.dumps(v, ensure_ascii=False) for v in enum_vals)
            used_route_lbls: set[str] = {f"{other_lit}_on", f"{other_lit}_off"}
            expr = f'"{other_lit}_on" if {other_ax} else "{other_lit}_off"'
            for idx in range(len(known_vals) - 1, -1, -1):
                v = known_vals[idx]
                vq = json.dumps(v, ensure_ascii=False)
                safe_lbl = _sanitize_ident(v, fallback="val", is_axis=False)[:18]
                if f"{safe_lbl}_on" in used_route_lbls or f"{safe_lbl}_off" in used_route_lbls:
                    k = 1
                    while f"val_{k}_on" in used_route_lbls or f"val_{k}_off" in used_route_lbls:
                        k += 1
                    safe_lbl = f"val_{k}"
                used_route_lbls.add(f"{safe_lbl}_on")
                used_route_lbls.add(f"{safe_lbl}_off")
                expr = (
                    f'("{safe_lbl}_on" if {other_ax} else "{safe_lbl}_off") '
                    f"if {enum_axis} == {vq} else ({expr})"
                )
            if len(expr) <= 740 and len(flag_expr) <= 740 and len(vals_lit) <= 700:
                canonical_topo = "classification"
                hs_topo = "categorical_dispatch"
                body = (
                    f"domain {final_domain}\n"
                    "  law extracted_dispatch\n"
                    f"    for {enum_axis} in [{vals_lit}]\n"
                    f"    for {other_ax} in [false, true]\n"
                    f"    expect {flag_out} = {flag_expr}\n"
                    f"    expect {route_out} = {expr}\n"
                )
                break

    if body is None:
        if branch_count >= 2 or len(selected_axes) >= 3:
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
        "domains": [final_domain],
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
    if stat.S_ISLNK(st_parent.st_mode) or getattr(st_parent, "st_reparse_tag", 0) != 0:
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
        tmp_name = ""
        tmp_created = False
        try:
            st_dir = os.fstat(dir_fd)
            if not stat.S_ISDIR(st_dir.st_mode):
                raise ValueError(f"output parent is not a directory: {parent}")
            st_cur = os.lstat(parent)
            if (
                stat.S_ISLNK(st_cur.st_mode)
                or getattr(st_cur, "st_reparse_tag", 0) != 0
                or (st_cur.st_dev, st_cur.st_ino) != (st_dir.st_dev, st_dir.st_ino)
            ):
                raise ValueError(f"output parent directory changed concurrently: {parent}")
            # Fast early rejection if destination already exists (regular, dir, or dangling symlink)
            try:
                os.stat(fp.name, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise ValueError(f"cannot inspect output path {fp}: {exc}") from exc
            else:
                raise ValueError(f"refusing to overwrite existing path: {fp}")

            # Stage full fsynced content in a private temp file, then atomically publish via os.link
            # so partial bytes are never exposed at fp and cleanup NEVER unlinks fp.
            for _ in range(16):
                cand = f".prism-bp-{os.getpid()}-{secrets.token_hex(8)}.tmp"
                try:
                    fd = os.open(cand, open_flags, 0o644, dir_fd=dir_fd)
                    tmp_name = cand
                    tmp_created = True
                    break
                except FileExistsError:
                    continue
                except OSError as exc:
                    raise ValueError(f"cannot create staging file in {parent}: {exc}") from exc
            if not tmp_created:
                raise ValueError(f"could not create unique staging file in {parent}")

            fh = os.fdopen(fd, "wb")
            fd = -1
            with fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())

            st_cur2 = os.lstat(parent)
            if (
                stat.S_ISLNK(st_cur2.st_mode)
                or getattr(st_cur2, "st_reparse_tag", 0) != 0
                or (st_cur2.st_dev, st_cur2.st_ino) != (st_dir.st_dev, st_dir.st_ino)
            ):
                raise ValueError(f"output parent directory changed concurrently: {parent}")

            try:
                if _SUPPORTS_LINK_DIR_FD:
                    os.link(tmp_name, fp.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                else:
                    os.link(parent / tmp_name, fp)
            except FileExistsError as exc:
                raise ValueError(f"refusing to overwrite existing path: {fp}") from exc
            except OSError as exc:
                if exc.errno not in _LINK_FALLBACK_ERRNOS:
                    raise ValueError(f"cannot publish output file {fp}: {exc}") from exc
                # Filesystem/sandbox without hardlinks: direct O_CREAT|O_EXCL without ever unlinking fp
                try:
                    fd = os.open(fp.name, open_flags, 0o644, dir_fd=dir_fd)
                except FileExistsError as fexc:
                    raise ValueError(f"refusing to overwrite existing path: {fp}") from fexc
                except OSError as oexc:
                    raise ValueError(f"cannot create output file {fp}: {oexc}") from oexc
                fh_fb = os.fdopen(fd, "wb")
                fd = -1
                with fh_fb:
                    fh_fb.write(payload)
                    fh_fb.flush()
                    os.fsync(fh_fb.fileno())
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
            if tmp_created:
                try:
                    os.unlink(tmp_name, dir_fd=dir_fd)
                except OSError:
                    pass
            try:
                os.close(dir_fd)
            except OSError:
                pass
        return fp

    # Non-dir_fd / Windows path: atomic staging via unique temp file + os.link (never unlinks fp)
    try:
        os.lstat(fp)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise ValueError(f"cannot inspect output path {fp}: {exc}") from exc
    else:
        raise ValueError(f"refusing to overwrite existing path: {fp}")

    fd = -1
    tmp_path: Path | None = None
    tmp_created = False
    try:
        for _ in range(16):
            cand_p = parent / f".prism-bp-{os.getpid()}-{secrets.token_hex(8)}.tmp"
            try:
                fd = os.open(os.fspath(cand_p), open_flags, 0o644)
                tmp_path = cand_p
                tmp_created = True
                break
            except FileExistsError:
                continue
            except OSError as exc:
                raise ValueError(f"cannot create staging file in {parent}: {exc}") from exc
        if not tmp_created or tmp_path is None:
            raise ValueError(f"could not create unique staging file in {parent}")
        fh = os.fdopen(fd, "wb")
        fd = -1
        with fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(tmp_path, fp)
        except FileExistsError as exc:
            raise ValueError(f"refusing to overwrite existing path: {fp}") from exc
        except OSError as exc:
            if exc.errno not in _LINK_FALLBACK_ERRNOS:
                raise ValueError(f"cannot publish output file {fp}: {exc}") from exc
            try:
                fd = os.open(os.fspath(fp), open_flags, 0o644)
            except FileExistsError as fexc:
                raise ValueError(f"refusing to overwrite existing path: {fp}") from fexc
            except OSError as oexc:
                raise ValueError(f"cannot create output file {fp}: {oexc}") from oexc
            fh_fb = os.fdopen(fd, "wb")
            fd = -1
            with fh_fb:
                fh_fb.write(payload)
                fh_fb.flush()
                os.fsync(fh_fb.fileno())
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_created and tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return fp
