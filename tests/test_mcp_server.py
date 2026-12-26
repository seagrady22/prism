"""Comprehensive end-to-end, schema-BND, zero-dep, and Blue-Team security tests for `prism.mcp_server`."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

from prism.mcp_server import (
    DEFAULT_PASSTHROUGH_BELOW_TOKENS,
    DEFAULT_SKELETON_MAX_TOKENS,
    LARGE_CONTAINER_TOKENS,
    MAX_FILE_BYTES,
    MAX_FILES_PER_CALL,
    SERVER_NAME,
    TOOL_DEFINITIONS,
    PrismMCPServer,
    SecurityError,
    _drive_path,
    _on_another_host,
    _resolve_roots,
    _stdlib_assess_spectrum,
    serve_stdio,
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

namespace geo_demo {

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

}  // namespace geo_demo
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
        encoding="utf-8",
        cwd=str(cwd or PRISM_ROOT),
        env=env,
        timeout=20,
        check=False,
    )

    responses: list[dict[str, Any]] = []
    stdout_lines = proc.stdout[:-1].split("\n") if proc.stdout.endswith("\n") else (proc.stdout.split("\n") if proc.stdout else [])
    for raw_line in stdout_lines:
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
        "prism_log",
        "prism_binary",
    ]
    assert len(TOOL_DEFINITIONS) == 7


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
                    "event_ids": ["include/route_core.hpp::geo_demo.RouteAccumulator.add_point"],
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
                    "focus_cue_ids": ["include/route_core.hpp::geo_demo.squared_distance"],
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

    # 4. prism_skeleton (band_gains triggers skeleton mode; redundant event_ids array omitted by default)
    skel_data, is_err = _tool_payload(responses[3])
    assert not is_err and skel_data["ok"] is True
    assert skel_data["mode"] == "skeleton"
    assert skel_data["files"] == ["src/pricing.py", "include/route_core.hpp"]
    assert skel_data["raw_tokens"] > 0 and skel_data["skeleton_tokens"] > 0
    assert "event_ids" not in skel_data
    assert "## src/pricing.py" in skel_data["skeleton"]
    assert "::compute_invoice_total" in skel_data["skeleton"]
    assert "## include/route_core.hpp" in skel_data["skeleton"]
    assert "::geo_demo.RouteAccumulator.add_point" in skel_data["skeleton"]
    assert "# PRISM SKELETON:" in skel_data["skeleton"]

    # 5. prism_hydrate Python — byte-exact check
    hyd_py, is_err = _tool_payload(responses[4])
    assert not is_err and hyd_py["ok"] is True and hyd_py["partial"] is False
    assert len(hyd_py["spans"]) == 1
    sp_py = hyd_py["spans"][0]
    expected_py = "\n".join(SAMPLE_PY.splitlines()[sp_py["start_line"] - 1 : sp_py["end_line"]])
    assert sp_py["source"] == expected_py
    assert "def compute_invoice_total" in sp_py["source"]

    # 6. prism_hydrate C++ — byte-exact check
    hyd_cpp, is_err = _tool_payload(responses[5])
    assert not is_err and hyd_cpp["ok"] is True and len(hyd_cpp["spans"]) == 1
    sp_cpp = hyd_cpp["spans"][0]
    expected_cpp = "\n".join(SAMPLE_CPP.splitlines()[sp_cpp["start_line"] - 1 : sp_cpp["end_line"]])
    assert sp_cpp["source"] == expected_cpp
    assert "void add_point" in sp_cpp["source"]

    # 7-10. prism_session start -> delta -> status -> close (delta omits prompt_text by default!)
    s_start, is_err = _tool_payload(responses[6])
    assert not is_err and s_start["session_id"] == "sess_demo"
    assert s_start["turn_index"] == 1 and s_start["prefix_intact"] is True
    assert s_start["stale"] is False and s_start["stale_files"] == []

    s_delta, is_err = _tool_payload(responses[7])
    assert not is_err and s_delta["turn_index"] == 2
    assert s_delta["prefix_intact"] is True
    assert s_delta["prefix_sha256"] == s_start["prefix_sha256"]
    assert "prompt_text" not in s_delta
    assert "cache_savings_ratio" not in s_delta
    assert s_delta["stale"] is False and s_delta["stale_files"] == []
    assert "+FOCUS_CUE" in s_delta["delta_text"]
    assert "+DELTA_NOTE" in s_delta["delta_text"]

    s_status, is_err = _tool_payload(responses[8])
    assert not is_err and s_status["turn_index"] == 2 and s_status["cache_hits"] == 1
    assert s_status["stale"] is False and s_status["stale_files"] == []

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
    assert "event_ids" not in pkt
    assert isinstance(pkt["omitted_event_ids"], list)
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


@pytest.mark.skipif(os.name != "nt", reason="only Windows has drives")
def test_a_drive_path_is_understood_however_it_is_spelled(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (repo / ".env").write_text("KEY=1\n", encoding="utf-8")
    (tmp_path / "outside.py").write_text("x = 1\n", encoding="utf-8")

    def spellings(path: Path) -> list[str]:
        drive, rest = path.drive, str(path)[2:]
        bash = f"/{drive[0].lower()}{rest}".replace("\\", "/")  # what `pwd` prints in Git Bash
        return [str(path), path.as_posix(), bash, bash.replace(f"/{drive[0].lower()}/", f"/{drive[0].upper()}/", 1), "\\\\?\\" + str(path)]

    for root in spellings(repo):
        srv = PrismMCPServer(allowed_roots=[root])
        for path in spellings(repo / "app.py"):
            assert srv._resolve_allowed_file(path)[0] == "app.py", (root, path)
        for refused in (*spellings(repo / ".env"), *spellings(tmp_path / "outside.py")):
            with pytest.raises(SecurityError):
                srv._resolve_allowed_file(refused)


@pytest.mark.skipif(os.name != "nt", reason="only Windows reaches another host through a path")
def test_a_network_path_is_refused_before_it_is_looked_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    looked_up: list[str] = []
    monkeypatch.setattr(os.path, "realpath", lambda path, **_: looked_up.append(str(path)) or str(path))
    for path in (r"\\host.invalid\share\x.py", "//host.invalid/share/x.py", "//host.invalid/share", r"\/host.invalid/share\x.py",
                 r"\\host.invalid", r"\\?\UNC\host.invalid\share\x.py", "//?/UNC/host.invalid/share/x.py", r"\\.\UNC\host.invalid\share\x.py",
                 r"\??\UNC\host.invalid\share\x.py", r"\\?\GLOBALROOT\Device\Mup\host.invalid\share\x.py"):
        for call in (lambda: srv.tool_prism_skeleton({"paths": [path]}), lambda: srv.tool_prism_packet({"paths": ["app.py", path], "task": "t"}),
                     lambda: srv.tool_prism_binary({"path": path})):
            with pytest.raises(SecurityError, match="escapes allowed roots"):
                call()
    assert [path for path in looked_up if "host.invalid" in path] == []

    # A repository that is itself on a share, such as one inside WSL, can still be read.
    roots = [r"\\wsl.localhost\Ubuntu\home\me\repo"]
    assert not _on_another_host(r"\\WSL.localhost\ubuntu\home\me\repo\app.py", roots)
    assert not _on_another_host("//wsl.localhost/Ubuntu/home/me/repo/app.py", roots)
    for local in (r"C:\repo\app.py", r"\\?\C:\repo\app.py", "//./c:/repo/app.py", "app.py", "/app.py"):
        assert not _on_another_host(local, roots)
    assert _on_another_host(r"\\wsl.localhost.evil\Ubuntu\home\me\repo\app.py", roots)


def test_windows_drive_and_unc_guards_cross_platform() -> None:
    # Git Bash drive roots (with or without trailing slash) and extended drive paths
    assert _drive_path("/c", windows=True) == "c:/"
    assert _drive_path("/c/", windows=True) == "c:/"
    assert _drive_path("/c/repo/app.py", windows=True) == "c:/repo/app.py"
    assert _drive_path(r"\\?\C:\repo\app.py", windows=True) == r"C:\repo\app.py"
    # Raw volume device paths without a backslash after ':' are NOT unwrapped or exempted
    assert _drive_path(r"\\.\C:", windows=True) == r"\\.\C:"
    assert _on_another_host(r"\\.\C:", [r"C:\repo"], windows=True) is True
    assert _on_another_host(r"\\host.invalid", [r"C:\repo"], windows=True) is True
    assert _on_another_host(r"\\?\UNC\host.invalid\share\a.py", [r"C:\repo"], windows=True) is True
    assert _on_another_host(r"\\?\C:\repo\app.py", [r"C:\repo"], windows=True) is False
    assert _on_another_host(r"\\WSL.localhost\ubuntu\home\me\repo\app.py", [r"\\wsl.localhost\Ubuntu\home\me\repo"], windows=True) is False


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


# ---------------------------------------------------------------------------
# 5. Production Hardenings & P0 Regression Guards (Passthrough, Staleness,
#    TSX/JSX, Large MD TOC, C++ Short Names, Container Guard, Packet Ranking,
#    Multi-Root Symlink SecurityError, bin/peek.py Data Deny-List, Skill)
# ---------------------------------------------------------------------------


def _make_large_py(num_funcs: int = 28) -> str:
    parts = ['"""Large synthetic module (> 400 tokens)."""\n']
    for i in range(num_funcs):
        parts.append(
            f"def worker_fn_{i}(alpha: int, beta: int) -> int:\n"
            f'    """Compute weighted step {i} for reconciliation."""\n'
            f"    acc = alpha * {i + 2} + beta\n"
            f"    if acc < 0:\n"
            f"        return -acc\n"
            f"    return acc + {i}\n\n"
        )
    return "".join(parts)


def test_auto_raw_passthrough_floor_in_skeleton_and_packet(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    tiny = repo / "tiny.py"
    tiny.write_text(SAMPLE_PY, encoding="utf-8", newline="\n")  # ~190 tokens (<= 400 floor)
    big = repo / "big.py"
    big.write_text(_make_large_py(30), encoding="utf-8")  # > 1,000 tokens

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # 1. Single small file -> true unity-gain raw_passthrough in prism_skeleton (zero N| bloat)
    sk_tiny = srv.tool_prism_skeleton({"paths": ["tiny.py"]})
    assert sk_tiny["ok"] is True
    assert sk_tiny["mode"] == "raw_passthrough"
    assert sk_tiny["raw_passthrough_files"] == ["tiny.py"]
    assert f"# PRISM RAW PASSTHROUGH: tiny.py (L1-L{len(SAMPLE_PY.splitlines())}," in sk_tiny["skeleton"]
    assert "1| " not in sk_tiny["skeleton"] and "2| " not in sk_tiny["skeleton"]
    assert SAMPLE_PY.rstrip("\n") in sk_tiny["skeleton"]
    assert sk_tiny["skeleton_tokens"] <= sk_tiny["raw_tokens"] + 20

    # 2. passthrough_below_tokens=0 disables auto-passthrough
    sk_forced = srv.tool_prism_skeleton({"paths": ["tiny.py"], "passthrough_below_tokens": 0})
    assert sk_forced["mode"] == "skeleton"
    assert sk_forced["raw_passthrough_files"] == []
    assert "# PRISM SKELETON:" in sk_forced["skeleton"]

    # 3. Single small file -> raw_passthrough in prism_packet (still preserves packet footer)
    pk_tiny = srv.tool_prism_packet({"paths": ["tiny.py"], "task": "check invoice tax"})
    assert pk_tiny["ok"] is True
    assert pk_tiny["mode"] == "raw_passthrough"
    assert pk_tiny["raw_passthrough_files"] == ["tiny.py"]
    assert "# PRISM RAW PASSTHROUGH: tiny.py (L1-" in pk_tiny["packet"]
    assert "1| " not in pk_tiny["packet"]
    assert "# PRISM PACKET FOOTER |" in pk_tiny["packet"]

    # 4. Mixed large + small files:
    #    - prism_skeleton without task stays mixed (small file passes raw, large file skeletonized)
    sk_mix = srv.tool_prism_skeleton({"paths": ["big.py", "tiny.py"]})
    assert sk_mix["mode"] == "mixed"
    assert sk_mix["raw_passthrough_files"] == ["tiny.py"]
    assert "# PRISM SKELETON:" in sk_mix["skeleton"]
    assert "# PRISM RAW PASSTHROUGH: tiny.py" in sk_mix["skeleton"]

    #    - prism_packet (always has task, len(files) > 1) engages shared-bus ducking across all files
    pk_mix = srv.tool_prism_packet({"paths": ["big.py", "tiny.py"], "task": "reconcile worker_fn_3 and invoice tax"})
    assert pk_mix["mode"] == "skeleton"
    assert pk_mix["raw_passthrough_files"] == []
    assert pk_mix["packet_tokens"] < pk_mix["raw_tokens"]
    assert "## big.py" in pk_mix["packet"]
    assert "::worker_fn_3" in pk_mix["packet"]
    assert "## tiny.py" in pk_mix["packet"]
    assert "::compute_invoice_total" in pk_mix["packet"]


def test_unity_passthrough_and_shared_bus_sidechain_ducking_on_small_file_batches(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)

    # 5 cohesive small Python files (~200 tok each, all <= 400 floor, ~1,000 tok total < default max_tokens)
    (repo / "pkg" / "pricing.py").write_text(SAMPLE_PY, encoding="utf-8", newline="\n")
    siblings: list[str] = ["pkg/pricing.py"]
    for mod, domain in (
        ("weather", "forecast"),
        ("shipping", "freight"),
        ("inventory", "warehouse"),
        ("telemetry", "beacon"),
    ):
        src = (
            f'"""Module for {domain} processing and reporting."""\n'
            "from dataclasses import dataclass\n\n"
            f"DEFAULT_{domain.upper()}_LIMIT = 250\n\n"
            "@dataclass(frozen=True)\n"
            f"class {domain.title()}Record:\n"
            "    code: str\n"
            "    weight: float\n"
            "    region: str\n\n"
            f"def normalize_{domain}_records(records: list[{domain.title()}Record]) -> list[{domain.title()}Record]:\n"
            f'    """Filter out invalid {domain} entries and sort by region code."""\n'
            "    valid = [r for r in records if r.weight > 0 and r.code.strip()]\n"
            "    valid.sort(key=lambda r: (r.region, r.code))\n"
            "    return valid\n\n"
            f"def summarize_{domain}_batch(records: list[{domain.title()}Record]) -> dict[str, float]:\n"
            f'    """Aggregate accumulated weight per region for a {domain} batch."""\n'
            "    acc: dict[str, float] = {}\n"
            f"    for rec in normalize_{domain}_records(records):\n"
            "        acc[rec.region] = acc.get(rec.region, 0.0) + rec.weight\n"
            "    return acc\n"
        )
        rel = f"pkg/{mod}.py"
        (repo / rel).write_text(src, encoding="utf-8")
        siblings.append(rel)

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # (a) Single small file (<= 400 tok, even WITH a task) -> unity raw_passthrough, zero N| bloat
    sk_single = srv.tool_prism_skeleton(
        {"paths": ["pkg/pricing.py"], "task": "audit compute_invoice_total sales tax discount"}
    )
    assert sk_single["ok"] is True
    assert sk_single["mode"] == "raw_passthrough"
    assert sk_single["raw_passthrough_files"] == ["pkg/pricing.py"]
    assert sk_single["raw_tokens"] <= DEFAULT_PASSTHROUGH_BELOW_TOKENS
    assert sk_single["skeleton_tokens"] <= sk_single["raw_tokens"] + 20
    assert "1| " not in sk_single["skeleton"]
    assert f"# PRISM RAW PASSTHROUGH: pkg/pricing.py (L1-L{len(SAMPLE_PY.splitlines())}," in sk_single["skeleton"]
    assert SAMPLE_PY.rstrip("\n") in sk_single["skeleton"]

    # (b) Multi-file batch of 5 small files WITH targeted task -> shared-bus sidechain ducking engages!
    sk_bus = srv.tool_prism_skeleton(
        {"paths": siblings, "task": "audit compute_invoice_total sales tax discount"}
    )
    assert sk_bus["ok"] is True
    assert sk_bus["mode"] == "skeleton"
    assert sk_bus["raw_passthrough_files"] == []
    assert sk_bus["sidechain_active"] is True
    assert sk_bus["raw_tokens"] < DEFAULT_SKELETON_MAX_TOKENS
    assert sk_bus["skeleton_tokens"] < sk_bus["raw_tokens"]
    assert sk_bus["compression_ratio"] > 1.3
    # On-task symbol kept [full] with its implementation visible; unrelated small siblings ducked to [addr]
    assert "## pkg/pricing.py" in sk_bus["skeleton"]
    assert "[MODEL:full] ::compute_invoice_total" in sk_bus["skeleton"]
    assert "tax = round(net * TAX_RATE)" in sk_bus["skeleton"]
    assert sk_bus["events_summary"]["addr"] >= 15
    assert "## pkg/weather.py" in sk_bus["skeleton"]
    assert "[MODEL:addr] ::summarize_forecast_batch" in sk_bus["skeleton"]
    assert "## pkg/telemetry.py" in sk_bus["skeleton"]
    assert "[MODEL:addr] ::summarize_beacon_batch" in sk_bus["skeleton"]
    assert "acc[rec.region] = acc.get(rec.region, 0.0) + rec.weight" not in sk_bus["skeleton"]

    # prism_packet on the same 5-file batch ALSO engages shared-bus ducking instead of raw-dumping siblings
    pk_bus = srv.tool_prism_packet(
        {"paths": siblings, "task": "audit compute_invoice_total sales tax discount"}
    )
    assert pk_bus["ok"] is True
    assert pk_bus["mode"] == "skeleton"
    assert pk_bus["raw_passthrough_files"] == []
    assert pk_bus["packet_tokens"] < pk_bus["raw_tokens"]
    assert "## pkg/pricing.py" in pk_bus["packet"]
    assert "[MODEL:full] ::compute_invoice_total" in pk_bus["packet"]
    assert "## pkg/shipping.py" in pk_bus["packet"]
    assert "[MODEL:addr] ::summarize_freight_batch" in pk_bus["packet"]

    # Tight budget on shared-bus packet demotes gracefully without hard-clipping
    pk_tight = srv.tool_prism_packet(
        {"paths": siblings, "task": "audit compute_invoice_total sales tax discount", "budget_tokens": 260}
    )
    assert pk_tight["ok"] is True
    assert pk_tight["packet_tokens"] <= 260
    assert "## pkg/pricing.py" in pk_tight["packet"]
    assert "::compute_invoice_total" in pk_tight["packet"]
    assert "... [clipped to budget]" not in pk_tight["packet"]

    # (c) Multi-file batch of 5 small files WITHOUT task/sidechain/band_gains under max_tokens -> raw passthrough
    sk_raw_batch = srv.tool_prism_skeleton({"paths": siblings})
    assert sk_raw_batch["ok"] is True
    assert sk_raw_batch["mode"] == "raw_passthrough"
    assert sk_raw_batch["raw_passthrough_files"] == siblings
    assert sk_raw_batch["sidechain_active"] is False
    assert "1| " not in sk_raw_batch["skeleton"]
    assert "# PRISM RAW PASSTHROUGH: pkg/pricing.py (L1-" in sk_raw_batch["skeleton"]
    assert "# PRISM RAW PASSTHROUGH: pkg/telemetry.py (L1-" in sk_raw_batch["skeleton"]
    assert sk_raw_batch["skeleton_tokens"] <= sk_raw_batch["raw_tokens"] + 20 * len(siblings)


def test_tsx_exact_hydration_and_jsx_low_ratio_safeguard_note(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "ui").mkdir(parents=True)
    tsx_src = (
        'import Link from "next/link";\n'
        'import { type FuelContract } from "@/lib/api";\n\n'
        "/** Fuel escalation contract cards. */\n\n"
        "function money(n: number | null) {\n"
        '  if (n == null) return "—";\n'
        "  return `$${n.toFixed(4)}`;\n"
        "}\n\n"
        "function Standing({ c }: { c: FuelContract }) {\n"
        "  const room = c.headroom ?? 0;\n"
        "  const near = room <= 0.25;\n"
        "  return (\n"
        "    <p\n"
        "      className={`mt-3 rounded border px-3 py-2 text-sm ${\n"
        '        near ? "border-amber-300 bg-amber-50" : "border-gray-200 bg-gray-50"\n'
        "      }`}\n"
        "    >\n"
        "      Today's room: <span>{money(room)}</span> before escalation starts.\n"
        "    </p>\n"
        "  );\n"
        "}\n\n"
        "function Card({ c }: { c: FuelContract }) {\n"
        "  return (\n"
        '    <div className="rounded-lg border p-4 shadow-sm">\n'
        "      <h4>{c.job} — {c.name}</h4>\n"
        "      <Standing c={c} />\n"
        + "".join(f'      <p className="text-sm text-gray-600">Detail row {i}: {{c.notes[{i}]}}</p>\n' for i in range(18))
        + "    </div>\n"
        "  );\n"
        "}\n\n"
        "function Group({\n"
        "  title,\n"
        "  items,\n"
        "}: {\n"
        "  title: string;\n"
        "  items: FuelContract[];\n"
        "}) {\n"
        "  if (items.length === 0) return null;\n"
        "  return (\n"
        '    <section className="mt-8">\n'
        '      <h3>{title.replace(/\\.$/, "")} ({items.length})</h3>\n'
        "      {items.map((c) => (\n"
        "        <Card key={c.job} c={c} />\n"
        "      ))}\n"
        "    </section>\n"
        "  );\n"
        "}\n"
    )
    tsx_file = repo / "ui" / "FuelContracts.tsx"
    tsx_file.write_text(tsx_src, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    sk = srv.tool_prism_skeleton({"paths": ["ui/FuelContracts.tsx"]})
    assert sk["mode"] == "skeleton"
    assert "note" in sk and "prism_hydrate" in sk["note"] and "JSX" in sk["note"]

    # Byte-exact hydration on destructured typed props — NEVER 1-line truncated stubs!
    hy = srv.tool_prism_hydrate({"path": "ui/FuelContracts.tsx", "event_ids": ["Standing", "Card", "Group", "money"]})
    assert hy["ok"] is True and hy["partial"] is False and len(hy["spans"]) == 4
    lines = tsx_src.splitlines()
    by_name = {sp["event_id"].split("::", 1)[1]: sp for sp in hy["spans"]}
    for name in ("Standing", "Card", "Group", "money"):
        sp = by_name[name]
        assert sp["end_line"] > sp["start_line"] + 2
        assert sp["source"] == "\n".join(lines[sp["start_line"] - 1 : sp["end_line"]])
    assert "</p>" in by_name["Standing"]["source"]
    assert "<Standing c={c} />" in by_name["Card"]["source"]
    assert "</section>" in by_name["Group"]["source"]

    # Low-compression non-JSX file (ratio < 1.2) also emits safeguard note when forced to skeleton
    short_py = repo / "short.py"
    short_py.write_text("def a():\n    return 1\n", encoding="utf-8")
    sk_low = srv.tool_prism_skeleton({"paths": ["short.py"], "passthrough_below_tokens": 0})
    assert sk_low["compression_ratio"] < 1.2
    assert "note" in sk_low and "prism_hydrate" in sk_low["note"]


def test_large_markdown_toc_and_default_max_tokens_cap(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    sections = ["# Accounts Payable Playbook\n\nOverview paragraph.\n\n"]
    for i in range(45):
        sections.append(
            f"## Section {i}: Vendor Audit Rule {i}\n\n"
            + (f"Detailed AP reconciliation evidence line {i} covering ERP invoices and ledger entries.\n" * 14)
            + "\n"
        )
    big_md = repo / "docs" / "ap.md"
    big_md.write_text("".join(sections), encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    sk = srv.tool_prism_skeleton({"paths": ["docs/ap.md"]})
    assert sk["ok"] is True
    assert sk["raw_tokens"] > 10_000
    assert sk["skeleton_tokens"] <= DEFAULT_SKELETON_MAX_TOKENS
    assert sk["events_summary"]["full"] == 0, "Large Markdown without task must render as headings-only TOC"
    assert "note" in sk and "headings-only TOC" in sk["note"]
    assert "## docs/ap.md" in sk["skeleton"]
    assert "#section-10-vendor-audit-rule-10" in sk["skeleton"]


def test_prism_session_staleness_detection_and_o1_delta(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    mod = repo / "pricing.py"
    mod.write_text(_make_large_py(12), encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    s1 = srv.tool_prism_session({"op": "start", "session_id": "stale_test", "paths": ["pricing.py"], "task": "audit"})
    assert s1["ok"] is True and s1["stale"] is False and s1["stale_files"] == []
    assert "prompt_text" in s1

    # Fresh delta omits prompt_text by default (no O(T^2) bloat!) and reports stale=False
    d1 = srv.tool_prism_session({"op": "delta", "session_id": "stale_test", "hydrate_ids": ["worker_fn_1"], "note": "step 1"})
    assert d1["ok"] is True and d1["stale"] is False and d1["stale_files"] == []
    assert "prompt_text" not in d1
    assert "cache_savings_ratio" not in d1
    assert "stale_warning" not in d1
    assert "worker_fn_1" in d1["delta_text"]

    # Modify file on disk -> BOTH status and delta detect staleness with actionable guidance!
    mod.write_text(_make_large_py(12) + "\n# modified on disk\ndef added_later():\n    return 42\n", encoding="utf-8")

    st_one = srv.tool_prism_session({"op": "status", "session_id": "stale_test"})
    assert st_one["stale"] is True
    assert st_one["stale_files"] == ["pricing.py"]
    assert "re-start session or prism_hydrate before editing" in st_one["stale_warning"]

    st_all = srv.tool_prism_session({"op": "status"})
    assert st_all["sessions"][0]["stale"] is True
    assert st_all["sessions"][0]["stale_files"] == ["pricing.py"]

    d2 = srv.tool_prism_session(
        {
            "op": "delta",
            "session_id": "stale_test",
            "note": "after edit",
            "include_full_prompt": True,
        }
    )
    assert d2["prefix_intact"] is True
    assert d2["stale"] is True
    assert d2["stale_files"] == ["pricing.py"]
    assert "re-start session or prism_hydrate before editing" in d2["stale_warning"]
    assert d2["prompt_text"].startswith(s1["prompt_text"])

    # Deleting the file also flags staleness cleanly without crashing
    mod.unlink()
    st_del = srv.tool_prism_session({"op": "status", "session_id": "stale_test"})
    assert st_del["stale"] is True and st_del["stale_files"] == ["pricing.py"]


def test_prism_hydrate_cpp_short_names_missing_ids_and_large_container_guard(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "include").mkdir(parents=True)
    # Build a C++ namespace > 3,000 tokens with many child functions
    fn_blocks = [
        "#pragma once\n#include <cstdint>\n\nnamespace geo::route_math {\n\n",
        "inline int find_silences(int n) noexcept {\n    return n * 2;\n}\n\n",
    ]
    for i in range(60):
        fn_blocks.append(
            f"// Detailed route processing helper number {i} for GPS geometry and drift clamping.\n"
            f"inline double compute_segment_metric_{i}(double lat_a, double lon_a, double lat_b, double lon_b) noexcept {{\n"
            f"    const double dlat = (lat_b - lat_a) * {i + 1}.25;\n"
            f"    const double dlon = (lon_b - lon_a) * {i + 2}.50;\n"
            f"    return dlat * dlat + dlon * dlon;\n"
            f"}}\n\n"
        )
    fn_blocks.append("}  // namespace geo::route_math\n")
    hpp_src = "".join(fn_blocks)
    (repo / "include" / "route_core.hpp").write_text(hpp_src, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # 1. Unqualified C++ short name resolves cleanly + huge namespace is guarded by default!
    res = srv.tool_prism_hydrate(
        {
            "path": "include/route_core.hpp",
            "event_ids": ["find_silences", "geo.route_math"],
        }
    )
    assert res["ok"] is True and res["partial"] is False
    assert len(res["spans"]) == 1
    assert res["spans"][0]["event_id"] == "include/route_core.hpp::geo.route_math.find_silences"
    assert "return n * 2;" in res["spans"][0]["source"]
    assert len(res["guarded_containers"]) == 1
    gc = res["guarded_containers"][0]
    assert gc["event_id"] == "include/route_core.hpp::geo.route_math"
    assert gc["tokens"] > LARGE_CONTAINER_TOKENS
    assert gc["child_count"] >= 60
    assert "include/route_core.hpp::geo.route_math.find_silences" in gc["child_event_ids"]

    # 2. allow_large=True explicitly hydrates the whole container byte-exact
    res_big = srv.tool_prism_hydrate(
        {
            "path": "include/route_core.hpp",
            "event_ids": ["geo.route_math"],
            "allow_large": True,
        }
    )
    assert res_big["ok"] is True and len(res_big["spans"]) == 1
    assert res_big["spans"][0]["tokens"] > LARGE_CONTAINER_TOKENS
    assert "guarded_containers" not in res_big

    # 3. Partial match sets partial=True and surfaces missing_ids + available_event_ids
    res_part = srv.tool_prism_hydrate(
        {
            "path": "include/route_core.hpp",
            "event_ids": ["find_silences", "does_not_exist"],
        }
    )
    assert res_part["ok"] is True and res_part["partial"] is True
    assert res_part["missing_ids"] == ["does_not_exist"]
    assert "available_event_ids" in res_part

    # 4. Zero matched IDs returns ok=False AND JSON-RPC isError=True
    rpc_miss = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 77,
            "method": "tools/call",
            "params": {
                "name": "prism_hydrate",
                "arguments": {"path": "include/route_core.hpp", "event_ids": ["nonexistent_fn"]},
            },
        }
    )
    assert rpc_miss is not None
    miss_payload, is_err = _tool_payload(rpc_miss)
    assert is_err is True and miss_payload["ok"] is False
    assert miss_payload["missing_ids"] == ["nonexistent_fn"]
    assert "available_event_ids" in miss_payload


def test_prism_packet_task_first_ranking_omitted_ids_and_min_budget_refusal(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    py_lines = ['"""GPS route thinning module."""\n']
    for i in range(20):
        py_lines.append(f"CONST_PAD_{i} = {i}.123456\n")
    py_lines.append(
        "\ndef thin_route(points):\n"
        '    """Thin GPS route fixes using Douglas-Peucker distance tolerance."""\n'
        "    return [p for idx, p in enumerate(points) if idx % 2 == 0]\n\n"
    )
    py_lines.append(_make_large_py(15))
    (repo / "route.py").write_text("".join(py_lines), encoding="utf-8")

    cpp_lines = ["#pragma once\nnamespace gps {\n"]
    for i in range(15):
        cpp_lines.append(f"constexpr double kConst{i} = {i}.5;\n")
    cpp_lines.append(
        "inline int thin_fixes(int count) noexcept {\n"
        "    return count / 2;\n"
        "}\n"
        "inline int find_silences(int gap) noexcept {\n"
        "    return gap > 300 ? 1 : 0;\n"
        "}\n"
    )
    for i in range(15):
        cpp_lines.append(f"inline double unrelated_math_{i}(double x) noexcept {{ return x + {i}.0; }}\n")
    cpp_lines.append("} // namespace gps\n")
    (repo / "route_core.hpp").write_text("".join(cpp_lines), encoding="utf-8")

    md_sections = ["# Working Agreement\n\n## Safety Rules\n\nNever bypass bin/peek.py or delete without owner go.\n\n"]
    for i in range(10):
        md_sections.append(f"## Misc Process Note {i}\n\n" + ("Routine process note details.\n" * 12) + "\n")
    (repo / "AGENTS.md").write_text("".join(md_sections), encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    pkt = srv.tool_prism_packet(
        {
            "paths": ["route.py", "route_core.hpp", "AGENTS.md"],
            "task": "Compare Python thin_route and C++ thin_fixes GPS route thinning and verify AGENTS.md safety rules",
            "budget_tokens": 550,
            "passthrough_below_tokens": 0,
        }
    )
    assert pkt["ok"] is True
    assert pkt["packet_tokens"] <= 550
    assert "## route.py" in pkt["packet"]
    assert "::thin_route" in pkt["packet"]
    assert "## route_core.hpp" in pkt["packet"]
    assert "::gps.thin_fixes" in pkt["packet"]
    assert "## AGENTS.md" in pkt["packet"]
    assert "#safety-rules" in pkt["packet"]
    assert pkt["omitted_events"] > 0
    assert len(pkt["omitted_event_ids"]) == min(50, pkt["omitted_events"])
    assert any("CONST_PAD_" in eid for eid in pkt["omitted_event_ids"])
    assert "event_ids" not in pkt

    # Budget too small for even 1 signature per file -> ok=False & isError=True with min_budget_tokens
    many_files: list[str] = []
    for i in range(8):
        fp = repo / f"mod_{i}.py"
        fp.write_text(_make_large_py(6), encoding="utf-8")
        many_files.append(f"mod_{i}.py")
    rpc_small = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 88,
            "method": "tools/call",
            "params": {
                "name": "prism_packet",
                "arguments": {
                    "paths": many_files,
                    "task": "inspect worker functions",
                    "budget_tokens": 128,
                },
            },
        }
    )
    assert rpc_small is not None
    small_payload, is_err = _tool_payload(rpc_small)
    assert is_err is True and small_payload["ok"] is False
    assert small_payload["min_budget_tokens"] > 128


def test_security_multi_root_symlink_escape_and_peek_data_denylist_and_pathsep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root_a = tmp_path / "alpha"
    root_b = tmp_path / "beta"
    outside = tmp_path / "outside"
    root_a.mkdir()
    root_b.mkdir()
    outside.mkdir()

    secret = outside / "secret.py"
    secret.write_text("TOKEN = 'OUTSIDE_SECRET'\n", encoding="utf-8")
    # Relative symlink in root 1 escaping outside; target does NOT exist in root 2 (#28 P2!)
    (root_a / "escape.py").symlink_to(secret)
    (root_a / "escape_dir").symlink_to(outside)

    # Raw tabular/document files that must NEVER bypass bin/peek.py PII gates
    peek_blocked = [
        "payroll.xlsx",
        "hours.xlsm",
        "legacy.xls",
        "drivers.csv",
        "export.tsv",
        "certified_payroll.pdf",
        "fleet.parquet",
        "letter.docx",
        "memo.doc",
        "nonexistent/drivers_2026.csv",
        "nonexistent/report.xlsx",
        "nonexistent/certified.pdf",
    ]
    for name in peek_blocked[:9]:
        (root_a / name).write_text("dummy\n", encoding="utf-8")
    (root_a / "innocent_csv_link.txt").symlink_to(root_a / "drivers.csv")

    srv = PrismMCPServer(allowed_roots=[str(root_a), str(root_b)])

    # 1. Multi-root symlink escape MUST raise SecurityError ("Access denied"), NEVER FileNotFoundError!
    for bad_link in ("escape.py", "alpha/escape.py", "escape_dir/secret.py", "escape_dir/missing.py"):
        with pytest.raises(SecurityError, match="Access denied"):
            srv._resolve_allowed_file(bad_link)

    # 2. All raw data/spreadsheet/PDF extensions refused across ALL 7 tools
    for bad_data in (*peek_blocked, "innocent_csv_link.txt"):
        for tool_name, args in (
            ("prism_skeleton", {"paths": [bad_data]}),
            ("prism_hydrate", {"path": bad_data, "event_ids": ["x"]}),
            ("prism_spectrum", {"paths": [bad_data]}),
            ("prism_packet", {"paths": [bad_data], "task": "probe"}),
            ("prism_session", {"op": "start", "paths": [bad_data]}),
            ("prism_log", {"path": bad_data}),
            ("prism_binary", {"path": bad_data}),
        ):
            resp = srv.handle_message(
                {"jsonrpc": "2.0", "id": 55, "method": "tools/call", "params": {"name": tool_name, "arguments": args}}
            )
            assert resp is not None
            payload, is_err = _tool_payload(resp)
            assert is_err is True and payload["ok"] is False
            assert "Access denied" in payload["error"], f"{tool_name} failed to deny {bad_data!r}: {payload}"

    # 3. PRISM_ALLOWED_ROOTS splits strictly on os.pathsep (Windows ';' safe with drive-letter colons)
    monkeypatch.setattr(os, "pathsep", ";")
    roots_win = _resolve_roots(env={"PRISM_ALLOWED_ROOTS": f"{root_a};{root_b}"})
    assert len(roots_win) == 2 and str(root_a.resolve()) in roots_win and str(root_b.resolve()) in roots_win


def test_subprocess_e2e_compact_git_worktree_ids_and_raw_passthrough(tmp_path: Path) -> None:
    wt_container = tmp_path / "worktrees"
    wt = wt_container / "feature-branch-demo"
    (wt / ".git").mkdir(parents=True)
    (wt / "pkg").mkdir(parents=True)
    (wt / "pkg" / "small.py").write_text(SAMPLE_PY, encoding="utf-8")
    (wt / "pkg" / "large.py").write_text(_make_large_py(18), encoding="utf-8")

    msgs: list[str | dict[str, Any]] = [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": [str(wt / "pkg" / "small.py")]}}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": [str(wt / "pkg" / "large.py")]}}},
    ]
    resps, stderr, rc = _run_stdio_session(msgs, roots=[str(wt_container)])
    assert rc == 0 and stderr == ""
    p_small, err1 = _tool_payload(resps[0])
    p_large, err2 = _tool_payload(resps[1])
    assert not err1 and p_small["mode"] == "raw_passthrough"
    assert not err2 and p_large["mode"] == "skeleton"
    # Compact git-repo-relative event IDs inside worktree container (no 'feature-branch-demo/' prefix!)
    assert "## pkg/large.py" in p_large["skeleton"]
    assert "::worker_fn_0" in p_large["skeleton"]
    assert "feature-branch-demo/pkg/large.py" not in p_large["skeleton"]


def test_canonical_prism_skill_contract() -> None:
    skill_path = PRISM_ROOT / "skills" / "prism" / "SKILL.md"
    raw = skill_path.read_bytes()
    assert b"\r\n" not in raw, "SKILL.md must be LF-only"
    text = raw.decode("utf-8")
    lines = text.splitlines()
    assert len(lines) <= 40, f"SKILL.md too long: {len(lines)} lines (> 40)"
    assert len(text) < 3500, f"SKILL.md too large: {len(text)} chars (>= 3500)"
    for required in (
        "mcp__prism__*",  # `prism mcp-config` names the server `prism`
        "prism_skeleton",
        "prism_hydrate",
        "prism_session",
        "prism_packet",
        "400",
        ".tsx",
        ".env",
        ".claude/projects",
        "bin/peek.py",
        "C/C++",
    ):
        assert required in text, f"Missing required contract token {required!r} in skills/prism/SKILL.md"
    # Model-agnostic: never hardcode pinned model version strings (e.g. Opus 5.5, 4.6, claude-opus-4-...)
    assert not re.search(r"\b(?:opus|sonnet|haiku)\s*\d+\.\d+", text, re.IGNORECASE)
    assert "claude-opus-" not in text.lower()
    assert "claude-sonnet-" not in text.lower()


def test_v030_hydrate_lines_constants_log_binary_large_md_and_crossfile_bus(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "build").mkdir(parents=True)

    # 1. prism_hydrate: line ranges + include_constants=True (replaces `sed -n` bypasses)
    const_py = repo / "pkg" / "rates.py"
    const_py.write_text(
        "TAX_RATE = 0.095\n"
        "OVERTIME_MULT = 1.5\n"
        "ZONE_TABLE = {'A': 10, 'B': 20, 'C': 30}\n\n"
        "def apply_rate(hours: float, zone: str) -> float:\n"
        "    base = ZONE_TABLE.get(zone, 0)\n"
        "    return round(hours * base * (1.0 + TAX_RATE), 2)\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(repo)])

    hyd_lines = srv.tool_prism_hydrate({"path": "pkg/rates.py", "lines": ["1-3", "5-7"]})
    assert hyd_lines["ok"] is True
    assert len(hyd_lines["spans"]) == 2
    assert hyd_lines["spans"][0]["start_line"] == 1 and hyd_lines["spans"][0]["end_line"] == 3
    assert "TAX_RATE = 0.095" in hyd_lines["spans"][0]["source"]
    assert "def apply_rate" in hyd_lines["spans"][1]["source"]

    hyd_consts = srv.tool_prism_hydrate({"path": "pkg/rates.py", "include_constants": True})
    assert hyd_consts["ok"] is True
    const_sources = "\n".join(sp["source"] for sp in hyd_consts["spans"])
    assert "TAX_RATE = 0.095" in const_sources
    assert "ZONE_TABLE" in const_sources
    assert "def apply_rate" not in const_sources

    # 2. prism_log: inline text + allowed path + deny-list enforcement
    noisy_pytest = ("." * 80 + "\n") * 25 + "FAILED tests/t.py::test_a - AssertionError\n1 failed, 99 passed in 1.10s\n"
    log_inline = srv.tool_prism_log({"text": noisy_pytest})
    assert log_inline["ok"] is True and log_inline["kind"] == "pytest"
    assert log_inline["compression_ratio"] >= 4.0
    assert "FAILED tests/t.py::test_a" in log_inline["output"]

    log_file = repo / "build" / "pytest.log"
    log_file.write_text(noisy_pytest, encoding="utf-8")
    log_path_res = srv.tool_prism_log({"path": "build/pytest.log", "max_tokens": 300})
    assert log_path_res["ok"] is True and log_path_res["path"] == "build/pytest.log"

    # 3. prism_binary: valid WASM + extension check + confinement refusal
    motif = bytes([0x41, 0x01, 0x41, 0x02, 0x6A, 0x1A, 0x41, 0x03])
    body = b"\x00" + motif * 5 + b"\x0b"
    wasm = b"\x00asm\x01\x00\x00\x00" + bytes([1, 4, 1, 0x60, 0, 0, 3, 2, 1, 0, 7, 5, 1, 1, ord("f"), 0, 0, 10, len(body) + 2, 1, len(body)]) + body
    wasm_path = repo / "build" / "core.wasm"
    wasm_path.write_bytes(wasm)
    bin_res = srv.tool_prism_binary({"path": "build/core.wasm", "k": 6})
    assert bin_res["ok"] is True
    assert bin_res["path"] == "build/core.wasm"
    assert bin_res["format"] == "wasm"
    assert bin_res["imports"] == 0
    assert bin_res["raw_kgram_dup_pct"] > 70.0

    with pytest.raises(ValueError, match="Unsupported binary extension"):
        srv.tool_prism_binary({"path": "pkg/rates.py"})

    # 4. Large Markdown (> 1 MB, e.g. docs/BACKLOG.md) loads cleanly into headings-only TOC!
    big_md = repo / "BACKLOG.md"
    sec_pad = "Row data detail with cost risk and timeline notes.\n" * 600
    big_md.write_text("\n".join([f"## Section {i}\n{sec_pad}" for i in range(40)]), encoding="utf-8")
    assert big_md.stat().st_size > 1_000_000
    md_skel = srv.tool_prism_skeleton({"paths": ["BACKLOG.md"]})
    assert md_skel["ok"] is True
    assert md_skel["compression_ratio"] > 20.0
    assert "headings-only TOC" in md_skel.get("note", "")

    # 5. Multi-file shared-bus cross-file hub ducking activates EVEN WITHOUT `task=`
    hub_a = repo / "pkg" / "core_a.py"
    hub_b = repo / "pkg" / "core_b.py"
    filler_a = "\n\n".join(
        [f"def helper_a_{i}(x: float) -> float:\n    val = x * {i + 1}.5\n    return round(val + 1.0, 4)" for i in range(18)]
    )
    filler_b = "\n\n".join(
        [f"def helper_b_{i}(y: float) -> float:\n    val = y * {i + 2}.5\n    return round(val + 2.0, 4)" for i in range(18)]
    )
    hub_a.write_text(
        "def shared_hub_compute(v: float) -> float:\n"
        "    return v * 2.0 + 1.0\n\n"
        f"{filler_a}\n",
        encoding="utf-8",
    )
    hub_b.write_text(
        "from pkg.core_a import shared_hub_compute\n\n"
        "def caller_entry(v: float) -> float:\n"
        "    return shared_hub_compute(v) + shared_hub_compute(v * 0.5)\n\n"
        f"{filler_b}\n",
        encoding="utf-8",
    )
    bus_no_task = srv.tool_prism_skeleton({"paths": ["pkg/core_a.py", "pkg/core_b.py"]})
    assert bus_no_task["ok"] is True
    assert bus_no_task["sidechain_active"] is True
    assert bus_no_task["shared_bus_active"] is True
    assert "## pkg/core_a.py" in bus_no_task["skeleton"]
    assert "::shared_hub_compute" in bus_no_task["skeleton"]
    assert bus_no_task["events_summary"]["addr"] >= 10


def test_serve_stdio_deep_nesting_and_expanded_blue_team_denylist(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "ok.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")

    # 1. Expanded Blue-Team credential / keystore / config deny-list
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    new_forbidden = [
        ".envrc",
        ".env-prod",
        ".env_secret",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".htpasswd",
        "credentials.json",
        "secrets.json",
        ".aws/credentials",
        ".ssh/config",
        ".git/config",
        ".claude/settings.local.json",
        "store.jks",
        "vault.keystore",
        "key.ppk",
        "AuthKey.p8",
        "msg.gpg",
        "sig.asc",
    ]
    for bad in new_forbidden:
        resp = srv.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": [bad]}}}
        )
        assert resp is not None
        payload, is_err = _tool_payload(resp)
        assert is_err is True and "Access denied" in payload["error"], f"Failed to deny {bad!r}"

    # 2. serve_stdio survives deeply nested JSON (RecursionError -> JSON-RPC -32700) and stays alive
    deep_json = "[" * 50000 + "]" * 50000
    resps, _, rc = _run_stdio_session(
        [deep_json, {"jsonrpc": "2.0", "id": 2, "method": "ping"}],
        roots=[str(repo)],
    )
    assert rc == 0
    assert len(resps) == 2
    assert resps[0]["error"]["code"] == -32700
    assert resps[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}


@pytest.mark.parametrize(
    ("encoding", "errors"),
    [("cp1252", "surrogateescape"), ("utf-8", "strict")],
    ids=["windows-pipe", "posix-pipe"],
)
def test_serve_stdio_speaks_utf8_whatever_the_pipes_default_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoding: str, errors: str
) -> None:
    """Windows opens pipes in cp1252, where a reply holding an arrow ended the server."""
    (tmp_path / "pay.py").write_text('def pay(hours: int) -> int:\n    """Hours → pay."""\n    return hours * 2\n', encoding="utf-8")

    def packet(req_id: int, task: str) -> bytes:
        params = {"name": "prism_packet", "arguments": {"paths": ["pay.py"], "task": task}}
        frame = {"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": params}
        return json.dumps(frame, ensure_ascii=False).encode("utf-8")

    typed = "hours → pay, “now”"
    frames = [
        packet(1, "hours to pay"),  # the arrow is only in the file, so only in the reply
        packet(2, typed),
        b"\xff is not UTF-8",
        b'{"jsonrpc":"2.0","id":"x\xffy","method":"ping"}',
        json.dumps({"jsonrpc": "2.0", "id": "half an emoji \ud83d", "method": "ping"}).encode("ascii"),
        json.dumps({"jsonrpc": "2.0", "id": 5, "method": "ping"}).encode("ascii"),
    ]
    out = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"\n".join(frames) + b"\n"), encoding=encoding, errors=errors))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out, encoding=encoding, errors=errors))

    assert serve_stdio(PrismMCPServer(allowed_roots=[str(tmp_path)])) == 0

    raw_out = out.getvalue().decode("utf-8")
    replies = [json.loads(line) for line in raw_out.rstrip("\n").split("\n") if line]
    assert [r["id"] for r in replies] == [1, 2, None, None, "half an emoji \ud83d", 5]
    assert "Hours → pay." in _tool_payload(replies[0])[0]["packet"]
    assert _tool_payload(replies[1])[0]["task"] == typed
    assert replies[2]["error"]["code"] == -32700
    assert replies[3]["error"]["code"] == -32700


def test_serve_stdio_handles_already_read_stdin_and_cp1252_injected_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Previously read stdin must not fail reconfigure, and cp1252 stdout must emit valid JSON."""
    # 1. Previously read sys.stdin triggers io.UnsupportedOperation on reconfigure().
    first = json.dumps({"jsonrpc": "2.0", "id": 0, "method": "ping"}).encode("utf-8")
    second = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")
    pre_read_in = io.TextIOWrapper(io.BytesIO(first + b"\n" + second + b"\n"), encoding="utf-8", errors="strict")
    assert pre_read_in.readline().strip() == first.decode("utf-8")
    out1 = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", pre_read_in)
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(out1, encoding="utf-8", errors="strict"))
    assert serve_stdio(PrismMCPServer(allowed_roots=[str(tmp_path)])) == 0
    replies1 = [json.loads(ln) for ln in out1.getvalue().decode("utf-8").rstrip("\n").split("\n") if ln]
    assert [r["id"] for r in replies1] == [1]

    # 2. Injected cp1252 stdout (both strict and backslashreplace) emits valid JSON (never \U escapes).
    frames = [
        json.dumps({"jsonrpc": "2.0", "id": "arrow → emoji 😀", "method": "ping"}, ensure_ascii=True),
        json.dumps({"jsonrpc": "2.0", "id": "lone \ud83d", "method": "ping"}, ensure_ascii=True),
    ]
    for err_mode in ("strict", "backslashreplace"):
        out2 = io.BytesIO()
        in2 = io.StringIO("\n".join(frames) + "\n")
        cp1252_out = io.TextIOWrapper(out2, encoding="cp1252", errors=err_mode)
        assert serve_stdio(PrismMCPServer(allowed_roots=[str(tmp_path)]), stdin=in2, stdout=cp1252_out) == 0
        raw2 = out2.getvalue().decode("ascii")
        assert "\\U" not in raw2
        replies2 = [json.loads(ln) for ln in raw2.rstrip("\n").split("\n") if ln]
        assert [r["id"] for r in replies2] == ["arrow → emoji 😀", "lone \ud83d"]

    # 3. Closed stream passed to _utf8_stdio does not raise ValueError.
    from prism.mcp_server import _utf8_stdio

    closed_stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    closed_stream.close()
    assert _utf8_stdio(closed_stream, "strict") is closed_stream


_LOG_CALL = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "prism_log", "arguments": {"text": "FAILED tests/test_a.py::test_b\n" * 40}}}


def test_a_tool_that_fails_after_an_update_under_the_server_says_to_restart_it(tmp_path: Path) -> None:
    """pip and git pull put new files under a running server. What it loads from then on may not fit what it has loaded."""
    copy = tmp_path / "site" / "prism"
    shutil.copytree(Path(__file__).parents[1] / "prism", copy, ignore=shutil.ignore_patterns("__pycache__"))
    code = (
        "import json, pathlib, sys\n"
        "from prism.mcp_server import PrismMCPServer\n"
        "server = PrismMCPServer([sys.argv[1]])\n"
        "pathlib.Path(sys.argv[2]).write_text('from prism._safe_io import a_newer_name\\n')\n"  # prism_log loads it only now
        "print(json.dumps(server.handle_message(json.loads(sys.argv[3]))))\n"
    )
    args = [sys.executable, "-c", code, str(tmp_path), str(copy / "bio_primitives.py"), json.dumps(_LOG_CALL)]
    (copy / "bio_primitives.py").chmod(0o644)
    run = subprocess.run(args, env={**os.environ, "PYTHONPATH": str(copy.parent)}, cwd=tmp_path, capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    payload, is_error = _tool_payload(json.loads(run.stdout))
    assert is_error and "Prism was updated" in payload["error"] and "Restart the server" in payload["error"]
    assert "cannot import name 'a_newer_name'" in run.stderr and "(bio_primitives.py:1)" in run.stderr


def test_an_internal_error_leaves_its_reason_on_stderr_and_not_in_the_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])

    def fails(args: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("the reason")

    server._tool_handlers["prism_log"] = fails
    answer = {"ok": False, "tool": "prism_log", "error": "Internal tool error."}
    assert _tool_payload(server.handle_message(_LOG_CALL)) == (answer, True)
    (line,) = capsys.readouterr().err.splitlines()
    assert "RuntimeError: the reason (test_mcp_server.py:" in line

    gone = io.StringIO()
    gone.close()
    for nobody in (gone, None):
        monkeypatch.setattr(sys, "stderr", nobody)
        assert _tool_payload(server.handle_message(_LOG_CALL)) == (answer, True)
    monkeypatch.undo()

    server._files_at_start = set()  # updated since then: what the caller did wrong is still what it hears
    asked = {**_LOG_CALL, "params": {"name": "prism_hydrate", "arguments": {"path": "no_such_file.py", "lines": ["1-3"]}}}
    payload, is_error = _tool_payload(server.handle_message(asked))
    assert is_error and "no_such_file.py" in payload["error"] and "updated" not in payload["error"]


def test_internal_error_handles_empty_traceback_unprintable_exc_and_same_tick_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    import prism.mcp_server as ms

    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    answer = {"ok": False, "tool": "prism_log", "error": "Internal tool error."}

    # Empty traceback (e.g. sys.tracebacklimit = 0) and unprintable __str__() must not escape handle_message
    class _BrokenStrError(RuntimeError):
        def __str__(self) -> str:
            raise ValueError("str boom")

    def broken(_args: dict[str, Any]) -> dict[str, Any]:
        raise _BrokenStrError()

    server._tool_handlers["prism_log"] = broken
    monkeypatch.setattr(sys, "tracebacklimit", 0, raising=False)
    monkeypatch.setattr(ms.traceback, "extract_tb", lambda _tb: [])
    assert _tool_payload(server.handle_message(_LOG_CALL)) == (answer, True)
    assert "_BrokenStrError: <unprintable>" in capsys.readouterr().err
    monkeypatch.undo()

    # Transient os.scandir failure at startup or error time must not give false restart advice
    monkeypatch.setattr(ms.os, "scandir", lambda _p: (_ for _ in ()).throw(OSError("unreadable")))
    unreadable_server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    assert unreadable_server._files_at_start is None
    monkeypatch.undo()
    unreadable_server._tool_handlers["prism_log"] = lambda _a: (_ for _ in ()).throw(RuntimeError("boom"))
    assert _tool_payload(unreadable_server.handle_message(_LOG_CALL)) == (answer, True)

    # Same-tick write (unchanged st_mtime_ns, changed st_size) must still detect an update
    copy = tmp_path / "prism_copy"
    shutil.copytree(Path(__file__).parents[1] / "prism", copy, ignore=shutil.ignore_patterns("__pycache__"))
    target = copy / "bio_primitives.py"
    target.chmod(0o644)
    monkeypatch.setattr(ms, "__file__", str(copy / "mcp_server.py"))
    same_tick_server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    same_tick_server._tool_handlers["prism_log"] = lambda _a: (_ for _ in ()).throw(RuntimeError("boom"))
    st = target.stat()
    target.write_text("x = 1\n", encoding="utf-8")
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
    payload, is_error = _tool_payload(same_tick_server.handle_message(_LOG_CALL))
    assert is_error and "Prism was updated" in payload["error"]


def test_security_gate_facade_split_and_compatibility() -> None:
    """Task 4: security deny-list & SecurityError live in `prism.security_gate` and stay re-exported by `mcp_server`."""
    import prism.mcp_server as ms
    import prism.security_gate as sg
    import prism.tag_team as tt

    assert ms.SecurityError is sg.SecurityError
    assert ms._matches_deny_list is sg._matches_deny_list
    assert ms._DENY_SUFFIXES is sg._DENY_SUFFIXES
    assert ms._DENY_KEY_PREFIXES is sg._DENY_KEY_PREFIXES
    assert ms._DENY_PATH_PAIRS is sg._DENY_PATH_PAIRS
    assert ms._split_components_lower is sg._split_components_lower
    assert tt.SecurityError is sg.SecurityError
    assert tt._matches_deny_list is sg._matches_deny_list
    assert sg.matches_deny_list(".env") is True
    assert sg.matches_deny_list(".env.example") is False
    assert sg.matches_deny_list(".aws/credentials") is True
    assert sg.matches_deny_list("prism/security_gate.py") is False
    # Skeptic hardening: Windows ADS, trailing dots/spaces, stacked backup/archive suffixes, extra creds
    for bad in (
        ".env::$DATA",
        "C:\\repo\\.env::$DATA",
        ".env. ",
        ".env.bak",
        "secrets.json.bak",
        "x.db.gz",
        "prod.sqlite.bak.gz",
        ".git-credentials",
        ".pgpass",
        ".kube/config",
        ".docker/config.json",
        "infra/prod.tfstate",
        "infra/prod.tfstate.backup",
    ):
        assert sg.matches_deny_list(bad) is True, f"Expected security_gate to deny {bad!r}"
    assert sg.matches_deny_list("src/app.py.bak") is False


def test_mcp_guess_proof_params_none_normalization_and_allowed_roots_hint(tmp_path: Path) -> None:
    """Fix 2: crisp tool descriptions <1k tok, None-arg normalization, natural lines/aliases, allowed_roots hint."""
    repo = tmp_path / "repo"
    outside = tmp_path / "elsewhere"
    repo.mkdir()
    outside.mkdir()
    sample = repo / "app.py"
    sample.write_text(
        "CONST_A = 1\n\ndef alpha(x: int) -> int:\n    return x + CONST_A\n\ndef beta(y: int) -> int:\n    return alpha(y) * 2\n",
        encoding="utf-8",
    )
    (outside / "other.py").write_text("SECRET = 'DO_NOT_LEAK_OTHER'\n", encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # 1. Plain-English tool descriptions and < 1,000-token tools/list budget
    tlist = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert tlist is not None
    raw_schema = json.dumps(tlist, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_schema) / 4.0 < 1000.0
    desc_by_name = {t["name"]: t["description"] for t in tlist["result"]["tools"]}
    assert "Skeleton or packed_ids." not in desc_by_name.values()
    assert "Task packet (5 modes); blind." not in desc_by_name.values()
    assert "paths" in desc_by_name["prism_skeleton"]
    assert "lines" in desc_by_name["prism_hydrate"]

    # 2. Explicit None optional args normalize as omitted across tools (while required None still fails closed)
    sk_none = srv.tool_prism_skeleton(
        {
            "paths": ["app.py"],
            "pack": None,
            "task": None,
            "sidechain_key_ids": None,
            "band_gains": None,
            "max_tokens": None,
            "passthrough_below_tokens": None,
            "blind": None,
        }
    )
    assert sk_none["ok"] is True

    hy_none = srv.tool_prism_hydrate(
        {
            "path": "app.py",
            "lines": ["3-4"],
            "event_ids": None,
            "packed_ids": None,
            "include_constants": None,
            "allow_large": None,
        }
    )
    assert hy_none["ok"] is True and "def alpha" in hy_none["spans"][0]["source"]

    with pytest.raises(ValueError):
        srv.tool_prism_skeleton({"paths": None})

    # 3. Natural prism_hydrate line-range shapes: [[s, e]], [n], {start, end}, start_line/end_line
    for args_variant, expected_fragment in (
        ({"path": "app.py", "lines": [[3, 4]]}, "def alpha"),
        ({"path": "app.py", "lines": [1]}, "CONST_A = 1"),
        ({"path": "app.py", "lines": [{"start": 6, "end": 7}]}, "def beta"),
        ({"path": "app.py", "start_line": 6, "end_line": 7}, "def beta"),
    ):
        res_h = srv.tool_prism_hydrate(args_variant)
        assert res_h["ok"] is True, args_variant
        assert expected_fragment in res_h["spans"][0]["source"]

    # Bool line values must NEVER silently coerce to line 1
    with pytest.raises(ValueError, match="lines"):
        srv.tool_prism_hydrate({"path": "app.py", "lines": [True]})
    with pytest.raises(ValueError, match="lines"):
        srv.tool_prism_hydrate({"path": "app.py", "start_line": True})

    # 4. Carbon-style guessed aliases coerce cleanly; bare string `paths` fails with actionable 1-line hint
    assert srv.tool_prism_skeleton({"path": "app.py"})["ok"] is True
    assert srv.tool_prism_skeleton({"files": ["app.py"]})["ok"] is True
    assert srv.tool_prism_skeleton({"file_paths": ["app.py"]})["ok"] is True
    assert srv.tool_prism_skeleton({"path": ["app.py"]})["ok"] is True
    assert srv.tool_prism_packet({"paths": ["app.py"], "query": "trace alpha beta", "sidechain_key_ids": "app.py::alpha"})["ok"] is True
    assert srv.tool_prism_hydrate({"paths": ["app.py"], "lines": ["3-4"]})["ok"] is True
    assert srv.tool_prism_hydrate({"path": "app.py", "lines": [], "start_line": 3, "end_line": 4})["ok"] is True
    with pytest.raises(ValueError, match="single 'path' string"):
        srv.tool_prism_hydrate({"paths": ["app.py", "other.py"], "lines": ["1-2"]})
    r_str_paths = srv.handle_message(
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "prism_skeleton", "arguments": {"paths": "app.py"}}}
    )
    assert r_str_paths is not None
    p_str, err_str = _tool_payload(r_str_paths)
    assert err_str is True and "'paths'" in p_str["error"] and "['app.py']" in p_str["error"]

    # 5. Outside-root SecurityError includes configured allowed_roots hint without leaking rejected path/secrets
    r_out = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "prism_skeleton", "arguments": {"paths": [str(outside / "other.py")]}},
        }
    )
    assert r_out is not None
    p_out, err_out = _tool_payload(r_out)
    assert err_out is True
    assert "Access denied" in p_out["error"]
    assert "escapes allowed roots" in p_out["error"]
    assert "allowed_roots=" in p_out["error"]
    assert str(repo.resolve()) in p_out["error"]
    assert str(outside) not in p_out["error"]
    assert "DO_NOT_LEAK_OTHER" not in p_out["error"]


def test_budgeted_skeleton_preserves_private_defs_and_call_edges_on_wave1_t4_corpus() -> None:
    """Fix 3: Wave 1 4-file 4k-tok skeleton retains private top-level defs and dispatch call edges <= 4,000 tok."""
    repo_root = Path(__file__).resolve().parents[1]
    srv = PrismMCPServer(allowed_roots=[str(repo_root)])
    paths = ["prism/cli.py", "prism/eidophone.py", "prism/skeleton.py", "prism/_native_loader.py"]
    task = (
        "Trace native C++20 dispatch across run_repo_xray "
        "(_init_xray_fused -> skeleton -> eidophone) and every Python fallback trigger"
    )
    res = srv.tool_prism_skeleton({"paths": paths, "task": task, "max_tokens": 4000})
    assert res["ok"] is True
    assert res["skeleton_tokens"] <= 4000
    skel = res["skeleton"]
    for sym in (
        "_materialize_skel_batch",
        "_extract_python_skeletons_from_fused",
        "_extract_ast_seam_edges_stage4_native",
    ):
        assert f"::{sym} (" in skel, f"Expected private def {sym} in 4k skeleton"
    # Call-edge context connects native dispatch chain
    assert "-> " in skel
    assert "get_stage4_lib" in skel

    # prism_packet at budget_tokens=4000 ALSO retains all 3 private defs WITHOUT tail-clipping prism/skeleton.py!
    for pkt_task in (
        "Trace how native C++20 acceleration dispatches across run_repo_xray (_init_xray_fused -> skeleton -> eidophone) and identify every exact location where Python fallback happens.",
        "run_repo_xray _init_xray_fused native fallback stage4 stage3 kernel",
    ):
        pkt_res = srv.tool_prism_packet({"paths": paths, "task": pkt_task, "budget_tokens": 4000})
        assert pkt_res["ok"] is True
        assert pkt_res["packet_tokens"] <= 4000
        pkt_txt = pkt_res["packet"]
        assert "[clipped to budget]" not in pkt_txt
        for sym in (
            "_materialize_skel_batch",
            "_extract_python_skeletons_from_fused",
            "_extract_ast_seam_edges_stage4_native",
        ):
            assert f"::{sym} (" in pkt_txt, f"Expected private def {sym} in 4k packet for task {pkt_task!r}"
        assert "-> " in pkt_txt

    # Wave 2 regression: exact 4-file corpus @ 4k has 0 swallowed addr events AND 0 bogus lexical call-edge collisions!
    w2_task = (
        "Trace how native C++20 acceleration dispatches across run_repo_xray "
        "(_init_xray_fused -> skeleton -> eidophone) and where fallback happens"
    )
    w2_res = srv.tool_prism_packet({"paths": paths, "task": w2_task, "budget_tokens": 4000})
    assert w2_res["ok"] is True
    assert w2_res["packet_tokens"] <= 4000
    w2_pkt = w2_res["packet"]
    assert "[clipped to budget]" not in w2_pkt
    vis_full = len(re.findall(r"^\[[A-Z_]+:full\] ", w2_pkt, re.M))
    vis_stub = len(re.findall(r"^\[[A-Z_]+:stub\] ", w2_pkt, re.M))
    vis_addr = len(re.findall(r"^\[[A-Z_]+:addr\] ", w2_pkt, re.M))
    assert vis_full + vis_stub + vis_addr == w2_res["included_events"]
    assert vis_addr == w2_res["frame_stats"]["addr_kept"]
    assert "PackedBytesArena.add" not in w2_pkt
    assert not re.search(r"->[^\n]*_FilesByName\.module", w2_pkt)
    assert not re.search(r"->[^\n]*_FilesByName\.header", w2_pkt)


def test_prism_packet_ast_call_edges_eliminate_lexical_collisions_and_keep_nonpy_fallback(tmp_path: Path) -> None:
    """Wave 2 Fix 2: Python files use AST-scoped edges (no set.add / f-string collisions); non-Python keeps lexical fallback."""
    repo = tmp_path / "repo"
    repo.mkdir()
    filler_fn = "\n".join(f"    acc += {i}" for i in range(60))
    filler_m = "\n".join(f"        acc += {i}" for i in range(60))
    (repo / "arena.py").write_text(
        "class PackedBytesArena:\n"
        "    def add(self, data: bytes) -> int:\n"
        "        acc = len(data)\n"
        f"{filler_m}\n"
        "        return acc\n\n"
        "class FilesByName:\n"
        "    def module(self, name: str) -> str:\n"
        "        acc = len(name)\n"
        f"{filler_m}\n"
        "        return f'{name}:{acc}'\n",
        encoding="utf-8",
    )
    (repo / "worker.py").write_text(
        "from arena import PackedBytesArena\n\n"
        "def real_dispatch(buf: bytes) -> int:\n"
        "    a = PackedBytesArena()\n"
        "    acc = len(buf) if a else 0\n"
        f"{filler_fn}\n"
        "    return acc\n\n"
        "def unrelated_set_user(items: list[str]) -> str:\n"
        "    seen: set[str] = set()\n"
        "    acc = 0\n"
        f"{filler_fn}\n"
        "    for it in items:\n"
        "        seen.add(it)\n"
        "    return f'found {len(seen)} module(s) {acc}'\n",
        encoding="utf-8",
    )
    filler_js = "\n".join(f"    acc += {i};" for i in range(60))
    (repo / "app.js").write_text(
        "function helperCalc(x) {\n"
        "    let acc = x * 2;\n"
        f"{filler_js}\n"
        "    return acc;\n"
        "}\n\n"
        "function runApp(v) {\n"
        "    let acc = helperCalc(v) + 1;\n"
        f"{filler_js}\n"
        "    return acc;\n"
        "}\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    py_pkt = srv.tool_prism_packet(
        {
            "paths": ["arena.py", "worker.py"],
            "task": "Trace real_dispatch and unrelated_set_user",
            "budget_tokens": 450,
            "passthrough_below_tokens": 0,
        }
    )
    assert py_pkt["ok"] is True
    txt = py_pkt["packet"]
    assert "-> arena.py::PackedBytesArena@L1" in txt
    assert not re.search(r"->[^\n]*PackedBytesArena\.add", txt)
    assert not re.search(r"->[^\n]*FilesByName\.module", txt)

    js_pkt = srv.tool_prism_packet(
        {
            "paths": ["app.js"],
            "task": "Trace runApp calling helperCalc",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
        }
    )
    assert js_pkt["ok"] is True
    assert "-> helperCalc" in js_pkt["packet"]


def test_prism_hydrate_optional_line_numbers_preserves_lossless_default(tmp_path: Path) -> None:
    """Wave 2 Fix 4c: line_numbers defaults to False (lossless verbatim); True emits compact L<n>: prefixes."""
    repo = tmp_path / "repo"
    repo.mkdir()
    src = (
        "RATE = 42\n"
        "\n"
        "def compute(x: int) -> int:\n"
        "    y = x * RATE\n"
        "    return y\n"
        "\n"
        "def helper() -> str:\n"
        "    return 'ok'\n"
    )
    (repo / "calc.py").write_text(src, encoding="utf-8")
    (repo / "notes.txt").write_bytes(b"alpha\r\nbeta\r\n")
    (repo / "cr_only.txt").write_bytes(b"first\rsecond\rthird")
    (repo / "latin1.py").write_bytes(b"# -*- coding: latin-1 -*-\nLABEL = 'caf\xe9'\n\ndef greet():\n    return LABEL\n")
    (repo / "empty.txt").write_text("", encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # Default (line_numbers=False): byte-exact lossless source, no line_numbers flag
    raw_ev = srv.tool_prism_hydrate({"path": "calc.py", "event_ids": ["calc.py::compute"]})
    assert raw_ev["ok"] is True
    assert "line_numbers" not in raw_ev
    assert raw_ev["spans"][0]["source"] == "def compute(x: int) -> int:\n    y = x * RATE\n    return y"

    # line_numbers=True on event_ids
    num_ev = srv.tool_prism_hydrate({"path": "calc.py", "event_ids": ["calc.py::compute"], "line_numbers": True})
    assert num_ev["ok"] is True
    assert num_ev["line_numbers"] is True
    assert num_ev["spans"][0]["source"] == "L3: def compute(x: int) -> int:\nL4:     y = x * RATE\nL5:     return y"
    assert num_ev["total_tokens"] == num_ev["spans"][0]["tokens"]

    # line_numbers=True on lines=[] (including blank line L6 and CRLF file)
    num_ln = srv.tool_prism_hydrate({"path": "calc.py", "lines": ["5-7"], "line_numbers": True})
    assert num_ln["ok"] is True
    assert num_ln["spans"][0]["source"] == "L5:     return y\nL6: \nL7: def helper() -> str:"

    num_crlf = srv.tool_prism_hydrate({"path": "notes.txt", "lines": ["1-2"], "line_numbers": True})
    assert num_crlf["ok"] is True
    assert num_crlf["spans"][0]["source"] == "L1: alpha\nL2: beta"

    num_cr = srv.tool_prism_hydrate({"path": "cr_only.txt", "lines": ["1-3"], "line_numbers": True})
    assert num_cr["ok"] is True
    assert num_cr["spans"][0]["source"] == "L1: first\nL2: second\nL3: third"

    num_lat = srv.tool_prism_hydrate({"path": "latin1.py", "include_constants": True, "line_numbers": True})
    assert num_lat["ok"] is True
    assert num_lat["line_numbers"] is True
    assert num_lat["spans"][0]["source"] == "L1: # -*- coding: latin-1 -*-\nL2: LABEL = 'café'"
    assert "iso8859-1" in num_lat.get("note", "")

    # line_numbers=True on packed_ids fallback (non-empty and empty)
    sk_txt = srv.tool_prism_skeleton({"paths": ["notes.txt"], "pack": "lossless"})
    packed_tok = sk_txt["packed_ids"]
    num_packed = srv.tool_prism_hydrate({"path": "notes.txt", "packed_ids": packed_tok, "line_numbers": True})
    assert num_packed["ok"] is True
    assert num_packed["line_numbers"] is True
    assert num_packed["spans"][0]["source"] == "L1: alpha\nL2: beta"

    sk_empty = srv.tool_prism_skeleton({"paths": ["empty.txt"], "pack": "lossless"})
    num_empty = srv.tool_prism_hydrate({"path": "empty.txt", "packed_ids": sk_empty["packed_ids"], "line_numbers": True})
    assert num_empty["ok"] is True
    assert num_empty["spans"][0]["source"] == ""

    # Non-boolean line_numbers fails closed
    with pytest.raises(ValueError, match="line_numbers"):
        srv.tool_prism_hydrate({"path": "calc.py", "lines": ["1-2"], "line_numbers": "yes"})


def test_v024_t4_packet4k_crossfile_edges_callee_promotion_and_resolved_path() -> None:
    """v0.24.0 Deliverable 1: t4_packet4k qualifies cross-file edges, eliminates cli.py::main -> main, and promotes key callees <= 4k tok."""
    repo_root = Path(__file__).resolve().parents[1]
    srv = PrismMCPServer(allowed_roots=[str(repo_root)])
    paths = ["prism/cli.py", "prism/eidophone.py", "prism/skeleton.py", "prism/_native_loader.py"]
    task = (
        "Trace how native C++20 acceleration dispatches across run_repo_xray "
        "(_init_xray_fused -> skeleton -> eidophone) and where fallback happens"
    )
    res = srv.tool_prism_packet({"paths": paths, "task": task, "budget_tokens": 4000})
    assert res["ok"] is True
    assert res["packet_tokens"] <= 4000
    pkt = res["packet"]
    assert "[clipped to budget]" not in pkt
    # 0 swallowed addr events
    vis_full = len(re.findall(r"^\[[A-Z_]+:full\] ", pkt, re.M))
    vis_stub = len(re.findall(r"^\[[A-Z_]+:stub\] ", pkt, re.M))
    vis_addr = len(re.findall(r"^\[[A-Z_]+:addr\] ", pkt, re.M))
    assert vis_full + vis_stub + vis_addr == res["included_events"]
    assert vis_addr == res["frame_stats"]["addr_kept"]
    # Cross-file qualification eliminates Wave 3's bare `cli.py::main -> main` self-loop
    main_line = next(ln for ln in pkt.splitlines() if ln.startswith("[CONTROLLER:addr] ::main ("))
    assert re.search(r"->[^\n]*skeleton\.py::main@L\d+", main_line), f"Expected qualified skeleton.py::main@L..., got: {main_line}"
    assert "-> main," not in main_line and not main_line.endswith("-> main")
    # Cross-file file::sym@Lstart annotations on dispatch chain
    assert re.search(r"eidophone\.py::_extract_py_imports_from_fused@L\d+", pkt)
    assert re.search(r"_native_loader\.py::get_stage4_lib@L\d+", pkt)
    # Task-aware 1-hop callee promotion rescues key dispatch/fallback/eigensolver helpers
    for sym in ("_load_once", "_jacobi_eigh", "_tridiag_ql_eigh", "solve_laplacian_modes"):
        assert f"::{sym} (" in pkt, f"Expected promoted callee {sym} in 4k packet"
    # Canonical resolved_path / resolved_paths echoed cleanly
    assert res["resolved_path"] == os.path.realpath(str(repo_root / "prism"))
    assert res["resolved_paths"]["prism/cli.py"] == os.path.realpath(str(repo_root / "prism/cli.py"))

    # Blind mode MUST NOT leak resolved_path / resolved_paths
    blind_res = srv.tool_prism_packet({"paths": paths[:2], "task": task, "budget_tokens": 2000, "blind": True})
    assert blind_res["ok"] is True
    assert "resolved_path" not in blind_res
    assert "resolved_paths" not in blind_res


def test_v024_hydrate_symbol_boundary_notice_expand_symbol_and_resolved_path(tmp_path: Path) -> None:
    """v0.24.0 Deliverable 2: truncated_mid_symbol + symbol_bounds, optional expand_symbol auto-snap with LARGE_CONTAINER_TOKENS guard, and resolved_path."""
    repo = tmp_path / "repo"
    repo.mkdir()
    src = (
        "CONST_A = 1\n"
        "\n"
        "def alpha(x: int) -> int:\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    return b\n"
        "\n"
        "class Engine:\n"
        "    def run(self, n: int) -> int:\n"
        "        acc = n\n"
        "        acc += 10\n"
        "        return acc\n"
        "\n"
        "    def stop(self) -> None:\n"
        "        return None\n"
    )
    (repo / "mod.py").write_bytes(src.encode("utf-8"))
    # Explicit CRLF fixture via write_bytes to verify lossless CRLF hydration across platforms (esp. Windows!)
    (repo / "crlf_mod.py").write_bytes(src.replace("\n", "\r\n").encode("utf-8"))
    # Huge function exceeding LARGE_CONTAINER_TOKENS (~3,000 tok) to verify expand_symbol respects guard
    big_body = "\n".join(f"    val_{i} = x + {i} * 1234567890" for i in range(420))
    (repo / "huge.py").write_bytes(f"def giant_fn(x: int) -> int:\n{big_body}\n    return x\n".encode("utf-8"))
    # Go struct + unrelated func + external receiver method (must NOT stretch struct over unrelated func!)
    (repo / "svc.go").write_bytes(
        (
            "package main\n\n"
            "type Svc struct {\n"
            "    x int\n"
            "}\n\n"
            "func unrelated() int {\n"
            "    return 42\n"
            "}\n\n"
            "func (s *Svc) Run() int {\n"
            "    return s.x\n"
            "}\n"
        ).encode("utf-8")
    )
    # C++ closed class + unrelated func + out-of-line method (must NOT stretch class over unrelated func!)
    (repo / "outofline.cpp").write_bytes(
        (
            "class Foo {\n"
            "    int x;\n"
            "};\n"
            "int other() {\n"
            "    return 1;\n"
            "}\n"
            "int Foo::bar() {\n"
            "    return 2;\n"
            "}\n"
        ).encode("utf-8")
    )
    # Markdown heading + Rust impl method fixtures for non-Python expand_symbol
    (repo / "doc.md").write_bytes(
        "# Title\nintro\n\n## Sec1\nline a\nline b\n\n## Sec2\nline c\n".encode("utf-8")
    )
    (repo / "lib.rs").write_bytes(
        (
            "pub struct Engine {\n"
            "    x: i32,\n"
            "}\n\n"
            "impl Engine {\n"
            "    pub fn run(&self) -> i32 {\n"
            "        let a = self.x + 1;\n"
            "        a\n"
            "    }\n"
            "}\n"
        ).encode("utf-8")
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    real_mod = os.path.realpath(str(repo / "mod.py"))

    # 1. resolved_path echoed across prism_skeleton, prism_packet, and prism_hydrate
    sk = srv.tool_prism_skeleton({"paths": ["mod.py"]})
    assert sk["resolved_path"] == real_mod
    assert sk["resolved_paths"] == {"mod.py": real_mod}
    sk_blind = srv.tool_prism_skeleton({"paths": ["mod.py"], "blind": True})
    assert "resolved_path" not in sk_blind and "resolved_paths" not in sk_blind

    # 2. Mid-function slice with default expand_symbol=False preserves exact lines AND flags truncated_mid_symbol
    mid = srv.tool_prism_hydrate({"path": "mod.py", "lines": ["3-4"]})
    assert mid["ok"] is True
    assert mid["resolved_path"] == real_mod
    sp = mid["spans"][0]
    assert (sp["start_line"], sp["end_line"]) == (3, 4)
    assert sp["source"] == "def alpha(x: int) -> int:\n    a = x + 1\n"
    assert sp["truncated_mid_symbol"] is True
    assert sp["symbol_bounds"] == {"id": "mod.py::alpha", "start_line": 3, "end_line": 6}

    # 3. expand_symbol=True snaps mid-function slice to full symbol [3, 6]
    snapped = srv.tool_prism_hydrate({"path": "mod.py", "lines": ["3-4"], "expand_symbol": True})
    assert snapped["ok"] is True
    sp_snap = snapped["spans"][0]
    assert (sp_snap["start_line"], sp_snap["end_line"]) == (3, 6)
    assert sp_snap["expanded_symbol"] is True
    assert "truncated_mid_symbol" not in sp_snap
    assert sp_snap["source"].endswith("return b\n")

    # 4. Complete method inside class is NOT falsely flagged as truncated_mid_symbol; cut method snaps to method (not whole class)
    exact_m = srv.tool_prism_hydrate({"path": "mod.py", "lines": ["9-12"]})
    assert "truncated_mid_symbol" not in exact_m["spans"][0]
    cut_m = srv.tool_prism_hydrate({"path": "mod.py", "lines": ["9-10"]})
    assert cut_m["spans"][0]["truncated_mid_symbol"] is True
    assert cut_m["spans"][0]["symbol_bounds"] == {"id": "mod.py::Engine.run", "start_line": 9, "end_line": 12}
    snap_m = srv.tool_prism_hydrate({"path": "mod.py", "lines": ["9-10"], "expand_symbol": True})
    assert (snap_m["spans"][0]["start_line"], snap_m["spans"][0]["end_line"]) == (9, 12)

    # 5. expand_symbol=True enforces LARGE_CONTAINER_TOKENS safety guard unless allow_large=True
    guarded = srv.tool_prism_hydrate({"path": "huge.py", "lines": ["1-5"], "expand_symbol": True})
    assert guarded["ok"] is True
    assert guarded["spans"] == []
    assert len(guarded["guarded_containers"]) == 1
    assert guarded["guarded_containers"][0]["symbol_bounds"]["id"] == "huge.py::giant_fn"
    allowed = srv.tool_prism_hydrate({"path": "huge.py", "lines": ["1-5"], "expand_symbol": True, "allow_large": True})
    assert allowed["ok"] is True and len(allowed["spans"]) == 1
    assert allowed["spans"][0]["end_line"] == 422

    # 6. Non-boolean expand_symbol fails closed; tools/list stays strictly < 1,000 tok (<= 3,960 B)
    with pytest.raises(ValueError, match="expand_symbol"):
        srv.tool_prism_hydrate({"path": "mod.py", "lines": ["3-4"], "expand_symbol": "yes"})
    tlist = srv.handle_message({"jsonrpc": "2.0", "id": 7, "method": "tools/list"})
    assert tlist is not None
    raw_rpc = json.dumps(tlist, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_rpc) <= 3960 and len(raw_rpc) / 4.0 < 990.0
    hyd_schema = next(t for t in TOOL_DEFINITIONS if t["name"] == "prism_hydrate")
    assert hyd_schema["inputSchema"]["properties"]["expand_symbol"] == {"type": "boolean"}

    # 7. Real-repo check: prism/cli.py `_init_xray_fused` mid-cut extends cleanly to its full end line
    repo_root = Path(__file__).resolve().parents[1]
    srv_repo = PrismMCPServer(allowed_roots=[str(repo_root)])
    cli_cut = srv_repo.tool_prism_hydrate({"path": "prism/cli.py", "lines": ["445-500"]})
    assert cli_cut["spans"][0]["truncated_mid_symbol"] is True
    bounds = cli_cut["spans"][0]["symbol_bounds"]
    assert bounds["id"].endswith("::_init_xray_fused") and bounds["start_line"] == 445 and bounds["end_line"] >= 600
    cli_snap = srv_repo.tool_prism_hydrate({"path": "prism/cli.py", "lines": ["445-500"], "expand_symbol": True})
    assert cli_snap["spans"][0]["end_line"] == bounds["end_line"]
    assert cli_snap["resolved_path"] == os.path.realpath(str(repo_root / "prism/cli.py"))

    # 8. CRLF byte-exact preservation under both default and expand_symbol=True
    crlf_mid = srv.tool_prism_hydrate({"path": "crlf_mod.py", "lines": ["3-4"]})
    assert crlf_mid["spans"][0]["source"] == "def alpha(x: int) -> int:\r\n    a = x + 1\r\n"
    assert crlf_mid["spans"][0]["truncated_mid_symbol"] is True
    crlf_snap = srv.tool_prism_hydrate({"path": "crlf_mod.py", "lines": ["3-4"], "expand_symbol": True})
    assert crlf_snap["spans"][0]["source"].endswith("return b\r\n")
    assert "truncated_mid_symbol" not in crlf_snap["spans"][0]

    # 9. Go external receiver methods & C++ out-of-line methods MUST NOT swallow unrelated top-level functions
    go_struct = srv.tool_prism_hydrate({"path": "svc.go", "lines": ["3-5"]})
    assert "truncated_mid_symbol" not in go_struct["spans"][0]
    go_unrel = srv.tool_prism_hydrate({"path": "svc.go", "lines": ["7-9"]})
    assert "truncated_mid_symbol" not in go_unrel["spans"][0]
    cpp_cls = srv.tool_prism_hydrate({"path": "outofline.cpp", "lines": ["1-3"]})
    assert "truncated_mid_symbol" not in cpp_cls["spans"][0]
    cpp_other = srv.tool_prism_hydrate({"path": "outofline.cpp", "lines": ["4-6"]})
    assert "truncated_mid_symbol" not in cpp_other["spans"][0]

    # 10. Non-Python expand_symbol (Markdown heading & Rust impl method) + multi-drive commonpath fallback
    md_snap = srv.tool_prism_hydrate({"path": "doc.md", "lines": ["4-5"], "expand_symbol": True})
    assert (md_snap["spans"][0]["start_line"], md_snap["spans"][0]["end_line"]) == (4, 7)
    rs_snap = srv.tool_prism_hydrate({"path": "lib.rs", "lines": ["6-7"], "expand_symbol": True})
    assert (rs_snap["spans"][0]["start_line"], rs_snap["spans"][0]["end_line"]) == (6, 9)
    from prism.mcp_server import _FileFingerprint, _resolved_path_fields

    # Simulate cross-drive paths (commonpath raises ValueError on Windows when drives differ)
    fps_xdrive = [
        _FileFingerprint(label="a.py", real_path="C:\\repo_a\\a.py", mtime_ns=0, sha256="0"),
        _FileFingerprint(label="b.py", real_path="D:\\repo_b\\b.py", mtime_ns=0, sha256="1"),
    ]
    res_xd = _resolved_path_fields(fps_xdrive, ["C:\\repo_a"])
    assert "resolved_path" in res_xd and res_xd["resolved_paths"] == {
        "a.py": "C:\\repo_a\\a.py",
        "b.py": "D:\\repo_b\\b.py",
    }


def test_v025_packet_branch_guards_auto_explicit_blind_schema_and_t4_corpus(tmp_path: Path) -> None:
    """v0.25.0 Deliverable 3: branch_guards auto-enables on fallback/dispatch tasks, supports explicit bool, stays <990 tok schema, and annotates t4_packet4k <= 4k."""
    repo = tmp_path / "repo"
    repo.mkdir()
    filler = "\n".join(f"    acc += {i}" for i in range(60))
    (repo / "engine.py").write_bytes(
        (
            "PRISM_OK = 0\n\n"
            "def run_native(lib, data: list[int]) -> int | None:\n"
            "    if lib is None:\n"
            "        return None\n"
            "    if not data:\n"
            "        return 0\n"
            "    acc = 0\n"
            f"{filler}\n"
            "    try:\n"
            "        st = lib.exec(data)\n"
            "        if st != PRISM_OK:\n"
            "            return None\n"
            "    except RuntimeError:\n"
            "        return None\n"
            "    return acc\n\n"
            "def helper_sum(xs: list[int]) -> int:\n"
            "    acc = 0\n"
            f"{filler}\n"
            "    return acc + sum(xs)\n"
        ).encode("utf-8")
    )
    srv = PrismMCPServer(allowed_roots=[str(repo)])

    # 1. Schema exposes branch_guards boolean on prism_packet while staying <= 3,960 B / < 990 est. tok
    tlist = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert tlist is not None
    raw_rpc = json.dumps(tlist, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_rpc) <= 3960 and len(raw_rpc) / 4.0 < 990.0
    pkt_schema = next(t for t in TOOL_DEFINITIONS if t["name"] == "prism_packet")
    assert pkt_schema["inputSchema"]["properties"]["branch_guards"] == {"type": "boolean"}

    # 2. Auto-enabled on dispatch/fallback task; off on generic summary task; explicit bool overrides & cache-safe
    auto_on = srv.tool_prism_packet(
        {
            "paths": ["engine.py"],
            "task": "Trace run_native fallback triggers",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
        }
    )
    assert auto_on["ok"] is True
    assert "# guards: L4(if lib is None), L6(if not data)" in auto_on["packet"]
    assert "except RuntimeError" in auto_on["packet"]

    explicit_off = srv.tool_prism_packet(
        {
            "paths": ["engine.py"],
            "task": "Trace run_native fallback triggers",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
            "branch_guards": False,
        }
    )
    assert explicit_off["ok"] is True
    assert "# guards:" not in explicit_off["packet"]

    auto_off = srv.tool_prism_packet(
        {
            "paths": ["engine.py"],
            "task": "Summarize helper_sum signature",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
        }
    )
    assert auto_off["ok"] is True
    assert "# guards:" not in auto_off["packet"]

    explicit_on = srv.tool_prism_packet(
        {
            "paths": ["engine.py"],
            "task": "Summarize helper_sum signature",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
            "branch_guards": True,
        }
    )
    assert explicit_on["ok"] is True
    assert "# guards: L4(if lib is None)" in explicit_on["packet"]

    # 3. Blind mode never leaks guard identifiers; non-boolean branch_guards fails closed
    blind_pkt = srv.tool_prism_packet(
        {
            "paths": ["engine.py"],
            "task": "Trace run_native fallback triggers",
            "budget_tokens": 350,
            "passthrough_below_tokens": 0,
            "blind": True,
            "branch_guards": True,
        }
    )
    assert blind_pkt["ok"] is True
    assert "# guards:" not in blind_pkt["packet"]
    assert "PRISM_OK" not in blind_pkt["packet"]

    with pytest.raises(ValueError, match="branch_guards"):
        srv.tool_prism_packet(
            {
                "paths": ["engine.py"],
                "task": "Trace fallback",
                "branch_guards": "yes",
            }
        )

    # 4. Real Wave 1-4 4-file corpus @ budget_tokens=4000 emits concrete `# guards: L...` on key dispatch/fallback functions
    repo_root = Path(__file__).resolve().parents[1]
    srv_repo = PrismMCPServer(allowed_roots=[str(repo_root)])
    paths = ["prism/cli.py", "prism/eidophone.py", "prism/skeleton.py", "prism/_native_loader.py"]
    task = (
        "Trace how native C++20 acceleration dispatches across run_repo_xray "
        "(_init_xray_fused -> skeleton -> eidophone) and where fallback happens"
    )
    res = srv_repo.tool_prism_packet({"paths": paths, "task": task, "budget_tokens": 4000})
    assert res["ok"] is True
    assert res["packet_tokens"] <= 4000
    pkt = res["packet"]
    assert "[clipped to budget]" not in pkt
    for sym in ("_init_xray_fused", "_load_once", "get_stage4_lib", "_extract_python_skeletons_from_fused"):
        ln = next((line for line in pkt.splitlines() if f"::{sym} (" in line), "")
        assert "# guards: L" in ln, f"Expected `# guards: L...` on {sym}, got: {ln!r}"

    # 5. Explicit branch_guards=True on a zero-hit generic task still emits guards (never silently drops to 0)
    res_zero = srv_repo.tool_prism_packet(
        {"paths": paths, "task": "zzzzqqqqxxxx", "budget_tokens": 2000, "branch_guards": True}
    )
    assert res_zero["ok"] is True
    assert res_zero["packet_tokens"] <= 2000
    assert "[clipped to budget]" not in res_zero["packet"]
    assert any("# guards: L" in ln for ln in res_zero["packet"].splitlines())

    # 6. Tight budgets stay strictly within budget (and >= 600 stays clipped=False)
    res_300 = srv_repo.tool_prism_packet(
        {"paths": paths, "task": task, "budget_tokens": 300, "branch_guards": True}
    )
    assert res_300["ok"] is True
    assert res_300["packet_tokens"] <= 300
    for tight_b in (600, 1200, 2000):
        res_tight = srv_repo.tool_prism_packet(
            {"paths": paths, "task": task, "budget_tokens": tight_b, "branch_guards": True}
        )
        assert res_tight["ok"] is True
        assert res_tight["packet_tokens"] <= tight_b
        assert "[clipped to budget]" not in res_tight["packet"]
