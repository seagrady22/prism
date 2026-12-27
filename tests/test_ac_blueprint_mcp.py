"""Tests for Slice 3: Cold-start `.ac` blueprint scaffolder, `prism ac init`, and Two-Tier MCP exposure."""
from __future__ import annotations

import ast
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from prism.ac import (
    BUILTIN_SCARS,
    TOPOLOGIES,
    blueprint_from_python,
    blueprint_from_topology,
    cli,
    diagnose_ac,
    record_scar,
)
from prism.ac.blueprint import (
    BLUEPRINT_SCHEMA,
    MAX_PYTHON_SOURCE_CHARS,
    _TOPOLOGY_SPEC,
    write_new_blueprint_file,
)
from prism.mcp_server import (
    AC_TOOL_DEFINITION,
    MAX_AC_INLINE_CHARS,
    TOOL_DEFINITIONS,
    PrismMCPServer,
    SecurityError,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]

GOOD_AC = """\
domain access_gate
  law policy
    for auth_ok in [false, true]
    for quota_ok in [false, true]
    expect allow = auth_ok and quota_ok
    expect decision = "deny_auth" if not auth_ok else ("deny_quota" if not quota_ok else "allow_exec")
"""

BAD_INERT_AC = """\
domain access_gate
  law policy
    for auth_ok in [false, true]
    for dead_flag in [false, true]
    expect allow = auth_ok
"""

HOLEY_AC = """\
domain sparse_gate
  law a
    for x in [true]
    for y in [false, true]
    expect out = "yes"
  law b
    for x in [false]
    for y in [false]
    expect out = "no"
"""

MULTI_AC_V1 = GOOD_AC + """
domain route_table
  law r
    for tier in ["fast", "safe"]
    for strict in [false, true]
    expect target = "fast_strict" if (tier == "fast" and strict) else ("fast_open" if tier == "fast" else ("safe_strict" if strict else "safe_open"))
"""

MULTI_AC_V2 = GOOD_AC.replace('"allow_exec"', '"grant_exec"') + """
domain extra_added
  law e
    for a in [false, true]
    for b in [false, true]
    expect ok = (a == b)
    expect label = "both" if (a and b) else ("a" if a else ("b" if b else "none"))
"""

SAMPLE_PY_GUARD = '''\
def authorize_request(user_token, rate_ok, payload_valid, strict_mode=False):
    """Multi-branch guard function for AST extraction tests."""
    if user_token is None:
        return "deny_token"
    if not rate_ok:
        return "deny_rate"
    if not payload_valid and strict_mode:
        return "deny_payload"
    if rate_ok and payload_valid:
        return "allow"
    return "review"


class Router:
    def dispatch(self, mode, strict):
        if mode == "fast" and strict:
            return "fast_strict"
        elif mode in ("safe", "audit"):
            return "checked"
        elif mode == 'a"b':
            return "quoted"
        return "fallback"

    def _helper(self):
        return True


class AltRouter:
    def dispatch(self, x):
        return x
'''


def _tool_payload(rpc_resp: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    assert "result" in rpc_resp, f"Expected result, got {rpc_resp!r}"
    res = rpc_resp["result"]
    content = res["content"]
    assert isinstance(content, list) and len(content) == 1
    assert content[0]["type"] == "text"
    return json.loads(content[0]["text"]), bool(res.get("isError", False))


# ---------------------------------------------------------------------------
# 1. Topology Blueprint Scaffolder (All 7 Topologies + Aliases + Validation)
# ---------------------------------------------------------------------------

def test_all_topologies_and_aliases_pass_doctor_with_zero_fail_and_zero_warn():
    assert TOPOLOGIES == (
        "equivalence",
        "conservation",
        "state_machine",
        "precedence",
        "boundary",
        "paradox",
        "classification",
    )
    for key in sorted(_TOPOLOGY_SPEC):
        rep = blueprint_from_topology(key)
        assert rep["schema"] == BLUEPRINT_SCHEMA
        assert rep["source_kind"] == "topology"
        assert rep["doctor"]["verdict"] == "PASS", f"{key} produced {rep['doctor']}"
        assert rep["doctor"]["fail_count"] == 0
        assert rep["doctor"]["warn_count"] == 0
        # Re-run independent diagnose_ac on emitted ac_text
        diag = diagnose_ac(rep["ac_text"])
        assert diag["verdict"] == "PASS"
        assert diag["summary"]["fail_count"] == 0
        assert diag["summary"]["warn_count"] == 0
        assert "# Pre-flight hindsight rules:" in rep["ac_text"]
        assert len(rep["advice"]["scars"]) >= 1

    # Conservation topology discovers a real affine conservation invariant with 0 holes!
    cons = blueprint_from_topology("conservation")
    cons_diag = diagnose_ac(cons["ac_text"])
    invs = cons_diag["domains"]["contract_check"]["invariants"]
    assert any(inv["kind"] == "affine_conservation" for inv in invs)

    # Knowledge contract models Basque Vol. 042 compact dual-output multi-domain grid
    kc = blueprint_from_topology("knowledge_contract", domain="basque_audit")
    assert kc["doctor"]["domains"] == 2
    assert kc["doctor"]["verdict"] == "PASS"
    assert "empirical_" in kc["ac_text"] and "counterfactual_" in kc["ac_text"] and "textual_" in kc["ac_text"]


def test_blueprint_custom_axes_ledger_injection_and_strict_validation(tmp_path):
    # Custom 2-axis colliding prefixes, 5 max-length axes, and output-name collisions ALL pass cleanly
    for topo in TOPOLOGIES:
        r2 = blueprint_from_topology(
            topo,
            domain="custom_two",
            axes=("very_long_shared_prefix_alpha", "very_long_shared_prefix_beta"),
        )
        assert r2["doctor"]["verdict"] == "PASS"
        r5 = blueprint_from_topology(
            topo,
            domain="custom_five",
            axes=("a" * 60, "b" * 60, "c" * 60, "d" * 60, "e" * 60),
        )
        assert r5["doctor"]["verdict"] == "PASS"

    r_col = blueprint_from_topology("equivalence", domain="col_check", axes=("outcome", "paths_agree"))
    assert r_col["doctor"]["verdict"] == "PASS"
    assert diagnose_ac(r_col["ac_text"])["verdict"] == "PASS"

    # Custom ledger scar surfaces inside blueprint header comments
    ledger = tmp_path / "team.jsonl"
    rec = record_scar(
        before_text=BAD_INERT_AC,
        after_text=GOOD_AC,
        scar_id="custom_team_blueprint_scar",
        topology="bool_cube",
        title="Custom team inert guard",
        preflight_rule="Verify every access flag flips the authorization decision.",
        ledger_path=ledger,
    )
    assert rec["recorded"] is True
    bp = blueprint_from_topology("equivalence", domain="auth_gate", ledger_path=ledger)
    assert "custom_team_blueprint_scar" in bp["ac_text"]
    assert bp["doctor"]["verdict"] == "PASS"

    # Strict validation rejects bad domains, reserved words, true_/false_ prefixes, _or_/_and_, bad axis counts
    with pytest.raises(ValueError, match="unknown topology"):
        blueprint_from_topology("not_a_topology")
    for bad_dom in ("BadUpper", "123num", "true", "class", "bad-dash", ""):
        with pytest.raises(ValueError):
            blueprint_from_topology("equivalence", domain=bad_dom)
    for bad_axes in (
        ["only_one"],
        ["a", "b", "c", "d", "e", "f"],
        ["a", "a"],
        ["true_flag", "other"],
        ["false_flag", "other"],
        ["a_or_b", "other"],
        ["a_and_b", "other"],
        ["for", "other"],
        ["null", "other"],
        ["BadCase", "other"],
    ):
        with pytest.raises(ValueError):
            blueprint_from_topology("equivalence", axes=bad_axes)
    with pytest.raises(ValueError, match="sequence"):
        blueprint_from_topology("equivalence", axes="a,b")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Python AST Blueprint Extractor (`blueprint_from_python`)
# ---------------------------------------------------------------------------

def test_blueprint_from_python_extracts_guards_methods_enums_and_fails_closed():
    # Multi-branch guard function collapses `not rate_ok` + `rate_ok` & `user_token is None`
    rep = blueprint_from_python(SAMPLE_PY_GUARD)
    assert rep["schema"] == BLUEPRINT_SCHEMA
    assert rep["source_kind"] == "python"
    assert rep["symbol"] == "authorize_request"
    assert rep["domain"] == "authorize_request"
    assert rep["doctor"]["verdict"] == "PASS"
    assert "has_user_token" in rep["extracted_axes"]
    assert "rate_ok" in rep["extracted_axes"]
    assert "payload_valid" in rep["extracted_axes"]
    assert rep["extracted_axes"].count("rate_ok") == 1
    assert diagnose_ac(rep["ac_text"])["verdict"] == "PASS"

    # Qualified Class.method extracts string enums safely (including embedded quotes)
    rep_m = blueprint_from_python(SAMPLE_PY_GUARD, symbol="Router.dispatch", domain="router_policy")
    assert rep_m["symbol"] == "Router.dispatch"
    assert rep_m["domain"] == "router_policy"
    assert rep_m["topology"] == "classification"
    assert rep_m["doctor"]["verdict"] == "PASS"
    assert diagnose_ac(rep_m["ac_text"])["verdict"] == "PASS"

    # Ambiguous bare method name across two classes fails closed naming candidates
    with pytest.raises(ValueError, match="ambiguous symbol"):
        blueprint_from_python(SAMPLE_PY_GUARD, symbol="dispatch")

    # Missing symbol fails closed
    with pytest.raises(ValueError, match="not found"):
        blueprint_from_python(SAMPLE_PY_GUARD, symbol="does_not_exist")

    # 0-arg / 1-arg functions pad cleanly to 2 orthogonal axes and still pass doctor
    rep_zero = blueprint_from_python("def ping():\n    return True\n")
    assert rep_zero["doctor"]["verdict"] == "PASS"
    assert len(rep_zero["axes"]) == 2 and len(rep_zero["padded_axes"]) == 2

    # Nested closure locals must NOT leak into outer function axes
    closure_src = (
        "def outer(flag_a, flag_b):\n"
        "    def inner(secret_inner):\n"
        "        if secret_inner:\n"
        "            return 1\n"
        "    if flag_a and flag_b:\n"
        "        return 2\n"
        "    return 0\n"
    )
    rep_cl = blueprint_from_python(closure_src, symbol="outer")
    assert "secret_inner" not in rep_cl["extracted_axes"]
    assert rep_cl["doctor"]["verdict"] == "PASS"

    # Fail-closed on syntax error, no functions, NUL bytes, oversized source
    with pytest.raises(ValueError, match="cannot parse Python"):
        blueprint_from_python("def broken(:\n  pass\n")
    with pytest.raises(ValueError, match="no Python function"):
        blueprint_from_python("X = 42\n")
    with pytest.raises(ValueError, match="NUL"):
        blueprint_from_python("def f():\x00 pass\n")
    with pytest.raises(ValueError, match="cap"):
        blueprint_from_python("def f():\n    return 1\n" + (" " * MAX_PYTHON_SOURCE_CHARS))


# ---------------------------------------------------------------------------
# 3. CLI `prism ac init` + Exclusive Symlink-Safe `--output`
# ---------------------------------------------------------------------------

def test_cli_init_stdout_json_and_exclusive_output_guards(tmp_path, capsys):
    # --topology to stdout produces valid .ac passing doctor --strict
    assert cli.main(["init", "--topology", "precedence", "--domain", "api_gate"]) == 0
    out_ac = capsys.readouterr().out
    assert "domain api_gate" in out_ac
    assert diagnose_ac(out_ac)["verdict"] == "PASS"

    # --from-python + --symbol + --json
    py_file = tmp_path / "router.py"
    py_file.write_text(SAMPLE_PY_GUARD, encoding="utf-8")
    assert cli.main(["init", "--from-python", str(py_file), "--symbol", "Router.dispatch", "--json"]) == 0
    js = json.loads(capsys.readouterr().out)
    assert js["symbol"] == "Router.dispatch"
    assert js["doctor"]["verdict"] == "PASS"

    # Invalid flag combos fail closed
    assert cli.main(["init", "--topology", "equivalence", "--symbol", "foo"]) == 1
    assert "--symbol requires --from-python" in capsys.readouterr().err
    assert cli.main(["init", "--from-python", str(py_file), "--axes", "a,b"]) == 1
    assert "--axes requires --topology" in capsys.readouterr().err

    # --output creates brand-new file exclusively and passes doctor --strict
    dest = tmp_path / "new_contract.ac"
    assert cli.main(["init", "--topology", "knowledge_contract", "--domain", "vol_test", "--output", str(dest)]) == 0
    assert "PRISM AC INIT | wrote" in capsys.readouterr().out
    assert dest.exists()
    assert cli.main(["doctor", str(dest), "--strict"]) == 0
    capsys.readouterr()

    # Refuses to overwrite existing file (content untouched)
    orig_bytes = dest.read_bytes()
    assert cli.main(["init", "--topology", "equivalence", "--output", str(dest)]) == 1
    assert "refusing to overwrite" in capsys.readouterr().err
    assert dest.read_bytes() == orig_bytes

    # Refuses dangling symlink target AND symlink parent directory
    dangling = tmp_path / "dangling.ac"
    dangling.symlink_to(tmp_path / "never_create.ac")
    assert cli.main(["init", "--topology", "equivalence", "--output", str(dangling)]) == 1
    assert "refusing to overwrite" in capsys.readouterr().err
    assert not (tmp_path / "never_create.ac").exists()

    real_sub = tmp_path / "real_sub"
    real_sub.mkdir()
    link_sub = tmp_path / "link_sub"
    link_sub.symlink_to(real_sub)
    with pytest.raises(ValueError, match="parent directory must not be a symlink"):
        write_new_blueprint_file(link_sub / "out.ac", GOOD_AC)

    # ASCII-strict stdout fallback works cleanly on init with non-ASCII ledger rule
    u_ledger = tmp_path / "u_init.jsonl"
    record_scar(
        before_text=BAD_INERT_AC,
        after_text=GOOD_AC,
        scar_id="cafe_init_scar",
        topology="bool_cube",
        title="Café check",
        preflight_rule="Keep Café labels clean in blueprints.",
        ledger_path=u_ledger,
    )
    raw_buf = io.BytesIO()
    ascii_out = io.TextIOWrapper(raw_buf, encoding="ascii", errors="strict")
    orig_stdout = cli.sys.stdout
    try:
        cli.sys.stdout = ascii_out
        rc = cli.main(["init", "--topology", "equivalence", "--ledger", str(u_ledger)])
    finally:
        cli.sys.stdout = orig_stdout
    ascii_out.flush()
    assert rc == 0
    assert "cafe_init_scar" in raw_buf.getvalue().decode("ascii")


# ---------------------------------------------------------------------------
# 4. Two-Tier Host MCP Exposure (CLM-02 Intact + Tier 1 + Tier 2 + Security)
# ---------------------------------------------------------------------------

def test_mcp_default_clm02_budget_intact_and_tier1_spectrum_audit_ac(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    good_f = ws / "good.ac"
    bad_f = ws / "bad.ac"
    env_f = ws / ".env"
    good_f.write_text(GOOD_AC, encoding="utf-8")
    bad_f.write_text(BAD_INERT_AC, encoding="utf-8")
    env_f.write_text("SECRET=1\n", encoding="utf-8")
    outside_f = tmp_path / "outside.ac"
    outside_f.write_text(GOOD_AC, encoding="utf-8")

    # Default server preserves exact 7-tool CLM-02 budget (< 1,000 tokens)
    srv = PrismMCPServer(allowed_roots=[str(ws)], env={})
    assert srv.enable_ac_tool is False
    list_resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert list_resp is not None
    raw_list = json.dumps(list_resp, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_list) / 4.0 < 1000.0
    assert len(TOOL_DEFINITIONS) == 7
    assert [t["name"] for t in list_resp["result"]["tools"]] == [
        "prism_skeleton",
        "prism_hydrate",
        "prism_session",
        "prism_spectrum",
        "prism_packet",
        "prism_log",
        "prism_binary",
    ]

    # prism_ac is NOT callable when enable_ac_tool is False
    denied_resp = srv.handle_message({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "prism_ac", "arguments": {"op": "advise"}},
    })
    assert denied_resp is not None
    denied_data, is_err = _tool_payload(denied_resp)
    assert is_err is True and "Unknown tool" in denied_data["error"]

    # Tier 1: prism_spectrum(audit="ac") works on default 7-tool server!
    spec_resp = srv.handle_message({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
            "name": "prism_spectrum",
            "arguments": {"paths": ["good.ac", "bad.ac"], "audit": "ac"},
        },
    })
    assert spec_resp is not None
    spec_data, spec_err = _tool_payload(spec_resp)
    assert spec_err is False and spec_data["ok"] is True
    audit = spec_data["audit"]
    assert audit["mode"] == "ac"
    assert audit["scanned"] == 2
    assert audit["pass_count"] == 1
    assert audit["warn_count"] == 1
    assert audit["fail_count"] == 0
    bad_entry = next(f for f in audit["files"] if f["path"].endswith("bad.ac"))
    assert "INERT_AXIS" in bad_entry["active_codes"]
    assert "PRISM AC HINDSIGHT" in bad_entry["advice_card"]

    # Tier 1 enforces root confinement & deny-list
    for evil_path in ("../outside.ac", ".env"):
        ev_resp = srv.handle_message({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "prism_spectrum", "arguments": {"paths": [evil_path], "audit": "ac"}},
        })
        assert ev_resp is not None
        _, ev_err = _tool_payload(ev_resp)
        assert ev_err is True


def test_mcp_tier2_prism_ac_all_six_ops_and_blue_team_confinement(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "good.ac").write_text(GOOD_AC, encoding="utf-8")
    (ws / "bad.ac").write_text(BAD_INERT_AC, encoding="utf-8")
    (ws / "holey.ac").write_text(HOLEY_AC, encoding="utf-8")
    (ws / "v1.ac").write_text(MULTI_AC_V1, encoding="utf-8")
    (ws / "v2.ac").write_text(MULTI_AC_V2, encoding="utf-8")
    (ws / "app.py").write_text(SAMPLE_PY_GUARD, encoding="utf-8")
    (ws / ".env").write_text("API_KEY=secret\n", encoding="utf-8")

    ledger = ws / "scars.jsonl"
    record_scar(
        before_text=BAD_INERT_AC,
        after_text=GOOD_AC,
        scar_id="mcp_team_scar",
        topology="bool_cube",
        title="MCP team scar",
        preflight_rule="Check every MCP-surfaced access axis flips outputs.",
        ledger_path=ledger,
    )
    in_root_link = ws / "ledger_link.jsonl"
    in_root_link.symlink_to(ledger)

    outside_ac = tmp_path / "outside.ac"
    outside_ac.write_text(GOOD_AC, encoding="utf-8")
    outside_ledger = tmp_path / "outside_scars.jsonl"
    outside_ledger.write_text(ledger.read_text(encoding="utf-8"), encoding="utf-8")
    escape_link = ws / "escape.ac"
    escape_link.symlink_to(outside_ac)
    escape_ledger_link = ws / "escape_ledger.jsonl"
    escape_ledger_link.symlink_to(outside_ledger)

    srv = PrismMCPServer(allowed_roots=[str(ws)], enable_ac_tool=True, env={})
    assert srv.enable_ac_tool is True

    # tools/list exposes 8 tools including AC_TOOL_DEFINITION
    lresp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert lresp is not None
    tools = lresp["result"]["tools"]
    assert len(tools) == 8 and tools[-1] == AC_TOOL_DEFINITION
    assert AC_TOOL_DEFINITION["annotations"]["readOnlyHint"] is True
    assert AC_TOOL_DEFINITION["inputSchema"]["additionalProperties"] is False

    def _call(args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        resp = srv.handle_message({
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "prism_ac", "arguments": args},
        })
        assert resp is not None
        return _tool_payload(resp)

    # Op 1: advise (with path + ledger_path)
    d_adv, err = _call({"op": "advise", "path": "bad.ac", "ledger_path": "scars.jsonl"})
    assert not err and d_adv["ok"] is True
    assert d_adv["scars"][0]["id"] == "mcp_team_scar"
    assert "INERT_AXIS" in d_adv["active_codes"]

    # Op 2: doctor (strict + emit_stubs)
    d_doc, err = _call({"op": "doctor", "path": "holey.ac", "strict": True, "emit_stubs": True})
    assert not err and d_doc["ok"] is True
    assert d_doc["verdict"] == "WARN" and d_doc["passed"] is False
    assert "fill_sparse_gate_" in d_doc["report_text"]

    # Op 3: audit (multi-domain via path)
    d_aud, err = _call({"op": "audit", "path": "v1.ac"})
    assert not err and d_aud["ok"] is True
    assert d_aud["multi_domain"] is True
    assert set(d_aud["domains"]) == {"access_gate", "route_table"}

    # Op 4: probe (inline source with holes)
    d_prb, err = _call({"op": "probe", "source": HOLEY_AC})
    assert not err and d_prb["ok"] is True
    assert d_prb["total_probes"] >= 1
    assert "sparse_gate" in d_prb["domains"]

    # Op 5: diff (multi-domain path vs revised_path, AND single-domain added/removed)
    d_dif, err = _call({"op": "diff", "path": "v1.ac", "revised_path": "v2.ac"})
    assert not err and d_dif["ok"] is True
    assert d_dif["multi_domain"] is True
    assert "access_gate" in d_dif["shared"]
    assert d_dif["added"] == ["extra_added"]
    assert d_dif["removed"] == ["route_table"]

    d_dif_add, err = _call({"op": "diff", "path": "v1.ac", "revised_path": "v2.ac", "domain": "extra_added"})
    assert not err and d_dif_add["status"] == "added" and d_dif_add["records"] == 4

    # Op 6: init (both topology AND from-python; strictly read-only — creates ZERO files!)
    before_files = sorted(p.name for p in ws.iterdir())
    d_init_t, err = _call({"op": "init", "topology": "conservation", "domain": "mcp_cons", "ledger_path": "scars.jsonl"})
    assert not err and d_init_t["ok"] is True and d_init_t["doctor"]["verdict"] == "PASS"

    d_init_py, err = _call({"op": "init", "path": "app.py", "symbol": "Router.dispatch"})
    assert not err and d_init_py["ok"] is True and d_init_py["topology"] == "classification"
    assert d_init_py["doctor"]["verdict"] == "PASS"
    assert sorted(p.name for p in ws.iterdir()) == before_files  # zero disk writes!

    # Blue-Team Security: root escape, symlink escape, and deny-list on path, revised_path, ledger_path
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "doctor", "path": "../outside.ac"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "doctor", "path": "escape.ac"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "doctor", "path": ".env"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "diff", "path": "good.ac", "revised_path": "../outside.ac"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "advise", "ledger_path": "../outside_scars.jsonl"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "advise", "ledger_path": "escape_ledger.jsonl"})
    with pytest.raises(SecurityError):
        srv.tool_prism_ac({"op": "advise", "ledger_path": ".env"})

    # Symlink-inside-root on ledger_path rejected (matching load_ledger no-symlink invariant)
    d_sym_l, err_sym_l = _call({"op": "advise", "ledger_path": "ledger_link.jsonl"})
    assert err_sym_l is True and "symlink" in d_sym_l["error"]
    assert str(ws) not in d_sym_l["error"]  # never leak absolute host root path!

    # Input validation: unknown arg, wrong op arg, both path+source, NUL/oversized inline source, div-by-zero
    for bad_args in (
        {"op": "advise", "bogus_key": 1},
        {"op": "audit", "source": GOOD_AC, "emit_stubs": True},
        {"op": "doctor", "path": "good.ac", "source": GOOD_AC},
        {"op": "doctor", "source": "domain a\x00\n"},
        {"op": "doctor", "source": "a" * (MAX_AC_INLINE_CHARS + 1)},
        {"op": "init", "topology": "equivalence", "source": "def f(): pass"},
        {"op": "audit", "source": "domain div0\n  law l\n    for x in [1, 2]\n    expect y = x / 0\n"},
    ):
        _, is_e = _call(bad_args)
        assert is_e is True, f"Expected error for {bad_args!r}"


def test_mcp_cli_with_ac_flag_and_env_var_subprocess(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "demo.ac").write_text(GOOD_AC, encoding="utf-8")

    for extra_args, extra_env in (
        (["--with-ac"], {}),
        ([], {"PRISM_MCP_ENABLE_AC": "1"}),
    ):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PRISM_ROOT)
        env.pop("PRISM_ALLOWED_ROOTS", None)
        env.pop("PRISM_MCP_ENABLE_AC", None)
        env.update(extra_env)

        wire = "\n".join(json.dumps(m, separators=(",", ":")) for m in (
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "prism_ac", "arguments": {"op": "doctor", "path": "demo.ac", "strict": True}},
            },
        )) + "\n"

        proc = subprocess.run(
            [sys.executable, "-m", "prism.mcp_server", "--root", str(ws), *extra_args],
            input=wire,
            capture_output=True,
            encoding="utf-8",
            cwd=str(PRISM_ROOT),
            env=env,
            timeout=20,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines()]
        assert len(lines) == 2
        assert len(lines[0]["result"]["tools"]) == 8
        assert lines[0]["result"]["tools"][-1]["name"] == "prism_ac"
        doc_payload, is_err = _tool_payload(lines[1])
        assert is_err is False and doc_payload["verdict"] == "PASS" and doc_payload["passed"] is True


# ---------------------------------------------------------------------------
# 5. Architecture & Layering Guard (Zero Cycles, Zero Skeleton Import)
# ---------------------------------------------------------------------------

def test_ac_blueprint_layering_and_zero_import_cycles():
    ac_dir = PRISM_ROOT / "prism" / "ac"
    graph: dict[str, set[str]] = {}
    bp_imports: set[str] = set()

    for py in sorted(ac_dir.glob("*.py")):
        mod = py.stem
        tree = ast.parse(py.read_text(encoding="utf-8"))
        deps: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level == 1 and node.module:
                    deps.add(node.module.split(".")[0])
                elif node.module:
                    if mod == "blueprint":
                        bp_imports.add(node.module)
                    if node.module.startswith("prism.ac."):
                        deps.add(node.module.split(".")[2])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if mod == "blueprint":
                        bp_imports.add(alias.name)
        graph[mod] = deps

    # Blueprint must NEVER import prism.skeleton, prism.glue, or learning
    assert not any(imp.startswith(("prism.skeleton", "prism.glue")) for imp in bp_imports)
    assert "learning" not in graph["blueprint"]

    # Tarjan SCC check: 0 cycles across all prism/ac/*.py modules
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(graph.get(v, ())):
            if w not in graph:
                continue
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                cycles.append(comp)

    for node in sorted(graph):
        if node not in indices:
            strongconnect(node)
    assert cycles == []


# ---------------------------------------------------------------------------
# 6. Slice 3 Round-2 DHSPL Regressions (#112: all 9 findings)
# ---------------------------------------------------------------------------

def test_slice3_round2_dhspl_regressions(tmp_path, capsys):
    # #112 #1: 1200-deep `not` guard extracted iteratively with zero RecursionError (Python & MCP)
    deep_py = "def f(a):\n    if " + ("not " * 1200) + "a:\n        return 1\n    return 0\n"
    bp_deep = blueprint_from_python(deep_py)
    assert bp_deep["doctor"]["verdict"] == "PASS"
    assert "a" in bp_deep["extracted_axes"]

    # #112 #3 & #4: multi_domain & knowledge_contract keep 2 domains with custom axes AND emit rep["domain"] literally
    for topo in ("multi_domain", "knowledge_contract"):
        for axes_in in ((), ["auth", "quota"], ["auth", "quota", "rate_ok"], ["a1", "a2", "b1", "b2"]):
            rep = blueprint_from_topology(topo, domain="shop", axes=axes_in)
            assert rep["doctor"]["verdict"] == "PASS"
            assert rep["doctor"]["domains"] == 2
            assert rep["domain"] == "shop"
            assert len(rep["domains"]) == 2 and rep["domains"][0] == "shop"
            diag_dom = diagnose_ac(rep["ac_text"], domain=rep["domain"])
            assert diag_dom["verdict"] == "PASS"

    # #112 #5: 3-5 custom axes preserve defining semantics for conservation, state_machine, boundary, paradox, classification
    rc3 = blueprint_from_topology("conservation", domain="bal", axes=["flow", "cap_ok", "audit_ok"])
    assert rc3["doctor"]["verdict"] == "PASS"
    invs3 = diagnose_ac(rc3["ac_text"])["domains"]["bal"]["invariants"]
    assert any(i["kind"] == "affine_conservation" for i in invs3)

    rsm3 = blueprint_from_topology("state_machine", domain="fsm", axes=["state", "event", "enabled"])
    assert rsm3["doctor"]["verdict"] == "PASS"
    assert '"idle"' in rsm3["ac_text"] and '"closed"' in rsm3["ac_text"] and "next_state" in rsm3["ac_text"]

    rb3 = blueprint_from_topology("boundary", domain="bnd", axes=["pos", "inc", "active"])
    assert rb3["doctor"]["verdict"] == "PASS" and '"on_edge"' in rb3["ac_text"] and "boundary_action" in rb3["ac_text"]

    rp3 = blueprint_from_topology("paradox", domain="pdx", axes=["claim", "emp", "verified"])
    assert rp3["doctor"]["verdict"] == "PASS" and "empirical_confirmed_broad" in rp3["ac_text"]

    rcl3 = blueprint_from_topology("classification", domain="cls", axes=["kind", "strict", "enabled"])
    assert rcl3["doctor"]["verdict"] == "PASS" and '"mapping"' in rcl3["ac_text"] and "dispatch_route" in rcl3["ac_text"]

    # #112 #6: (isReady, is_ready) disambiguates distinct Python params instead of collapsing & padding
    bp_dis = blueprint_from_python("def f(isReady, is_ready):\n    return isReady and is_ready\n")
    assert bp_dis["extracted_axes"] == ["is_ready", "is_ready_2"]
    assert bp_dis["padded_axes"] == []
    assert bp_dis["doctor"]["verdict"] == "PASS"

    # #112 #7: ("A", "a", "val_1") assigns strictly unique route labels without duplicate val_1_on/val_1_off
    bp_lbl = blueprint_from_python('def f(kind, enabled):\n    if kind in ("A", "a", "val_1"):\n        return enabled\n')
    assert bp_lbl["doctor"]["verdict"] == "PASS"
    assert bp_lbl["ac_text"].count('"val_1_on"') == 1
    assert bp_lbl["ac_text"].count('"val_2_on"') == 1

    # #112 #9: CLI `init --output /tmp/newdir/` rejects trailing-slash directory path cleanly
    trailing_dir = str(tmp_path / "newdir") + "/"
    assert cli.main(["init", "--topology", "equivalence", "--output", trailing_dir]) == 1
    assert "not a directory" in capsys.readouterr().err
    assert not (tmp_path / "newdir").exists()

    # #112 #2, #4, #8: MCP intermediate dir symlink ledger_path rejected, rep["domain"] accepted by audit,
    # and broken added/removed domains rejected in multi-domain diff (domain=None)
    ws = tmp_path / "mcp_r2"
    ws.mkdir()
    real_sub = ws / "sub"
    real_sub.mkdir()
    led = real_sub / "led.jsonl"
    record_scar(
        before_text=BAD_INERT_AC,
        after_text=GOOD_AC,
        scar_id="sub_led_scar",
        topology="bool_cube",
        title="Sub ledger scar",
        preflight_rule="Reject symlinked intermediate ledger directories.",
        ledger_path=led,
    )
    symdir = ws / "symdir"
    symdir.symlink_to(real_sub)

    srv = PrismMCPServer(allowed_roots=[str(ws)], enable_ac_tool=True, env={})

    def _call(args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        resp = srv.handle_message({
            "jsonrpc": "2.0",
            "id": 200,
            "method": "tools/call",
            "params": {"name": "prism_ac", "arguments": args},
        })
        assert resp is not None
        return _tool_payload(resp)

    # #112 #2: relative AND absolute paths traversing symdir are rejected!
    for bad_led in ("symdir/led.jsonl", str(symdir / "led.jsonl")):
        d_sym, is_e = _call({"op": "advise", "ledger_path": bad_led})
        assert is_e is True and "symlink" in d_sym["error"]
        assert str(ws) not in d_sym["error"]
    # Direct non-symlink path sub/led.jsonl succeeds!
    d_ok, is_e_ok = _call({"op": "advise", "ledger_path": "sub/led.jsonl"})
    assert is_e_ok is False and d_ok["ok"] is True

    # #112 #1 via MCP: deep 1200-not guard works via MCP op="init" (never Internal tool error)
    d_deep, is_e_deep = _call({"op": "init", "source": deep_py})
    assert is_e_deep is False and d_deep["doctor"]["verdict"] == "PASS"

    # #112 #4 via MCP: multi_domain rep["domain"] works directly in op="audit"
    d_md, is_e_md = _call({"op": "init", "topology": "multi_domain", "domain": "shop"})
    assert is_e_md is False and d_md["domain"] == "shop" and len(d_md["domains"]) == 2
    d_aud, is_e_aud = _call({"op": "audit", "source": d_md["ac_text"], "domain": d_md["domain"]})
    assert is_e_aud is False and "shop" in d_aud["domains"]

    # #112 #8 via MCP: multi-domain diff (domain=None) rejects broken added OR removed domains
    broken_added = GOOD_AC + "\ndomain broken_new\n  law bad\n    expect x = ???\n"
    d_diff_add, is_e_add = _call({"op": "diff", "source": GOOD_AC, "revised_source": broken_added})
    assert is_e_add is True
    d_diff_rem, is_e_rem = _call({"op": "diff", "source": broken_added, "revised_source": GOOD_AC})
    assert is_e_rem is True


def test_slice3_round3_dhspl_regressions(tmp_path, monkeypatch):
    # #115 #1: equivalence with 3-5 custom axes emits true N-way equivalence (all_pass & all_reject both agree)
    eq3 = blueprint_from_topology("equivalence", domain="tri_eq", axes=["a", "b", "c"])
    assert eq3["doctor"]["verdict"] == "PASS"
    assert "paths_agree" in eq3["ac_text"]
    assert '"all_pass"' in eq3["ac_text"] and '"all_reject"' in eq3["ac_text"]
    eq5_long = blueprint_from_topology(
        "equivalence",
        domain="five_eq",
        axes=["a" * 60, "b" * 60, "c" * 60, "d" * 60, "e" * 60],
    )
    assert eq5_long["doctor"]["verdict"] == "PASS"

    # #115 #2: self.ready + local param ready stay distinct instead of collapsing and padding input_valid
    self_src = (
        "class C:\n"
        "    def f(self, ready):\n"
        "        if self.ready and ready:\n"
        "            return True\n"
        "        return False\n"
    )
    bp_self = blueprint_from_python(self_src, symbol="C.f")
    assert bp_self["extracted_axes"] == ["ready", "ready_2"]
    assert bp_self["padded_axes"] == []
    assert bp_self["doctor"]["verdict"] == "PASS"

    # #115 #3: knowledge_contract & precedence fallback labels stay strictly unique under collision
    kc_col = blueprint_from_topology(
        "knowledge_contract",
        domain="col_kc",
        axes=["miss_3", "abcdefghijklmnop_a", "abcdefghijklmnop_b"],
    )
    assert kc_col["doctor"]["verdict"] == "PASS"
    assert kc_col["ac_text"].count('"counterfactual_miss_3"') == 1

    # #115 #4: 4th known literal "other" does NOT collide with the unknown sentinel fallback
    enum4_src = (
        'def f(kind, enabled):\n'
        '    if kind in ("a", "b", "c", "other") and enabled:\n'
        '        return True\n'
        '    return False\n'
    )
    bp_e4 = blueprint_from_python(enum4_src)
    assert bp_e4["doctor"]["verdict"] == "PASS"
    assert bp_e4["topology"] == "classification"
    assert '"fallback_other_1"' in bp_e4["ac_text"]
    assert '"other"' not in bp_e4["ac_text"]

    # #115 #5: Long 40-char axes + three 32-char enum strings never exceed 768c headroom ceiling
    long_ax1 = "a" * 40
    long_ax2 = "b" * 40
    long_e_src = (
        f"def f({long_ax1}, {long_ax2}):\n"
        f'    if {long_ax1} in ("{"x"*32}", "{"y"*32}", "{"z"*32}") and {long_ax2}:\n'
        f"        return 1\n"
        f"    return 0\n"
    )
    bp_long_e = blueprint_from_python(long_e_src)
    assert bp_long_e["doctor"]["verdict"] == "PASS"
    assert bp_long_e["doctor"]["warn_count"] == 0

    # #115 #6: prism_ac rejects null values for unknown keys and non-nullable typed args (no _strip_none_args bypass)
    ws = tmp_path / "ws_null"
    ws.mkdir()
    srv = PrismMCPServer(allowed_roots=[str(ws)], enable_ac_tool=True, env={})

    def _call(args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        resp = srv.handle_message({
            "jsonrpc": "2.0",
            "id": 300,
            "method": "tools/call",
            "params": {"name": "prism_ac", "arguments": args},
        })
        assert resp is not None
        return _tool_payload(resp)

    for bad_null in (
        {"op": "advise", "unknown": None},
        {"op": "advise", "limit": None},
        {"op": "advise", "domain": None},
        {"op": "advise", "topology": None},
        {"op": "doctor", "source": GOOD_AC, "strict": None},
        {"op": "init", "topology": "equivalence", "axes": None},
    ):
        _, is_e = _call(bad_null)
        assert is_e is True, f"Expected null rejection for {bad_null!r}"

    # Bonus consistency: prism_ac op="advise" accepts canonical TOPOLOGIES like "conservation" & "state_machine"
    d_cons, is_e_c = _call({"op": "advise", "topology": "conservation"})
    assert is_e_c is False and d_cons["inferred_topology"] == "numeric_law"
    d_fsm, is_e_f = _call({"op": "advise", "topology": "state_machine"})
    assert is_e_f is False and d_fsm["inferred_topology"] == "state_gate"

    # #119 #1a: Comparison between two axes (ready == self.ready) keeps BOTH axes without padding
    cmp_both_src = (
        "class C:\n"
        "    def f(self, ready):\n"
        "        return 1 if ready == self.ready else 0\n"
    )
    bp_cmp = blueprint_from_python(cmp_both_src, symbol="C.f")
    assert bp_cmp["extracted_axes"] == ["ready", "ready_2"]
    assert bp_cmp["padded_axes"] == []
    assert bp_cmp["doctor"]["verdict"] == "PASS"

    # #119 #1b: Reversed literal comparison ("other" == kind) is captured so unknown sentinel avoids "other"
    rev_lit_src = (
        'def f(kind, ok):\n'
        '    return ok if kind in ("a", "b") or "other" == kind else False\n'
    )
    bp_rev = blueprint_from_python(rev_lit_src)
    assert bp_rev["doctor"]["verdict"] == "PASS"
    assert bp_rev["topology"] == "classification"
    assert '"fallback_other_1"' in bp_rev["ac_text"]

    # #119 #2: Disambiguating trailing `_or`/`_and` params (`a_or`, `aOr`) never reintroduces `_or_`/`_and_`
    bp_or = blueprint_from_python("def f(a_or, aOr):\n    pass\n")
    assert bp_or["doctor"]["verdict"] == "PASS"
    assert len(bp_or["extracted_axes"]) == 2 and bp_or["padded_axes"] == []
    assert all("_or_" not in ax and "_and_" not in ax for ax in bp_or["axes"])

    # #119 #3: Shadowed lambda/comprehension scopes do NOT pollute outer axes or turn outer Bool into enum
    lam_src = (
        "def f(ready, ok):\n"
        '    unused = lambda ready: 1 if ready in ("a", "b") else 0\n'
        '    comp = [1 for ok in ("x", "y") if ok == "x"]\n'
        "    return ready and ok\n"
    )
    bp_lam = blueprint_from_python(lam_src)
    assert bp_lam["doctor"]["verdict"] == "PASS"
    assert bp_lam["topology"] != "classification"
    assert bp_lam["axes"] == ["ready", "ok"]

    # #123 #1: 1,000 colliding 40-char params terminates cleanly (zero infinite loop at n >= 1000)
    many_params = ",".join(("a" * 40) + str(i) for i in range(1005))
    bp_1000 = blueprint_from_python(f"def big({many_params}):\n    pass\n")
    assert bp_1000["doctor"]["verdict"] == "PASS"
    assert len(bp_1000["extracted_axes"]) == 1005
    assert len(set(bp_1000["extracted_axes"])) == 1005
    assert all(len(ax) <= 40 for ax in bp_1000["extracted_axes"])

    # #123 #2: Auto-symbol skips empty 0-arg noop in favor of check(a, b) with guards/params
    auto_src = "def noop():\n    pass\n\ndef check(a, b):\n    if a and b:\n        return True\n    return False\n"
    bp_auto = blueprint_from_python(auto_src)
    assert bp_auto["symbol"] == "check"
    assert bp_auto["extracted_axes"] == ["a", "b"]
    assert bp_auto["doctor"]["verdict"] == "PASS"

    # #123 #3, #125 #2, #127 #1: write_new_blueprint_file uses pure fd-bound O_CREAT|O_EXCL (never calls os.unlink, zero .tmp files)
    import prism.ac.blueprint as bp_mod

    stage_dir = tmp_path / "stage_pub"
    stage_dir.mkdir()
    repl_target = stage_dir / "raced_out.ac"
    replacement_src = tmp_path / "replacement_src.ac"
    replacement_src.write_text("# CONCURRENT_REPLACEMENT\n", encoding="utf-8")

    def _race_and_fail_fsync(_fd: int) -> None:
        os.replace(replacement_src, repl_target)
        raise OSError("simulated fsync failure")

    with monkeypatch.context() as mp:
        mp.setattr(bp_mod.os, "fsync", _race_and_fail_fsync)
        with pytest.raises(OSError, match="simulated fsync failure"):
            write_new_blueprint_file(repl_target, GOOD_AC)
    # Concurrent replacement file MUST survive untouched AND zero .tmp files exist!
    assert repl_target.exists()
    assert repl_target.read_text(encoding="utf-8") == "# CONCURRENT_REPLACEMENT\n"
    assert [p.name for p in stage_dir.iterdir()] == ["raced_out.ac"]

    # #125 #1: *vararg and **kwarg participate in auto-symbol priority and parameter extraction
    vararg_src = "def empty():\n    pass\n\ndef process(*items, **options):\n    pass\n"
    bp_va = blueprint_from_python(vararg_src)
    assert bp_va["symbol"] == "process"
    assert bp_va["extracted_axes"] == ["items", "options"]
    assert bp_va["padded_axes"] == []
    assert bp_va["doctor"]["verdict"] == "PASS"

    # #130 #1a: Functions & classes inside non-scope compound statements (if/try/with/match) are discovered
    compound_src = (
        "if True:\n"
        "    def in_if(a, b):\n"
        "        return a and b\n"
        "try:\n"
        "    with ctx():\n"
        "        class Guarded:\n"
        "            match mode:\n"
        "                case 1:\n"
        "                    def in_match(self, flag_x, flag_y):\n"
        "                        if flag_x and not flag_y:\n"
        "                            return 1\n"
        "                        return 0\n"
        "except RuntimeError:\n"
        "    def in_except(e_a, e_b):\n"
        "        return e_a or e_b\n"
    )
    bp_if = blueprint_from_python(compound_src, symbol="in_if")
    assert bp_if["doctor"]["verdict"] == "PASS" and bp_if["extracted_axes"] == ["a", "b"]
    bp_match = blueprint_from_python(compound_src, symbol="Guarded.in_match")
    assert bp_match["doctor"]["verdict"] == "PASS" and bp_match["extracted_axes"] == ["flag_x", "flag_y"]
    bp_exc = blueprint_from_python(compound_src, symbol="in_except")
    assert bp_exc["doctor"]["verdict"] == "PASS" and bp_exc["extracted_axes"] == ["e_a", "e_b"]

    # #130 #1b: Duplicate qualified definitions (conditional redefs) raise clear multiple-definitions ambiguity error
    dup_mod_src = "if COND:\n    def check(a):\n        return a\nelse:\n    def check(b):\n        return b\n"
    with pytest.raises(ValueError, match="multiple definitions found"):
        blueprint_from_python(dup_mod_src, symbol="check")

    dup_cls_src = (
        "class C:\n"
        "    if COND:\n"
        "        def f(self, a):\n"
        "            return a\n"
        "    else:\n"
        "        def f(self, b):\n"
        "            return b\n"
    )
    with pytest.raises(ValueError, match="multiple definitions found"):
        blueprint_from_python(dup_cls_src, symbol="C.f")
    with pytest.raises(ValueError, match="multiple definitions found"):
        blueprint_from_python(dup_cls_src, symbol="f")

    # #133: Auto-selection (symbol=None) also rejects duplicate qualified definitions
    dup_auto_src = "if False:\n    def f(a, b): pass\ndef f(x, y): pass\n"
    with pytest.raises(ValueError, match=r"ambiguous symbol 'f': multiple definitions found \(lines 2, 3\)"):
        blueprint_from_python(dup_auto_src)
    with pytest.raises(ValueError, match=r"ambiguous symbol 'C\.f': multiple definitions found"):
        blueprint_from_python(dup_cls_src)

    if sys.version_info >= (3, 11):
        trystar_src = (
            "try:\n"
            "    pass\n"
            "except* ValueError:\n"
            "    def in_trystar(ts_a, ts_b):\n"
            "        return ts_a and ts_b\n"
        )
        bp_ts = blueprint_from_python(trystar_src, symbol="in_trystar")
        assert bp_ts["doctor"]["verdict"] == "PASS" and bp_ts["extracted_axes"] == ["ts_a", "ts_b"]






