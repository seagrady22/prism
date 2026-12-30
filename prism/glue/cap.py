"""Capped Height-2 Glue envelope (step) and static AC -> Requirements Trap Registry (traps)."""
from __future__ import annotations

from .adaptive import adapt
from .alignment import align
from .bridge import _digest, bridge
from .corroboration import corroborate
from .delegation import delegate
from .memory import memory
from .planner import _fields, _label, plan
from .recursive import recursive
from .refinement import refine

_METHODS = (
    "plan",
    "refine",
    "memory",
    "adapt",
    "bridge",
    "align",
    "corroborate",
    "recursive",
    "delegate",
)

# Axioms that must never be papered over by Tier-2 agent synthesis; they halt directly to the human authority.
_HARD_HALT_AXIOMS = frozenset({
    "contradiction",
    "corroboration_fault_budget",
    "unobservable",
})

_CONTRADICTION_MARKERS = (
    "contradictory",
    "no compatible",
    "exclusive links contradict",
)

_DIAGNOSTIC_FIELDS = [
    "trap_id",
    "domain",
    "scope",
    "inputs",
    "broken_axiom",
    "event_ids",
]


def _assumptions(method: str, payload: dict) -> list[str]:
    if method == "plan":
        return [
            "finite_policy_table<=16x16",
            "caller_authenticated_authority",
            "scope_digest_match",
            "unit_cost_questions",
        ]
    if method == "refine":
        return [
            "finite_two_symbol_probe_domain_len<=4",
            "deterministic_stream_receiver",
            "caller_authenticated_authority",
            "evidence_cap<=128",
        ]
    if method == "memory":
        return [
            "deterministic_mealy_reset_stream",
            "bounded_depth<=12_words<=4096",
            "caller_authenticated_authority",
        ]
    if method == "adapt":
        return [
            "complete_memory_table_depth>=3",
            "seven_method_segment_vocabulary",
            "replay_consistency_through_depth",
            "no_horizon_cutoff_guarantee_beyond_depth",
        ]
    if method == "bridge":
        return [
            "finite_goal_candidates<=16",
            "caller_authenticated_per_question_sources",
            "scope_digest_match",
        ]
    if method == "align":
        base = [
            "aligned_boolean_leaves<=12_events<=4096",
            "caller_authenticated_authority",
        ]
        if payload.get("mode") == "markers":
            base.append("consistent_shared_marker_keys")
        else:
            base.append("complete_binary_coverage_prior_single_permuted_leaf")
        return base
    if method == "corroborate":
        faults = payload.get("faults", 1)
        return [
            "stable_hidden_origin_per_witness",
            "exact_relay_on_common_observations",
            f"wrong_origins<={faults}",
            "caller_authenticated_witness_sources",
        ]
    if method == "recursive":
        return [
            "aligned_boolean_leaves<=12_events<=4096",
            "perfect_local_scores_do_not_imply_joint_validity",
            "missing_combination_requires_external_confirmation",
        ]
    if method == "delegate":
        return [
            "single_or_two_field_deterministic_int64_peer",
            "shared_immutable_row_revision",
            "8x8_grid_probe_matches_measurement_function",
            "ticket_verified_peer_replies",
        ]
    raise ValueError(f"unknown Glue method: {method}")


def _extract_next(method: str, report: dict) -> dict | None:
    nxt = report.get("next")
    if nxt is None:
        return None
    if method == "align":
        return {
            "source": report.get("authority", "authority"),
            "scope": report.get("scope"),
            "question": nxt,
        }
    if method == "corroborate":
        return {
            "source": nxt.get("source"),
            "scope": nxt.get("scope", report.get("scope")),
            "question": nxt,
        }
    return {
        "source": nxt.get("source", report.get("authority")),
        "scope": nxt.get("scope", report.get("scope")),
        "question": nxt,
    }


def _classify(method: str, report: dict) -> tuple[str, str, str | None, object]:
    """Map heterogeneous Glue statuses into the Height-2 triad: RESOLVED | ASK | ESCALATE."""
    if method == "recursive":
        if report.get("refuted"):
            return "ESCALATE", "refuted", "joint_refutation", report["refuted"]
        if report.get("candidates"):
            return "ESCALATE", "candidates_found", "unconfirmed_joint_gap", report["candidates"][:16]
        return "RESOLVED", "no_gaps", None, None

    raw = str(report.get("status", "unknown"))

    if method == "plan":
        if raw == "agree_on_table":
            return "RESOLVED", raw, None, None
        return "ASK", raw, None, None

    if method == "refine":
        if raw in ("agree_on_probes", "no_witness"):
            return "RESOLVED", raw, None, None
        if raw in ("challenge", "ask"):
            return "ASK", raw, None, None
        if raw == "unsupported":
            return "ESCALATE", raw, "vocabulary", report.get("witness")
        if raw == "planner_limit":
            return "ESCALATE", raw, "complexity_bound", len(report.get("classes") or [])
        return "ESCALATE", raw, "budget", report.get("observed")

    if method == "memory":
        if raw == "complete":
            return "RESOLVED", raw, None, None
        return "ASK", raw, None, None

    if method == "adapt":
        if raw in ("retained", "replaced"):
            return "RESOLVED", raw, None, None
        return "ESCALATE", raw, "vocabulary", report.get("counterexample")

    if method == "bridge":
        if raw == "resolved":
            return "RESOLVED", raw, None, None
        if raw == "ask":
            return "ASK", raw, None, None
        return "ESCALATE", raw, "unobservable", report.get("conflicts")

    if method == "align":
        if raw == "resolved":
            return "RESOLVED", raw, None, None
        if raw == "ask":
            return "ASK", raw, None, None
        if raw == "conflict":
            return "ESCALATE", raw, "contradiction", report.get("hypotheses")
        return "ESCALATE", raw, "alignment", report.get("keys") or report.get("hypotheses")

    if method == "corroborate":
        if raw == "resolved":
            return "RESOLVED", raw, None, None
        if raw == "ask":
            return "ASK", raw, None, None
        if raw == "conflict":
            return "ESCALATE", raw, "corroboration_fault_budget", {
                "groups": report.get("groups"),
                "observed": report.get("observed"),
            }
        return "ESCALATE", raw, "corroboration_unseparated", {
            "groups": report.get("groups"),
            "separated": report.get("separated"),
        }

    if method == "delegate":
        if raw in ("local", "delegated"):
            return "RESOLVED", raw, None, None
        if raw == "budget":
            return "ESCALATE", raw, "budget", {"calls": report.get("calls"), "failed": report.get("failed")}
        if raw == "insufficient":
            return "ESCALATE", raw, "insufficient_data", {"local_rejected": report.get("local_rejected")}
        return "ESCALATE", raw, "vocabulary", {"local_rejected": report.get("local_rejected"), "failed": report.get("failed")}

    raise ValueError(f"unsupported Glue method: {method}")


def step(request: dict, *, peers=None, advisers=None) -> dict:
    """Run any capped Glue primitive behind one uniform Height-2 verdict envelope.

    Returns one of three verdicts:
    - RESOLVED: proved inside declared axioms (no further recursion).
    - ASK: exact minimal next question routed to a named source/authority.
    - ESCALATE: flat Height-2 jump branch naming the broken axiom, witness, and
      whether bounded Tier-2 reframing is still permitted or execution must halt
      directly to the human owner/admin (halt_to_human=True).
    """
    if not isinstance(request, dict):
        raise ValueError("expected a Glue step request")
    req = {
        "max_synthesis": 2,
        "synthesis_used": 0,
        "escalation_owner": "authority",
        "delegate_strategy": "probe",
        **request,
    }
    _fields(req, ("method", "payload", "max_synthesis", "synthesis_used", "escalation_owner", "delegate_strategy"))
    method = _label(req["method"])
    if method not in _METHODS:
        raise ValueError(f"method must be one of: {', '.join(_METHODS)}")
    payload = req["payload"]
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    max_syn = req["max_synthesis"]
    used_syn = req["synthesis_used"]
    if type(max_syn) is not int or not 0 <= max_syn <= 8:
        raise ValueError("max_synthesis must be an integer from 0 to 8")
    if type(used_syn) is not int or not 0 <= used_syn <= 8:
        raise ValueError("synthesis_used must be an integer from 0 to 8")
    owner = _label(req["escalation_owner"])
    d_strat = _label(req["delegate_strategy"])
    if d_strat not in ("probe", "serial", "all"):
        raise ValueError("delegate_strategy must be probe, serial or all")

    assumptions = _assumptions(method, payload)
    envelope_scope = _digest({"experiment": "glue-cap-v1", "method": method, "owner": owner})

    try:
        if method == "plan":
            report = plan(payload)
        elif method == "refine":
            report = refine(payload)
        elif method == "memory":
            report = memory(payload)
        elif method == "adapt":
            report = adapt(payload, advisers=advisers)
        elif method == "bridge":
            report = bridge(payload)
        elif method == "align":
            report = align(payload)
        elif method == "corroborate":
            report = corroborate(payload)
        elif method == "recursive":
            report = recursive(payload)
        else:
            report = delegate(payload, peers=peers, strategy=d_strat)
    except ValueError as exc:
        msg = str(exc)
        if not any(m in msg for m in _CONTRADICTION_MARKERS):
            raise
        remaining = max(0, max_syn - used_syn)
        return {
            "verdict": "ESCALATE",
            "method": method,
            "scope": envelope_scope,
            "raw_status": "contradiction",
            "assumptions": assumptions,
            "next_question": None,
            "escalation": {
                "broken_axiom": "contradiction",
                "owner": owner,
                "synthesis_allowed": False,
                "synthesis_remaining": remaining,
                "halt_to_human": True,
                "banner": "RED_CALL_ADMIN",
                "witness": {"error": msg},
                "trace": {
                    "method": method,
                    "raw_status": "contradiction",
                    "scope": envelope_scope,
                    "assumptions_count": len(assumptions),
                },
            },
            "result": None,
        }

    scope = report.get("scope") or envelope_scope
    verdict, raw_status, broken_axiom, witness = _classify(method, report)
    next_q = _extract_next(method, report) if verdict == "ASK" else None
    escalation = None
    if verdict == "ESCALATE":
        remaining = max(0, max_syn - used_syn)
        synthesis_allowed = (remaining > 0) and (broken_axiom not in _HARD_HALT_AXIOMS)
        escalation = {
            "broken_axiom": broken_axiom,
            "owner": owner,
            "synthesis_allowed": synthesis_allowed,
            "synthesis_remaining": remaining,
            "halt_to_human": not synthesis_allowed,
            "banner": "RED_CALL_ADMIN" if not synthesis_allowed else "AMBER_REFRAME_OR_ESCALATE",
            "witness": witness,
            "trace": {
                "method": method,
                "raw_status": raw_status,
                "scope": scope,
                "assumptions_count": len(assumptions),
            },
        }
    return {
        "verdict": verdict,
        "method": method,
        "scope": scope,
        "raw_status": raw_status,
        "assumptions": assumptions,
        "next_question": next_q,
        "escalation": escalation,
        "result": report,
    }


def _serial_inputs(inp: dict) -> dict:
    from prism import ac

    out = {}
    for k in sorted(inp):
        v = inp[k]
        out[k] = v if type(v) in (bool, int, str) else ac.serial(v)
    return out


def _is_degenerate_1d_string_checklist(laws) -> bool:
    """Return True if every law in a domain varies at most one string-valued input axis."""
    if not laws:
        return False
    saw_str_1d = False
    for law in laws:
        cases = getattr(law, "cases", None) or ()
        if not cases:
            continue
        keys = list(cases[0][0].keys())
        varying: dict[str, list] = {}
        for k in keys:
            vals = []
            for inp, _ in cases:
                v = inp.get(k)
                if v not in vals:
                    vals.append(v)
            if len(vals) > 1:
                varying[k] = vals
        if len(varying) > 1:
            return False
        if len(varying) == 1:
            vals = next(iter(varying.values()))
            if all(isinstance(v, str) for v in vals):
                saw_str_1d = True
            else:
                return False
    return saw_str_1d


def traps(request: dict) -> dict:
    """Compile a static AC -> Requirements Trap Registry lighting up every jump branch.

    Inspects 1..32 .ac contracts, exposing:
    1. unsettled_ac_stub (RED_CALL_ADMIN): empty-space probes + declared open AC stubs.
    2. contradiction_guard (RED_CALL_ADMIN): defensive fail-closed trap per domain.
    3. named_operational_escalation (AMBER_HUMAN_WORKFLOW): verified intentional human workflows.
    """
    from prism import ac

    if not isinstance(request, dict):
        raise ValueError("expected a traps request")
    req = {
        "escalation_outputs": {},
        "unsettled": [],
        "admin_owner": "admin",
        "probe_limit": 12,
        "reject_degenerate_checklists": False,
        **request,
    }
    _fields(
        req,
        (
            "family",
            "revision",
            "contracts",
            "escalation_outputs",
            "unsettled",
            "admin_owner",
            "probe_limit",
            "reject_degenerate_checklists",
        ),
    )
    family = _label(req["family"])
    revision = _label(req["revision"])
    admin_owner = _label(req["admin_owner"])
    probe_limit = req["probe_limit"]
    reject_degenerate = req["reject_degenerate_checklists"]
    if type(reject_degenerate) is not bool:
        raise ValueError("reject_degenerate_checklists must be a boolean")
    if type(probe_limit) is not int or not 1 <= probe_limit <= 32:
        raise ValueError("probe_limit must be an integer from 1 to 32")

    contracts = req["contracts"]
    if isinstance(contracts, str):
        if not contracts.strip() or len(contracts) > 256_000:
            raise ValueError("expected non-empty .ac source text (<= 256,000 chars)")
        contracts = ac.parse_domains(contracts)
    if not isinstance(contracts, dict) or not 1 <= len(contracts) <= 32:
        raise ValueError("expected 1 to 32 named .ac contracts (dict or multi-domain .ac string)")
    esc_outputs = req["escalation_outputs"]
    if not isinstance(esc_outputs, dict) or len(esc_outputs) > 64:
        raise ValueError("expected at most 64 escalation_outputs definitions")
    esc_spec = {}
    for field_name, meta in esc_outputs.items():
        fname = _label(field_name)
        if not isinstance(meta, dict):
            raise ValueError(f"escalation_outputs[{fname!r}] must be an object with owner and why")
        if "reason" in meta and "why" in meta:
            raise ValueError(f"escalation_outputs[{fname!r}] specifies both 'why' and 'reason'; pass 'why' only")
        norm_meta = {("why" if k == "reason" else k): v for k, v in meta.items()}
        _fields(norm_meta, ("owner", "why"))
        esc_spec[fname] = {"owner": _label(norm_meta["owner"]), "why": _label(norm_meta["why"])}

    unsettled = req["unsettled"]
    if not isinstance(unsettled, list) or len(unsettled) > 64:
        raise ValueError("expected at most 64 declared unsettled stubs")

    clean_contracts = {}
    for cname, src in sorted(contracts.items()):
        _label(cname)
        if not isinstance(src, str) or not src.strip() or len(src) > 256_000:
            raise ValueError(f"invalid .ac source for {cname}")
        split_doms = ac.parse_domains(src)
        if len(split_doms) == 1:
            if len(src) > 64_000:
                raise ValueError(f"invalid .ac source for {cname}")
            if cname in clean_contracts:
                raise ValueError(f"duplicate split contract key {cname!r}")
            clean_contracts[cname] = src
        else:
            for dname, dsrc in split_doms.items():
                if len(dsrc) > 64_000:
                    raise ValueError(f"invalid .ac domain {dname!r} in {cname}")
                key = f"{cname}::{dname}"
                if key in clean_contracts:
                    raise ValueError(f"duplicate split contract key {key!r}")
                clean_contracts[key] = dsrc
    if not 1 <= len(clean_contracts) <= 32:
        raise ValueError("expected 1 to 32 total domains across contracts")

    scope = _digest({
        "experiment": "glue-traps-v1",
        "family": family,
        "revision": revision,
        "contracts": clean_contracts,
        "escalation_outputs": esc_spec,
        "unsettled": unsettled,
        "admin_owner": admin_owner,
    })

    entries = []
    verified_records = 0
    empty_space_traps = 0
    contradiction_guards = 0
    named_escalations = 0
    degenerate_checklist_domains = []

    for cname, src in clean_contracts.items():
        dom, laws = ac.parse(src)
        prog = ac.compile_release(laws)
        _, rows = ac.combine(laws)
        verified_records += len(rows)
        probes = ac.probe_empty_space(prog, laws, limit=probe_limit)

        if _is_degenerate_1d_string_checklist(laws):
            degenerate_checklist_domains.append(dom)
            entries.append({
                "trap_id": f"{dom}::degenerate_checklist_ac",
                "category": "degenerate_checklist_ac",
                "banner": "RED_CALL_ADMIN" if reject_degenerate else "AMBER_AC_QUALITY",
                "contract": cname,
                "domain": dom,
                "owner": admin_owner,
                "trigger": {"condition": "single_axis_string_enum_checklist"},
                "why": (
                    f"Domain {dom} varies at most one string-enum axis across all laws "
                    "(zero multi-dimensional Cartesian interaction coverage)."
                ),
                "exit_condition": (
                    "Refactor into multi-dimensional closed Boolean ([false, true]) or relational axes "
                    "so interaction cells are explicitly verified."
                ),
                "diagnostic_fields": list(_DIAGNOSTIC_FIELDS),
            })

        # 1. Empty-space probes -> RED_CALL_ADMIN unsettled_ac_stub
        for idx, pr in enumerate(probes, 1):
            empty_space_traps += 1
            entries.append({
                "trap_id": f"{dom}::empty_space_{idx}",
                "category": "unsettled_ac_stub",
                "banner": "RED_CALL_ADMIN",
                "contract": cname,
                "domain": dom,
                "owner": admin_owner,
                "trigger": _serial_inputs(pr.get("inputs", {})),
                "why": f"Unverified empty-space input ({pr.get('kind', 'probe')}) not pinned by a declared AC law.",
                "exit_condition": f"Add a verified law covering this input in {cname} or explicitly approve a Call-Admin trap.",
                "diagnostic_fields": list(_DIAGNOSTIC_FIELDS),
            })

        # 2. Mandatory fail-closed contradiction/out-of-domain guard -> RED_CALL_ADMIN
        contradiction_guards += 1
        entries.append({
            "trap_id": f"{dom}::contradiction_guard",
            "category": "contradiction_guard",
            "banner": "RED_CALL_ADMIN",
            "contract": cname,
            "domain": dom,
            "owner": admin_owner,
            "trigger": {"condition": "out_of_domain_or_contradictory_runtime_state"},
            "why": f"Fail-closed runtime guard if {dom} receives contradictory, corrupted, or unverified inputs.",
            "exit_condition": "Permanent defensive guard; any live fire dumps state graph as a new AC counterexample.",
            "diagnostic_fields": list(_DIAGNOSTIC_FIELDS),
        })

        # 3. Verified intentional human workflows -> AMBER_HUMAN_WORKFLOW
        for out_field, meta in sorted(esc_spec.items()):
            matched = [_serial_inputs(x) for x, y in rows if y.get(out_field) is True]
            if matched:
                named_escalations += 1
                entries.append({
                    "trap_id": f"{dom}::{out_field}",
                    "category": "named_operational_escalation",
                    "banner": "AMBER_HUMAN_WORKFLOW",
                    "contract": cname,
                    "domain": dom,
                    "owner": meta["owner"],
                    "trigger": {
                        "output_field": out_field,
                        "matching_verified_rows": len(matched),
                        "sample_inputs": matched[:4],
                    },
                    "why": meta["why"],
                    "exit_condition": "Intentional human operational workflow settled in AC; preserve UI state and audit trail.",
                    "diagnostic_fields": list(_DIAGNOSTIC_FIELDS),
                })

    # 4. Explicitly declared open AC decisions -> RED_CALL_ADMIN unsettled_ac_stub
    declared_open_traps = 0
    for item in unsettled:
        _fields(item, ("id", "domain", "trigger", "owner", "exit_condition"))
        tid = _label(item["id"])
        declared_open_traps += 1
        entries.append({
            "trap_id": f"{_label(item['domain'])}::{tid}",
            "category": "unsettled_ac_stub",
            "banner": "RED_CALL_ADMIN",
            "contract": None,
            "domain": _label(item["domain"]),
            "owner": _label(item["owner"]),
            "trigger": {"open_decision": _label(item["trigger"])},
            "why": f"Unsettled AC decision {tid}; generated code must halt cleanly to Call Admin rather than guess.",
            "exit_condition": _label(item["exit_condition"]),
            "diagnostic_fields": list(_DIAGNOSTIC_FIELDS),
        })

    unsettled_total = empty_space_traps + declared_open_traps
    degenerate_blocked = bool(reject_degenerate and degenerate_checklist_domains)
    return {
        "family": family,
        "revision": revision,
        "scope": scope,
        "summary": {
            "domains": len(clean_contracts),
            "verified_records": verified_records,
            "total_traps": len(entries),
            "unsettled_ac_stubs": unsettled_total,
            "empty_space_traps": empty_space_traps,
            "declared_open_traps": declared_open_traps,
            "contradiction_guards": contradiction_guards,
            "named_escalations": named_escalations,
            "degenerate_checklist_warnings": len(degenerate_checklist_domains),
            "degenerate_checklist_domains": degenerate_checklist_domains,
            "release_ready_for_codegen": (unsettled_total == 0) and not degenerate_blocked,
        },
        "traps": entries,
    }
