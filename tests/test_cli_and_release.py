"""Tests for the unified 60-second `prism` CLI, `prism xray`, `prism mcp-config`, and MCP `audit` mode."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from prism.cli import format_xray_report, main as cli_main, render_mcp_config, run_repo_xray
from prism.mcp_server import PrismMCPServer

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_cli_zero_external_deps() -> None:
    code = """
import sys
class _Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in ('numpy', 'scipy', 'pypdf', 'yaml'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
import prism
from prism import run_repo_xray, format_xray_report, scan_eval_grader_scars
assert callable(run_repo_xray) and callable(format_xray_report) and callable(scan_eval_grader_scars)
print('CLI_ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "CLI_ZERO_DEP_OK" in proc.stdout


def test_prism_xray_end_to_end_json_and_ci_gate(tmp_path: Path, capsys) -> None:
    # Build a tiny eval repo with a dependency cycle and a critical raw eval() scar
    pkg = tmp_path / "demo_eval"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "grader.py").write_text(
        "from demo_eval import runner\n"
        "def grade_completion(completion, gold):\n"
        "    return eval(completion) == gold\n",
        encoding="utf-8",
    )
    (pkg / "runner.py").write_text(
        "from demo_eval import grader\n"
        "def run_eval(items):\n"
        "    return [grader.grade_completion(x, y) for x, y in items]\n",
        encoding="utf-8",
    )

    rep = run_repo_xray(tmp_path, include_llm=True)
    assert rep["compression"]["hydration_lossless_pct"] == 100.0
    assert rep["architecture"]["dependency_cycles"] >= 1
    assert rep["scars"]["critical"] >= 1
    assert any(s["scar_type"] == "unsandboxed_code_execution" for s in rep["scars"]["eval_grader_scars"])

    txt = format_xray_report(rep)
    assert "PRISM X-RAY" in txt
    assert "TOKEN COMPRESSION" in txt
    assert "ARCHITECTURE & DEPENDENCY GRAPH" in txt
    assert "unsandboxed_code_execution" in txt

    # CLI --json + --fail-on-critical returns exit code 1 when critical scar present
    rc = cli_main(["xray", str(tmp_path), "--llm", "--json", "--fail-on-critical"])
    assert rc == 1
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed["scars"]["critical"] >= 1


def test_prism_mcp_config_and_backward_compat_skeleton(tmp_path: Path, capsys) -> None:
    cfg = render_mcp_config(tmp_path, client="all")
    assert "claude mcp add prism" in cfg
    assert "codex mcp add prism" in cfg
    assert "[mcp_servers.prism]" in cfg
    assert '"mcpServers"' in cfg

    codex_cfg = render_mcp_config(tmp_path, client="codex")
    assert "codex mcp add prism" in codex_cfg
    assert "[mcp_servers.prism]" in codex_cfg

    json_only = render_mcp_config(tmp_path, client="cursor")
    data = json.loads(json_only)
    assert "prism" in data["mcpServers"]

    # Backward-compatible shortcut: `prism <file>` delegates directly to skeleton
    sample = tmp_path / "hello.py"
    sample.write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
    rc = cli_main([str(sample)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "greet" in out


def test_mcp_prism_spectrum_audit_modes_under_1000_token_schema(tmp_path: Path) -> None:
    grader = tmp_path / "math_grader.py"
    grader.write_text(
        "import re\n"
        "def grade_completion(completion, gold):\n"
        "    m = re.search(r'Final Answer:\\s*(.*)', completion)\n"
        "    return bool(m and m.group(1).strip().lower() == gold.strip().lower())\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # 1) tools/list remains strictly < 1,000 tokens
    resp_list = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    raw = json.dumps(resp_list, separators=(",", ":"), ensure_ascii=False)
    assert len(raw) / 4.0 < 1000

    # 2) prism_spectrum with audit="llm" surfaces eval scars & compression density
    res = srv.tool_prism_spectrum({"paths": ["math_grader.py"], "audit": "llm"})
    assert res["ok"] is True
    assert res["audit"]["mode"] == "llm"
    scar_types = {s["scar_type"] for s in res["audit"]["eval_grader_scars"]}
    assert "brittle_regex_or_string_grader" in scar_types
    assert res["audit"]["compression_density"]["hydration_lossless_pct"] == 100.0
