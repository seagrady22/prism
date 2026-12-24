"""AC -> Automated Test Suite, RED_CALL_ADMIN Fallback Guard & Requirements Scaffold Generator.

Turns a Prism `.ac` + `glue.traps()` specification directly into three zero-dependency artifacts:
  1. `guard_py`: Standalone runtime evaluator + `CallAdminHalt` red-banner HTML & Mermaid call-stack graph dumper.
  2. `tests_py`: Executable `pytest` suite covering every verified row, contradiction guard, amber escalation,
     and strict-xfail unsettled AC stub.
  3. `requirements_md`: AC -> Requirements & Jump-Branch Map with Mermaid flowchart lighting up every halt path.
"""
from __future__ import annotations

import json
import re
from typing import Any

from .cap import traps
from .planner import _label

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _safe_module_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(name or "").strip())
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"ac_{cleaned}"
    return cleaned if _IDENT_RE.match(cleaned) else "ac_guard"


def _serial_map(row: dict) -> dict:
    from prism import ac

    out = {}
    for k in sorted(row):
        v = row[k]
        out[k] = v if type(v) in (bool, int, str, type(None)) else ac.serial(v)
    return out


def _build_requirements_md(reg: dict, domain_meta: dict[str, dict], admin_name: str, admin_phone: str) -> str:
    s = reg["summary"]
    lines = [
        f"# AC -> Requirements & Jump-Branch Map: `{reg['family']}` (`{reg['revision']}`)",
        "",
        f"- **Scope Digest:** `{reg['scope']}`",
        f"- **Domains:** `{s['domains']}` | **Verified Records:** `{s['verified_records']}`",
        f"- **Release Ready for Codegen:** `{s['release_ready_for_codegen']}`",
        f"- **Admin Escalation Contact:** `{admin_name}` (`{admin_phone}`)",
        f"- **Lit Jump Branches:** `{s['total_traps']}` total "
        f"(`{s['unsettled_ac_stubs']}` unsettled stubs, `{s['contradiction_guards']}` contradiction guards, "
        f"`{s['named_escalations']}` named operational escalations)",
        "",
        "## Jump-Branch Flowchart",
        "",
        "```mermaid",
        "flowchart TD",
        f'    START["Request Entry ({reg["family"]})"]',
    ]
    for idx, (dom, meta) in enumerate(sorted(domain_meta.items()), 1):
        dnode = f"D{idx}"
        lines.append(f'    START --> {dnode}["Domain: {dom} ({meta["verified_rows"]} verified rows)"]')
        lines.append(f'    {dnode} -->|verified| OK{idx}["Proceed ({len(meta["output_fields"])} outputs)"]')
        lines.append(f'    {dnode} -->|out-of-domain / NaN| RED_CG{idx}["RED_CALL_ADMIN: {dom}::contradiction_guard ({admin_phone})"]')
        for t_idx, tr in enumerate(meta["traps"], 1):
            cat = tr["category"]
            if cat == "contradiction_guard":
                continue
            tid = tr["trap_id"]
            if cat == "unsettled_ac_stub":
                lines.append(f'    {dnode} -->|unsettled| RED_U{idx}_{t_idx}["RED_CALL_ADMIN: {tid} ({tr["owner"]})"]')
            elif cat == "named_operational_escalation":
                lines.append(f'    {dnode} -->|workflow| AMB{idx}_{t_idx}["AMBER_HUMAN_WORKFLOW: {tid} ({tr["owner"]})"]')

    # Declared open stubs targeting domains not yet in contracts
    orphan_stubs = [t for t in reg["traps"] if t["category"] == "unsettled_ac_stub" and t["domain"] not in domain_meta]
    for o_idx, tr in enumerate(orphan_stubs, 1):
        lines.append(f'    START -->|open stub| ORPH{o_idx}["RED_CALL_ADMIN: {tr["trap_id"]} ({tr["owner"]})"]')

    lines.extend([
        "```",
        "",
        "## Lit Jump Branches & Exit Conditions",
        "",
        "| Trap ID | Banner | Category | Owner | Trigger | Exit Condition |",
        "|---|---|---|---|---|---|",
    ])
    for tr in reg["traps"]:
        trig = json.dumps(tr["trigger"], sort_keys=True).replace("|", "\\|")
        ex = str(tr["exit_condition"]).replace("|", "\\|")
        lines.append(f"| `{tr['trap_id']}` | **{tr['banner']}** | `{tr['category']}` | `{tr['owner']}` | `{trig}` | {ex} |")
    lines.append("")
    return "\n".join(lines)


def _build_guard_py(
    reg: dict,
    verified_tables: dict[str, dict],
    escalation_outputs: dict[str, dict],
    admin_name: str,
    admin_phone: str,
) -> str:
    payload_blob = json.dumps(
        {
            "family": reg["family"],
            "revision": reg["revision"],
            "scope": reg["scope"],
            "admin_contact": {"name": admin_name, "phone": admin_phone},
            "summary": reg["summary"],
            "traps": reg["traps"],
            "verified_tables": verified_tables,
            "escalation_outputs": escalation_outputs,
        },
        indent=2,
        sort_keys=True,
    )
    return f'''"""Auto-generated Prism 21z2 (0.21.0b11) AC Guard & RED_CALL_ADMIN Call-Stack Fallback Module.

Family: {reg["family"]} | Revision: {reg["revision"]} | Scope: {reg["scope"]}
Zero third-party dependencies. Fail-closed on out-of-domain, NaN, contradictory, or unsettled states.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import html
import json
import math
import re
import traceback
from typing import Any

SPEC = json.loads({payload_blob!r})

CALL_ADMIN_CONTACT = SPEC["admin_contact"]
TRAP_REGISTRY = SPEC["traps"]
VERIFIED_TABLES = SPEC["verified_tables"]
ESCALATION_OUTPUTS = SPEC["escalation_outputs"]


@dataclass(frozen=True)
class CallAdminHalt:
    banner: str
    trap_id: str
    category: str
    domain: str
    owner: str
    admin_name: str
    admin_phone: str
    why: str
    exit_condition: str
    inputs: dict[str, Any]
    user_summary: str
    call_stack: list[dict[str, Any]]
    call_stack_graph_mermaid: str
    context: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical_key(inputs: dict[str, Any], expected_fields: list[str]) -> tuple[str | None, str | None]:
    if not isinstance(inputs, dict):
        return None, "inputs must be a dict"
    missing = [k for k in expected_fields if k not in inputs]
    extra = [k for k in inputs if k not in expected_fields]
    if missing or extra:
        return None, f"input schema mismatch (missing={{missing}}, extra={{extra}})"
    clean: dict[str, Any] = {{}}
    for k in sorted(expected_fields):
        v = inputs[k]
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None, f"non-finite float for field {{k!r}}: {{v!r}}"
        if type(v) not in (bool, int, float, str, type(None)):
            return None, f"unsupported input type for field {{k!r}}: {{type(v).__name__}}"
        clean[k] = v
    return json.dumps(clean, sort_keys=True, separators=(",", ":")), None


def _capture_stack(call_stack: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if call_stack is not None:
        return list(call_stack)
    frames = traceback.extract_stack()[:-2]
    return [
        {{"file": f.filename, "line": f.lineno, "function": f.name}}
        for f in frames[-8:]
    ]


def _mermaid_stack_graph(
    frames: list[dict[str, Any]],
    domain: str,
    inputs: dict[str, Any],
    trap_id: str,
    banner: str,
    owner: str,
    admin_phone: str,
) -> str:
    lines = ["flowchart TD"]
    prev = None
    for idx, fr in enumerate(frames, 1):
        nid = f"F{{idx}}"
        fn = str(fr.get("function", "?")).replace('"', "'")
        ln = fr.get("line", "?")
        lines.append(f'    {{nid}}["Frame {{idx}}: {{fn}} (L{{ln}})"]')
        if prev is not None:
            lines.append(f"    {{prev}} --> {{nid}}")
        prev = nid
    inp_short = json.dumps(inputs, sort_keys=True, default=str).replace('"', "'")
    if len(inp_short) > 120:
        inp_short = inp_short[:117] + "..."
    lines.append(f'    DOM["AC Domain: {{domain}} | {{inp_short}}"]')
    if prev is not None:
        lines.append(f"    {{prev}} --> DOM")
    lines.append(f'    HALT["{{banner}}: {{trap_id}} | Owner: {{owner}} | {{admin_phone}}"]')
    lines.append("    DOM --> HALT")
    return "\\n".join(lines)


def _make_halt(
    *,
    banner: str,
    trap_id: str,
    category: str,
    domain: str,
    owner: str,
    why: str,
    exit_condition: str,
    inputs: dict[str, Any],
    call_stack: list[dict[str, Any]] | None,
    context: dict[str, Any] | None,
) -> CallAdminHalt:
    frames = _capture_stack(call_stack)
    safe_inputs = {{k: (repr(v) if isinstance(v, float) and (math.isnan(v) or math.isinf(v)) else v) for k, v in (inputs.items() if isinstance(inputs, dict) else [])}}
    graph = _mermaid_stack_graph(
        frames, domain, safe_inputs, trap_id, banner, owner, CALL_ADMIN_CONTACT["phone"]
    )
    summary = (
        f"Cannot proceed in {{domain}} ({{trap_id}}): {{why}} "
        f"Contact {{CALL_ADMIN_CONTACT['name']}} at {{CALL_ADMIN_CONTACT['phone']}} (owner: {{owner}})."
    )
    return CallAdminHalt(
        banner=banner,
        trap_id=trap_id,
        category=category,
        domain=domain,
        owner=owner,
        admin_name=CALL_ADMIN_CONTACT["name"],
        admin_phone=CALL_ADMIN_CONTACT["phone"],
        why=why,
        exit_condition=exit_condition,
        inputs=safe_inputs,
        user_summary=summary,
        call_stack=frames,
        call_stack_graph_mermaid=graph,
        context=dict(context or {{}}),
    )


def evaluate_or_halt(
    domain: str,
    inputs: dict[str, Any],
    *,
    call_stack: list[dict[str, Any]] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate verified AC domain inputs or fail closed with a CallAdminHalt diagnostic bundle."""
    if domain not in VERIFIED_TABLES:
        halt = _make_halt(
            banner="RED_CALL_ADMIN",
            trap_id=f"{{domain}}::unknown_domain",
            category="contradiction_guard",
            domain=str(domain),
            owner=CALL_ADMIN_CONTACT["name"],
            why=f"Unknown AC domain {{domain!r}}; valid domains: {{sorted(VERIFIED_TABLES)}}.",
            exit_condition="Register domain in AC contract before deploying.",
            inputs=inputs if isinstance(inputs, dict) else {{"raw": repr(inputs)}},
            call_stack=call_stack,
            context=context,
        )
        return {{"ok": False, "banner": halt.banner, "outputs": None, "halt": halt}}

    meta = VERIFIED_TABLES[domain]
    key, err = _canonical_key(inputs, meta["input_fields"])
    if err is not None:
        halt = _make_halt(
            banner="RED_CALL_ADMIN",
            trap_id=f"{{domain}}::contradiction_guard",
            category="contradiction_guard",
            domain=domain,
            owner=meta["admin_owner"],
            why=f"Out-of-domain or corrupted runtime input: {{err}}.",
            exit_condition="Capture diagnostic state graph and add covering AC law or input validation.",
            inputs=inputs if isinstance(inputs, dict) else {{"raw": repr(inputs)}},
            call_stack=call_stack,
            context=context,
        )
        return {{"ok": False, "banner": halt.banner, "outputs": None, "halt": halt}}

    row_out = meta["rows"].get(key)
    if row_out is None:
        # Unverified empty-space input!
        matching_stub = next(
            (t for t in TRAP_REGISTRY if t["domain"] == domain and t["category"] == "unsettled_ac_stub"),
            None,
        )
        trap_id = matching_stub["trap_id"] if matching_stub else f"{{domain}}::empty_space_unverified"
        halt = _make_halt(
            banner="RED_CALL_ADMIN",
            trap_id=trap_id,
            category="unsettled_ac_stub",
            domain=domain,
            owner=meta["admin_owner"],
            why=f"Input combination {{key}} falls in unverified AC empty space.",
            exit_condition=f"Add a verified law in {{domain}} covering {{key}}.",
            inputs=inputs,
            call_stack=call_stack,
            context=context,
        )
        return {{"ok": False, "banner": halt.banner, "outputs": None, "halt": halt}}

    outputs = dict(row_out)
    # Check named operational human escalations (AMBER_HUMAN_WORKFLOW)
    for out_field, esc_meta in sorted(ESCALATION_OUTPUTS.items()):
        if outputs.get(out_field) is True:
            halt = _make_halt(
                banner="AMBER_HUMAN_WORKFLOW",
                trap_id=f"{{domain}}::{{out_field}}",
                category="named_operational_escalation",
                domain=domain,
                owner=esc_meta["owner"],
                why=esc_meta["why"],
                exit_condition="Intentional human operational workflow; preserve UI state and audit trail.",
                inputs=inputs,
                call_stack=call_stack,
                context=context,
            )
            return {{"ok": True, "banner": "AMBER_HUMAN_WORKFLOW", "outputs": outputs, "halt": halt}}

    return {{"ok": True, "banner": None, "outputs": outputs, "halt": None}}


def render_red_banner_html(halt: CallAdminHalt) -> str:
    """Render an embeddable HTML red/amber Call-Admin banner with call-stack graph & state dump."""
    is_red = halt.banner == "RED_CALL_ADMIN"
    bg = "#7f1d1d" if is_red else "#78350f"
    border = "#ef4444" if is_red else "#f59e0b"
    title = "CALL ADMIN — UNABLE TO PROCEED" if is_red else "HUMAN WORKFLOW ESCALATION"
    phone_esc = html.escape(halt.admin_phone)
    tel_href = html.escape(re.sub(r"[^0-9+]", "", halt.admin_phone) or halt.admin_phone)
    return (
        f'<div class="prism-ac-banner" data-banner="{{html.escape(halt.banner)}}" '
        f'style="background:{{bg}};color:#fff;border:2px solid {{border}};border-radius:10px;padding:16px 20px;font-family:system-ui,sans-serif;">'
        f'<div style="font-weight:800;font-size:1.05rem;letter-spacing:0.03em;">{{title}}</div>'
        f'<p style="margin:8px 0;">{{html.escape(halt.user_summary)}}</p>'
        f'<p style="margin:6px 0;"><strong>Admin Contact:</strong> {{html.escape(halt.admin_name)}} — '
        f'<a href="tel:{{tel_href}}" style="color:#fde68a;font-weight:700;">{{phone_esc}}</a> '
        f'| <strong>Trap:</strong> <code>{{html.escape(halt.trap_id)}}</code></p>'
        f'<details style="margin-top:10px;background:rgba(0,0,0,0.28);padding:10px;border-radius:6px;">'
        f'<summary style="cursor:pointer;font-weight:600;">Diagnostic Call-Stack Graph &amp; State Dump</summary>'
        f'<pre style="white-space:pre-wrap;font-size:0.82rem;margin:8px 0;">{{html.escape(halt.call_stack_graph_mermaid)}}</pre>'
        f'<pre style="white-space:pre-wrap;font-size:0.8rem;margin:8px 0;">{{html.escape(json.dumps(halt.as_dict(), indent=2, sort_keys=True, default=str))}}</pre>'
        f'</details></div>'
    )
'''


def _build_tests_py(
    reg: dict,
    verified_tables: dict[str, dict],
    module_name: str,
) -> str:
    verified_cases = []
    for dom, meta in sorted(verified_tables.items()):
        for key_str, expected_out in sorted(meta["rows"].items()):
            verified_cases.append((dom, json.loads(key_str), expected_out))

    amber_cases = [
        t for t in reg["traps"] if t["category"] == "named_operational_escalation"
    ]
    unsettled_cases = [
        t for t in reg["traps"] if t["category"] == "unsettled_ac_stub"
    ]

    lines = [
        f'"""Auto-generated Prism 21z2 (0.21.0b11) pytest suite for `{reg["family"]}` (`{reg["revision"]}`)."""',
        "from __future__ import annotations",
        "",
        "import pytest",
        f"import {module_name} as guard",
        "",
        f"VERIFIED_CASES = {verified_cases!r}",
        "",
        "@pytest.mark.parametrize('domain,inputs,expected', VERIFIED_CASES)",
        "def test_verified_ac_rows(domain, inputs, expected):",
        "    res = guard.evaluate_or_halt(domain, inputs)",
        "    assert res['ok'] is True",
        "    assert res['outputs'] == expected",
        "",
        "@pytest.mark.parametrize('domain', sorted(guard.VERIFIED_TABLES))",
        "def test_contradiction_guards_halt_with_red_banner(domain):",
        "    fields = guard.VERIFIED_TABLES[domain]['input_fields']",
        "    corrupted = {f: float('nan') for f in fields}",
        "    res = guard.evaluate_or_halt(domain, corrupted)",
        "    assert res['ok'] is False",
        "    assert res['banner'] == 'RED_CALL_ADMIN'",
        "    halt = res['halt']",
        "    assert halt.trap_id == f'{domain}::contradiction_guard'",
        "    assert 'flowchart TD' in halt.call_stack_graph_mermaid",
        "    banner_html = guard.render_red_banner_html(halt)",
        "    assert 'RED_CALL_ADMIN' in banner_html",
        "    assert guard.CALL_ADMIN_CONTACT['phone'] in banner_html",
        "",
        "def test_unknown_domain_halts_red():",
        "    res = guard.evaluate_or_halt('__nonexistent_domain__', {})",
        "    assert res['ok'] is False and res['banner'] == 'RED_CALL_ADMIN'",
        "",
    ]

    if amber_cases:
        lines.append(f"AMBER_CASES = {amber_cases!r}")
        lines.extend([
            "",
            "@pytest.mark.parametrize('trap', AMBER_CASES)",
            "def test_named_operational_escalations(trap):",
            "    sample = trap['trigger']['sample_inputs'][0]",
            "    res = guard.evaluate_or_halt(trap['domain'], sample)",
            "    assert res['ok'] is True",
            "    assert res['banner'] == 'AMBER_HUMAN_WORKFLOW'",
            "    assert res['halt'].owner == trap['owner']",
            "    assert 'AMBER_HUMAN_WORKFLOW' in guard.render_red_banner_html(res['halt'])",
            "",
        ])

    if unsettled_cases:
        lines.append(f"UNSETTLED_STUBS = {unsettled_cases!r}")
        lines.extend([
            "",
            "@pytest.mark.parametrize('stub', UNSETTLED_STUBS)",
            "@pytest.mark.xfail(strict=True, reason='Unsettled AC stub must be resolved before codegen release')",
            "def test_unsettled_ac_stub_blocks_release(stub):",
            "    # If empty-space probe exists for a compiled domain, verify runtime halts RED_CALL_ADMIN.",
            "    if stub['domain'] in guard.VERIFIED_TABLES and 'open_decision' not in stub['trigger']:",
            "        res = guard.evaluate_or_halt(stub['domain'], stub['trigger'])",
            "        assert res['ok'] is False and res['banner'] == 'RED_CALL_ADMIN'",
            "    assert False, f\"Unsettled AC stub {stub['trap_id']} (owner={stub['owner']}): {stub['exit_condition']}\"",
            "",
        ])

    return "\n".join(lines)


def scaffold(
    traps_request: dict[str, Any],
    *,
    admin_name: str = "Admin",
    admin_phone: str = "CALL-ADMIN",
    module_name: str = "ac_guard",
) -> dict[str, Any]:
    """Generate standalone guard/red-banner code, executable pytest suite, and requirements map from AC."""
    from prism import ac

    reg = traps(traps_request)
    admin_name = _label(admin_name)
    admin_phone = _label(admin_phone)
    mod_name = _safe_module_name(module_name)
    admin_owner = _label(traps_request.get("admin_owner", "admin"))

    # Rebuild normalized contracts dict identically to traps()
    raw_contracts = traps_request["contracts"]
    if isinstance(raw_contracts, str):
        contracts = ac.parse_domains(raw_contracts)
    else:
        contracts = {}
        for cname, src in sorted(raw_contracts.items()):
            split_doms = ac.parse_domains(src)
            if len(split_doms) == 1:
                contracts[cname] = src
            else:
                for dname, dsrc in split_doms.items():
                    contracts[f"{cname}::{dname}"] = dsrc

    verified_tables: dict[str, dict] = {}
    domain_meta: dict[str, dict] = {}
    for cname, src in sorted(contracts.items()):
        dom, laws = ac.parse(src)
        _, rows = ac.combine(laws)
        input_fields = sorted({k for x, _ in rows for k in x})
        output_fields = sorted({k for _, y in rows for k in y})
        table_rows = {}
        for x, y in rows:
            sx = _serial_map(x)
            sy = _serial_map(y)
            k_str = json.dumps(sx, sort_keys=True, separators=(",", ":"))
            table_rows[k_str] = sy
        verified_tables[dom] = {
            "contract": cname,
            "input_fields": input_fields,
            "output_fields": output_fields,
            "admin_owner": admin_owner,
            "rows": table_rows,
        }
        domain_meta[dom] = {
            "verified_rows": len(table_rows),
            "input_fields": input_fields,
            "output_fields": output_fields,
            "traps": [t for t in reg["traps"] if t["domain"] == dom],
        }

    # Normalized escalation_outputs spec
    esc_norm = {}
    for field_name, meta in (traps_request.get("escalation_outputs") or {}).items():
        esc_norm[field_name] = {
            "owner": meta["owner"],
            "why": meta.get("why", meta.get("reason", "")),
        }

    guard_py = _build_guard_py(reg, verified_tables, esc_norm, admin_name, admin_phone)
    tests_py = _build_tests_py(reg, verified_tables, mod_name)
    requirements_md = _build_requirements_md(reg, domain_meta, admin_name, admin_phone)

    return {
        "family": reg["family"],
        "revision": reg["revision"],
        "scope": reg["scope"],
        "module_name": mod_name,
        "admin_contact": {"name": admin_name, "phone": admin_phone},
        "summary": reg["summary"],
        "files": {
            f"{mod_name}.py": guard_py,
            f"test_{mod_name}.py": tests_py,
            f"{mod_name}_requirements.md": requirements_md,
        },
        "traps": reg["traps"],
    }
