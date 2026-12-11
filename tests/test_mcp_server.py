"""Comprehensive end-to-end, schema-BND, zero-dep, and Blue-Team security tests for `prism.mcp_server`."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from prism.mcp_server import (
    MAX_FILE_BYTES,
    MAX_FILES_PER_CALL,
    SERVER_NAME,
    TOOL_DEFINITIONS,
    PrismMCPServer,
    _stdlib_assess_spectrum,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]


SAMPLE_PY = '''"""Sample pricing module for MCP tests."""
from dataclasses import dataclass

TAX_RATE = 0.0825


@dataclass(frozen=True)
class LineItem:
    sku: str
    qty: int
    unit_cents: int


def compute_subtotal(items: list[LineItem]) -> int:
    """Return total pre-tax cents across all line items."""
    total = 0
    for it in items:
        if it.qty <= 0 or it.unit_cents < 0:
            raise ValueError("invalid quantity or price")
        total += it.qty * it.unit_cents
    return total


def compute_invoice_total(items: list[LineItem], discount_cents: int = 0) -> int:
    """Compute final invoice cents after discount and sales tax."""
    sub = compute_subtotal(items)
    net = max(0, sub - discount_cents)
    tax = round(net * TAX_RATE)
    return net + tax
'''

SAMPLE_CPP = '''#pragma once
// Geometry helpers for GPS route matching.
#include <cmath>
#include <cstdint>

namespace gex_demo {

struct Point2D {
    double x;
    double y;
};

constexpr double kEarthRadiusMeters = 6371000.0;

inline double squared_distance(const Point2D& a, const Point2D& b) noexcept {
    const double dx = a.x - b.x;
    const double dy = a.y - b.y;
    return dx * dx + dy * dy;
}

class RouteAccumulator {
public:
    void add_point(const Point2D& pt) {
        if (has_last_) {
            total_m_ += std::sqrt(squared_distance(last_, pt));
        }
        last_ = pt;
        has_last_ = true;
    }

    double total_meters() const noexcept {
        return total_m_;
    }

private:
    Point2D last_{0.0, 0.0};
    double total_m_{0.0};
    bool has_last_{false};
};

}  // namespace gex_demo
'''

SAMPLE_MD = '''# Process & Architecture Overview

Short intro paragraph explaining repository conventions.

## Guardrails

Never leak secrets, never skip hydration before edits, always enforce bounds.

## Workflows

Use `prism_skeleton` to map large files and `prism_hydrate` for exact lines.
'''


def _run_stdio_session(
    messages: list[str | dict[str, Any]],
    *,
    roots: list[str] | None = None,
    extra_env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> tuple[list[dict[str, Any]], str, int]:
    """Spawn `python -m prism.mcp_server` over stdio and return parsed JSON-RPC responses."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PRISM_ROOT)
    env.pop("PRISM_ALLOWED_ROOTS", None)
    if extra_env:
        env.update(extra_env)

    cmd = [sys.executable, "-m", "prism.mcp_server"]
    for root in roots or []:
        cmd.extend(["--root", root])

    wire = [
        item if isinstance(item, str) else json.dumps(item, separators=(",", ":"))
        for item in messages
    ]
    proc = subprocess.run(
        cmd,
        input="\n".join(wire) + "\n",
        capture_output=True,
        text=True,
        cwd=str(cwd or PRISM_ROOT),
        env=env,
        timeout=20,
        check=False,
    )

    responses: list[dict[str, Any]] = []
    for raw_line in proc.stdout.splitlines():
        assert raw_line.strip(), "MCP server must never emit blank lines to stdout"
        parsed = json.loads(raw_line)
        assert isinstance(parsed, dict)
        assert parsed.get("jsonrpc") == "2.0"
        responses.append(parsed)
    return responses, proc.stderr, proc.returncode


def _tool_payload(rpc_resp: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    assert "result" in rpc_resp, f"Expected result, got {rpc_resp!r}"
    res = rpc_resp["result"]
    content = res["content"]
    assert isinstance(content, list) and len(content) == 1
    assert content[0]["type"] == "text"
    return json.loads(content[0]["text"]), bool(res.get("isError", False))


# ---------------------------------------------------------------------------
# 1. Schema BND Guard (< 1,000 estimated tokens)
# ---------------------------------------------------------------------------


def test_tools_list_schema_stays_under_1000_tokens(tmp_path: Path) -> None:
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert resp is not None
    raw_json = json.dumps(resp, separators=(",", ":"), ensure_ascii=False)
    est_tokens = len(raw_json) / 4.0
    assert est_tokens < 1000, f"tools/list schema too large: {est_tokens:.1f} tokens ({len(raw_json)} bytes)"
    tool_names = [t["name"] for t in resp["result"]["tools"]]
    assert tool_names == [
        "prism_skeleton",
        "prism_hydrate",
        "prism_session",
        "prism_spectrum",
        "prism_packet",
    ]
    assert len(TOOL_DEFINITIONS) == 5


# ---------------------------------------------------------------------------
# 2. Subprocess End-to-End JSON-RPC 2.0 Lifecycle (All 5 Tools + Protocol Errors)
# ---------------------------------------------------------------------------


def test_subprocess_e2e_all_five_tools_and_protocol(tmp_path: Path) -> None:
    repo = tmp_path / "workspace"
    (repo / "src").mkdir(parents=True)
    (repo / "include").mkdir(parents=True)
    py_file = repo / "src" / "pricing.py"
    cpp_file = repo / "include" / "route_core.hpp"
    md_file = repo / "README.md"
    py_file.write_text(SAMPLE_PY, encoding="utf-8")
    cpp_file.write_text(SAMPLE_CPP, encoding="utf-8")
    md_file.write_text(SAMPLE_MD, encoding="utf-8")

    messages: list[str | dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
        },
        # Notifications must produce ZERO stdout responses
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        # Tool 1: prism_skeleton on Python + C++ with task, band_gains, sidechain
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "prism_skeleton",
                "arguments": {
                    "paths": ["src/pricing.py", "include/route_core.hpp"],
                    "task": "compute invoice total and squared distance",
                    "band_gains": {"MODEL": 1.2, "TYPES": 1.4},
                },
            },
        },
        # Tool 2a: prism_hydrate on Python symbol
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "prism_hydrate",
                "arguments": {
                    "path": "src/pricing.py",
                    "event_ids": ["src/pricing.py::compute_invoice_total"],
                },
            },
        },
        # Tool 2b: prism_hydrate on C++ symbol (namespace-qualified)
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "prism_hydrate",
                "arguments": {
                    "path": "include/route_core.hpp",
                    "event_ids": ["include/route_core.hpp::gex_demo.RouteAccumulator.add_point"],
                },
            },
        },
        # Tool 3a: prism_session start
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {
                "name": "prism_session",
                "arguments": {
                    "op": "start",
                    "session_id": "sess_demo",
                    "paths": ["src/pricing.py", "include/route_core.hpp"],
                    "task": "pricing review",
                },
            },
        },
        # Tool 3b: prism_session delta
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {
                "name": "prism_session",
                "arguments": {
                    "op": "delta",
                    "session_id": "sess_demo",
                    "hydrate_ids": ["src/pricing.py::compute_subtotal"],
                    "focus_cue_ids": ["include/route_core.hpp::gex_demo.squared_distance"],
                    "note": "Verify rounding before tax.",
                },
            },
        },
        # Tool 3c: prism_session status
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "prism_session", "arguments": {"op": "status", "session_id": "sess_demo"}},
        },
        # Tool 3d: prism_session close
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "prism_session", "arguments": {"op": "close", "session_id": "sess_demo"}},
        },
        # Tool 4: prism_spectrum on Python + Markdown
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "prism_spectrum",
                "arguments": {"paths": ["src/pricing.py", "README.md"]},
            },
        },
        # Tool 5: prism_packet bounded under tight budget
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "prism_packet",
                "arguments": {
                    "paths": ["src/pricing.py", "include/route_core.hpp", "README.md"],
                    "task": "audit invoice rounding and route distance",
                    "budget_tokens": 220,
                    "sidechain_key_ids": ["src/pricing.py::compute_invoice_total"],
                },
            },
        },
        # Tool 1b: prism_skeleton with sidechain_key_ids + max_tokens
        {
            "jsonrpc": "2.0",
            "id": 15,
            "method": "tools/call",
            "params": {
                "name": "prism_skeleton",
                "arguments": {
                    "paths": ["src/pricing.py", "include/route_core.hpp"],
                    "sidechain_key_ids": ["src/pricing.py::compute_invoice_total"],
                    "max_tokens": 200,
                },
            },
        },
        # Protocol error checks
        "{broken json",
        "[1, 2, 3]",
        {"jsonrpc": "2.0", "id": 13, "method": "nonexistent/method"},
        {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "unknown_tool", "arguments": {}}},
    ]

    responses, stderr, rc = _run_stdio_session(messages, roots=[str(repo)])
    assert rc == 0
    assert stderr == "", f"Expected clean stderr without --debug, got: {stderr!r}"
    # 17 responses (18 inputs minus 1 notification)
    assert len(responses) == 17

    # 1. initialize
    init_res = responses[0]["result"]
    assert init_res["protocolVersion"] == "2025-03-26"
    assert init_res["serverInfo"]["name"] == SERVER_NAME
    assert "tools" in init_res["capabilities"]

    # 2. ping
    assert responses[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}

    # 3. tools/list + schema BND check
    tools_raw = json.dumps(responses[2], separators=(",", ":"))
    assert len(tools_raw) / 4.0 < 1000

    # 4. prism_skeleton
    skel_data, is_err = _tool_payload(responses[3])
    assert not is_err and skel_data["ok"] is True
    assert skel_data["files"] == ["src/pricing.py", "include/route_core.hpp"]
    assert skel_data["raw_tokens"] > 0 and skel_data["skeleton_tokens"] > 0
    assert "src/pricing.py::compute_invoice_total" in skel_data["event_ids"]
    assert "include/route_core.hpp::gex_demo.RouteAccumulator.add_point" in skel_data["event_ids"]
    assert "# PRISM SKELETON:" in skel_data["skeleton"]

    # 5. prism_hydrate Python — byte-exact check
    hyd_py, is_err = _tool_payload(responses[4])
    assert not is_err and len(hyd_py["spans"]) == 1
    sp_py = hyd_py["spans"][0]
    expected_py = "\n".join(SAMPLE_PY.splitlines()[sp_py["start_line"] - 1 : sp_py["end_line"]])
    assert sp_py["source"] == expected_py
    assert "def compute_invoice_total" in sp_py["source"]

    # 6. prism_hydrate C++ — byte-exact check
    hyd_cpp, is_err = _tool_payload(responses[5])
    assert not is_err and len(hyd_cpp["spans"]) == 1
    sp_cpp = hyd_cpp["spans"][0]
    expected_cpp = "\n".join(SAMPLE_CPP.splitlines()[sp_cpp["start_line"] - 1 : sp_cpp["end_line"]])
    assert sp_cpp["source"] == expected_cpp
    assert "void add_point" in sp_cpp["source"]

    # 7-10. prism_session start -> delta -> status -> close
    s_start, is_err = _tool_payload(responses[6])
    assert not is_err and s_start["session_id"] == "sess_demo"
    assert s_start["turn_index"] == 1 and s_start["prefix_intact"] is True

    s_delta, is_err = _tool_payload(responses[7])
    assert not is_err and s_delta["turn_index"] == 2
    assert s_delta["prefix_intact"] is True
    assert s_delta["prefix_sha256"] == s_start["prefix_sha256"]
    assert s_delta["prompt_text"].startswith(s_start["prompt_text"])
    assert "+FOCUS_CUE" in s_delta["delta_text"]
    assert "+DELTA_NOTE" in s_delta["delta_text"]

    s_status, is_err = _tool_payload(responses[8])
    assert not is_err and s_status["turn_index"] == 2 and s_status["cache_hits"] == 1

    s_close, is_err = _tool_payload(responses[9])
    assert not is_err and s_close["closed"] is True and s_close["active_sessions"] == 0

    # 11. prism_spectrum
    spec, is_err = _tool_payload(responses[10])
    assert not is_err and spec["ok"] is True
    assert len(spec["files"]) == 2
    for row in spec["files"]:
        assert row["est_tokens"] > 0
        assert row["shannon_entropy_h"] > 0.0
        assert 0.0 <= row["bnd_pct"] <= 100.0
        assert row["rework_risk_r"] >= 0.0
        assert row["compression_ratio"] > 0.0

    # 12. prism_packet
    pkt, is_err = _tool_payload(responses[11])
    assert not is_err and pkt["ok"] is True
    assert pkt["packet_tokens"] <= 220
    assert "# PRISM PACKET FOOTER |" in pkt["packet"]
    assert "budget=220 tok" in pkt["packet"]

    # 12b. prism_skeleton with sidechain_key_ids + max_tokens
    sc_skel, is_err = _tool_payload(responses[12])
    assert not is_err and sc_skel["ok"] is True
    assert sc_skel["sidechain_active"] is True
    assert sc_skel["skeleton_tokens"] <= 200
    assert "def compute_invoice_total" in sc_skel["skeleton"]

    # 13-16. Protocol error codes
    assert responses[13]["error"]["code"] == -32700
    assert responses[14]["error"]["code"] == -32600
    assert responses[15]["error"]["code"] == -32601
    unk, is_err = _tool_payload(responses[16])
    assert is_err is True and unk["ok"] is False


# ---------------------------------------------------------------------------
# 3. Blue-Team Security Guards (Traversal, Symlinks, Deny-List, Redaction, DoS)
# ---------------------------------------------------------------------------


def test_security_refuses_traversal_symlink_escape_and_denylist(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    sibling = tmp_path / "repo_evil"
    outside = tmp_path / "outside_secret_dir"
    repo.mkdir()
    sibling.mkdir()
    outside.mkdir()

    # Safe files
    (repo / "safe.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (repo / ".env.example").write_text("PORT=8000\n", encoding="utf-8")

    # Outside secrets
    outside_secret = outside / "top_secret.py"
    outside_secret.write_text("SECRET = 'NEVER_LEAK_OUTSIDE_TOKEN'\n", encoding="utf-8")
    sibling_secret = sibling / "sneak.py"
    sibling_secret.write_text("SECRET = 'SIBLING_PREFIX_COLLISION'\n", encoding="utf-8")

    # Symlink escapes inside repo
    (repo / "link_outside.py").symlink_to(outside_secret)
    (repo / "link_dir").symlink_to(outside)

    # Sensitive files inside repo
    (repo / ".env").write_text("API_KEY=SUPER_SECRET_ENV\n", encoding="utf-8")
    (repo / ".env.local").write_text("API_KEY=LOCAL_SECRET\n", encoding="utf-8")
    (repo / ".secrets").mkdir()
    (repo / ".secrets" / "vault.py").write_text("KEY = 'VAULT_SECRET'\n", encoding="utf-8")
    (repo / "tls.key").write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")
    (repo / "cert.pem").write_text("-----BEGIN CERTIFICATE-----\n", encoding="utf-8")
    (repo / "store.p12").write_text("pkcs12\n", encoding="utf-8")
    (repo / "app.db").write_text("sqlite\n", encoding="utf-8")
    (repo / "data.sqlite").write_text("sqlite\n", encoding="utf-8")
    (repo / "ledger.sqlite3").write_text("sqlite\n", encoding="utf-8")
    (repo / "id_rsa").write_text("ssh-key\n", encoding="utf-8")
    (repo / "id_ed25519_work").write_text("ssh-key\n", encoding="utf-8")
    (repo / ".claude" / "projects").mkdir(parents=True)
    (repo / ".claude" / "projects" / "transcript.jsonl").write_text('{"secret":"chat"}\n', encoding="utf-8")

    # Symlink indirection to/from .env
    (repo / "innocent_link.py").symlink_to(repo / ".env")
    (repo / "sub").mkdir()
    (repo / "sub" / ".env").symlink_to(repo / "safe.py")

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # .env.example MUST be allowed (explicit exception)
    ok_resp = srv.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "prism_spectrum", "arguments": {"paths": [".env.example"]}}}
    )
    assert ok_resp is not None
    ok_payload, ok_err = _tool_payload(ok_resp)
    assert not ok_err and ok_payload["ok"] is True

    forbidden_paths = [
        # Traversal & outside-root escapes
        "../../etc/passwd",
        "../outside_secret_dir/top_secret.py",
        "sub/../../outside_secret_dir/top_secret.py",
        "..\\..\\etc\\passwd",
        "/etc/passwd",
        str(outside_secret),
        str(sibling_secret),
        "link_outside.py",
        "link_dir/top_secret.py",
        # Unconditional deny-list (existing)
        ".env",
        ".env.local",
        ".secrets/vault.py",
        "tls.key",
        "cert.pem",
        "store.p12",
        "app.db",
        "data.sqlite",
        "ledger.sqlite3",
        "id_rsa",
        "id_ed25519_work",
        ".claude/projects/transcript.jsonl",
        "innocent_link.py",
        "sub/.env",
        # Unconditional deny-list (non-existent / simulated paths MUST still be denied, never leaked)
        ".claude/projects/x.jsonl",
        "nested/.CLAUDE/PROJECTS/y.jsonl",
        "nonexistent/.env.production",
        "nonexistent/private.key",
        ".secrets/nonexistent.txt",
        "~/.claude/projects/z.jsonl",
    ]

    for bad in forbidden_paths:
        for tool_name, args in (
            ("prism_skeleton", {"paths": [bad]}),
            ("prism_hydrate", {"path": bad, "event_ids": ["x"]}),
            ("prism_spectrum", {"paths": [bad]}),
            ("prism_packet", {"paths": [bad], "task": "probe"}),
            ("prism_session", {"op": "start", "paths": [bad]}),
        ):
            resp = srv.handle_message(
                {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": tool_name, "arguments": args}}
            )
            assert resp is not None
            payload, is_err = _tool_payload(resp)
            assert is_err is True and payload["ok"] is False, f"{tool_name} failed to block {bad!r}"
            err_msg = payload["error"]
            assert "Access denied" in err_msg, f"{tool_name} on {bad!r} returned non-security error: {err_msg!r}"
            # Never leak outside host paths or secret contents
            assert str(outside) not in err_msg
            assert str(sibling) not in err_msg
            assert "NEVER_LEAK_OUTSIDE_TOKEN" not in err_msg
            assert "SUPER_SECRET_ENV" not in err_msg
            assert "VAULT_SECRET" not in err_msg


def test_security_dos_bounds_and_lru_session_eviction(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ok.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (repo / "huge.py").write_text("x = 1\n" * (MAX_FILE_BYTES // 5), encoding="utf-8")
    (repo / "binary.py").write_bytes(b"\x00\x01\x02binary\x00data")

    srv = PrismMCPServer(allowed_roots=[str(repo)], max_sessions=3)

    # Oversized file refused
    r_huge = srv.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": ["huge.py"]}}}
    )
    p_huge, err_huge = _tool_payload(r_huge)  # type: ignore[arg-type]
    assert err_huge is True and "size limit" in p_huge["error"]

    # Binary file refused
    r_bin = srv.handle_message(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": ["binary.py"]}}}
    )
    p_bin, err_bin = _tool_payload(r_bin)  # type: ignore[arg-type]
    assert err_bin is True and "Binary" in p_bin["error"]

    # File count limit refused
    r_many = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "prism_skeleton", "arguments": {"paths": ["ok.py"] * (MAX_FILES_PER_CALL + 1)}},
        }
    )
    p_many, err_many = _tool_payload(r_many)  # type: ignore[arg-type]
    assert err_many is True and "Too many files" in p_many["error"]

    # Bare string `paths` and boolean `max_tokens` rejected
    for bad_args in ({"paths": "ok.py"}, {"paths": ["ok.py"], "max_tokens": True}):
        r_bad = srv.handle_message(
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": bad_args}}
        )
        _, is_err = _tool_payload(r_bad)  # type: ignore[arg-type]
        assert is_err is True

    # LRU session eviction (max_sessions=3)
    for sid in ("s1", "s2", "s3"):
        out = srv.tool_prism_session({"op": "start", "session_id": sid, "paths": ["ok.py"]})
        assert out["ok"] is True
    # Touch s1 so s2 becomes the LRU victim
    srv.tool_prism_session({"op": "status", "session_id": "s1"})
    out4 = srv.tool_prism_session({"op": "start", "session_id": "s4", "paths": ["ok.py"]})
    assert out4["evicted_session_id"] == "s2"
    status_all = srv.tool_prism_session({"op": "status"})
    assert [s["session_id"] for s in status_all["sessions"]] == ["s3", "s1", "s4"]


def test_multi_root_env_and_cli_precedence(tmp_path: Path) -> None:
    root_a = tmp_path / "alpha"
    root_b = tmp_path / "beta"
    root_a.mkdir()
    root_b.mkdir()
    (root_a / "a.py").write_text("def from_alpha():\n    return 'a'\n", encoding="utf-8")
    (root_b / "b.py").write_text("def from_beta():\n    return 'b'\n", encoding="utf-8")

    # PRISM_ALLOWED_ROOTS with colon-separated roots
    env_roots = f"{root_a}{os.pathsep}{root_b}"
    srv = PrismMCPServer(env={"PRISM_ALLOWED_ROOTS": env_roots})
    skel = srv.tool_prism_skeleton({"paths": ["a.py", "b.py"]})
    assert skel["files"] == ["alpha/a.py", "beta/b.py"]
    hyd = srv.tool_prism_hydrate({"path": "beta/b.py", "event_ids": ["beta/b.py::from_beta"]})
    assert len(hyd["spans"]) == 1 and "return 'b'" in hyd["spans"][0]["source"]

    # Explicit --root overrides PRISM_ALLOWED_ROOTS (confinement to alpha only)
    msgs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "prism_skeleton", "arguments": {"paths": [str(root_b / "b.py")]}},
        }
    ]
    resps, _, rc = _run_stdio_session(msgs, roots=[str(root_a)], extra_env={"PRISM_ALLOWED_ROOTS": env_roots})
    assert rc == 0
    payload, is_err = _tool_payload(resps[0])
    assert is_err is True and "Access denied" in payload["error"]


# ---------------------------------------------------------------------------
# 4. Zero-Dependency Isolation & Exact lab.spectrum Numeric Parity
# ---------------------------------------------------------------------------


def test_mcp_server_zero_deps_with_numpy_scipy_lab_blocked(tmp_path: Path) -> None:
    repo = tmp_path / "zero_dep_repo"
    repo.mkdir()
    (repo / "demo.py").write_text(SAMPLE_PY, encoding="utf-8")
    (repo / "demo.hpp").write_text(SAMPLE_CPP, encoding="utf-8")
    (repo / "doc.md").write_text(SAMPLE_MD, encoding="utf-8")

    code = f"""
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split('.')[0]
        if root in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError(f'{{root}} is blocked')
        return None
sys.meta_path.insert(0, _BlockThirdParty())

from prism.mcp_server import PrismMCPServer
srv = PrismMCPServer(allowed_roots=[{str(repo)!r}])
sk = srv.tool_prism_skeleton({{"paths": ["demo.py", "demo.hpp"]}})
assert sk["ok"] and sk["skeleton_tokens"] > 0
hy = srv.tool_prism_hydrate({{"path": "demo.py", "event_ids": ["demo.py::compute_subtotal"]}})
assert hy["ok"] and len(hy["spans"]) == 1
st = srv.tool_prism_session({{"op": "start", "paths": ["demo.py"]}})
dl = srv.tool_prism_session({{"op": "delta", "session_id": st["session_id"], "note": "ok"}})
assert dl["prefix_intact"] is True
srv.tool_prism_session({{"op": "close", "session_id": st["session_id"]}})
sp = srv.tool_prism_spectrum({{"paths": ["demo.py", "demo.hpp", "doc.md"]}})
assert sp["ok"] and sp["engine"] == "prism.stdlib"
assert sp["totals"]["shannon_entropy_h"] > 0.0
pk = srv.tool_prism_packet({{"paths": ["demo.py", "doc.md"], "task": "check tax", "budget_tokens": 300}})
assert pk["ok"] and "# PRISM PACKET FOOTER |" in pk["packet"]
print("MCP_ZERO_DEP_OK")
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "MCP_ZERO_DEP_OK" in proc.stdout


def test_stdlib_spectrum_matches_lab_spectrum_exactly() -> None:
    lab_spectrum = pytest.importorskip("lab.spectrum")
    for path_label, sample in (
        ("src/pricing.py", SAMPLE_PY),
        ("include/route_core.hpp", SAMPLE_CPP),
        ("README.md", SAMPLE_MD),
    ):
        std = _stdlib_assess_spectrum(sample, path_label)
        rr = lab_spectrum.assess_rework_risk(sample, path=path_label)
        assert std["semantic_tokens"] == rr.semantic_tokens
        assert std["bnd_pct"] == round(rr.bnd_share * 100.0, 1)
        assert std["rework_risk_r"] == rr.rework_ratio
        assert std["risk_score"] == rr.risk_score
        assert std["risk_tier"] == rr.risk_tier
        assert std["est_rework_prob"] == rr.est_rework_prob
        assert std["recommended_preset"] == rr.recommended_preset
        assert std["pole_shares"] == dict(rr.pole_shares)
