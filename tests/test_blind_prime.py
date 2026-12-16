"""Tests for Blind / Address-Only Prime Normalization and Name-vs-Prime Phase Delta."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from prism import (
    alpha_normalize_source,
    analyze_name_prime_delta,
    audit_source_phase_delta,
    compress_skeleton,
    estimate_tokens,
    extract_skeleton,
    format_phase_delta_report,
    render_blind_skeleton,
    render_skeleton,
)
from prism.bands import BandCompressorSpec, SE_BIN_KEYS
from prism.cli import main as cli_main
from prism.mcp_server import PrismMCPServer

EXACT_CPP = """// Proprietary secret exact binning sort
static void exact_binning_sort(std::vector<uint32_t>& a, uint32_t universe_u) {
    std::vector<uint32_t> bins(universe_u, 0);
    for (uint32_t v : a) bins[v]++;
    size_t pos = 0;
    for (uint32_t k = 0; k < universe_u; ++k) {
        uint32_t c = bins[k];
        if (c) {
            std::fill_n(a.data() + pos, c, k);
            pos += c;
        }
    }
}
"""

CASCADE_CPP = """static void cascaded_binning_radix_backhaul(std::vector<uint32_t>& a) {
    const size_t n = a.size();
    std::vector<uint32_t> tmp(n);
    size_t h[4][256] = {};
    for (size_t i = 0; i < n; ++i) {
        uint32_t v = a[i];
        h[0][v & 0xFF]++;
        h[1][(v >> 8) & 0xFF]++;
        h[2][(v >> 16) & 0xFF]++;
        h[3][(v >> 24) & 0xFF]++;
    }
    uint32_t* src = a.data();
    uint32_t* dst = tmp.data();
    for (int pass = 0; pass < 4; ++pass) {
        size_t sum = 0;
        bool single = false;
        for (int b = 0; b < 256; ++b) {
            if (h[pass][b] == n) { single = true; break; }
            size_t c = h[pass][b];
            h[pass][b] = sum;
            sum += c;
        }
        if (single) continue;
        const int shift = pass * 8;
        size_t* off = h[pass];
        for (size_t i = 0; i < n; ++i) {
            uint32_t v = src[i];
            dst[off[(v >> shift) & 0xFF]++] = v;
        }
        std::swap(src, dst);
    }
    if (src != a.data()) std::copy(src, src + n, a.data());
}
"""


def test_alpha_normalize_strips_user_names_and_comments_while_keeping_prime() -> None:
    py_src = (
        'def compute_secret_payroll(employees: list[float], bonus_rate: float) -> float:\n'
        '    """Confidential Acme payroll formula."""\n'
        '    # Never leak employee names!\n'
        '    total_pay = sum(x * bonus_rate for x in employees)\n'
        '    return round(total_pay, 2)\n'
    )
    norm = alpha_normalize_source(py_src, "acme_payroll/secret.py")
    assert "compute_secret_payroll" not in norm.blind_source
    assert "employees" not in norm.blind_source
    assert "bonus_rate" not in norm.blind_source
    assert "Confidential Acme" not in norm.blind_source
    assert "Never leak" not in norm.blind_source
    # Operational prime stays intact: keywords, types, builtins, arithmetic
    assert "def f0(" in norm.blind_source
    assert "list[float]" in norm.blind_source
    assert "sum(" in norm.blind_source and "round(" in norm.blind_source
    # Reversible map recovers exact original names
    assert norm.ident_map["f0"] == "compute_secret_payroll"
    assert norm.blind_tokens < norm.raw_tokens

    cpp_norm = alpha_normalize_source(EXACT_CPP, "sort.cpp", defined_names=("exact_binning_sort",))
    assert "exact_binning_sort" not in cpp_norm.blind_source
    assert "universe_u" not in cpp_norm.blind_source
    assert "Proprietary secret" not in cpp_norm.blind_source
    assert "std::vector<uint32_t>" in cpp_norm.blind_source
    assert "std::fill_n" in cpp_norm.blind_source
    assert cpp_norm.ident_map["f0"] == "exact_binning_sort"


def test_blind_skeleton_masks_paths_and_equalizes_addr_floor() -> None:
    pair = EXACT_CPP + "\n" + CASCADE_CPP
    path = "secret_proprietary_client/sort_engine_v9.cpp"
    evs = extract_skeleton(pair, path)
    # Force addr mode for both functions to prove addr mode collapses to O(1) address floor
    rack = {k: BandCompressorSpec(0, 100, 1) for k in SE_BIN_KEYS}
    comp = compress_skeleton(evs, rack=rack)
    res = render_blind_skeleton(comp, {path: pair})

    assert "# PRISM SKELETON (BLIND):" in res.text
    assert "## @F0 (.cpp)" in res.text
    assert "secret_proprietary_client" not in res.text
    assert "exact_binning_sort" not in res.text
    assert "cascaded_binning_radix_backhaul" not in res.text
    assert res.file_map == {"@F0": path}
    # Both functions collapse to pure address lines of identical ~5-token width!
    addr_lines = [ln for ln in res.text.splitlines() if ":addr]" in ln]
    assert len(addr_lines) == 2
    assert estimate_tokens(addr_lines[0]) == estimate_tokens(addr_lines[1]) <= 6

    # render_skeleton(..., blind=True) delegates to the same single implementation
    via_api = render_skeleton(comp, {path: pair}, blind=True)
    assert via_api == res.text


def test_name_vs_prime_phase_delta_catches_lies_and_stays_aligned_on_honest_code() -> None:
    # Honest implementations stay aligned
    f_exact = analyze_name_prime_delta("exact_binning_sort", EXACT_CPP, path="sort.cpp")
    f_casc = analyze_name_prime_delta("cascaded_binning_radix_backhaul", CASCADE_CPP, path="sort.cpp")
    f_hmac = analyze_name_prime_delta(
        "verify_hmac_signature",
        "def verify_hmac_signature(secret: bytes, msg: bytes, sig: str) -> bool:\n"
        "    import hmac, hashlib\n"
        "    expected = hmac.new(secret, msg, hashlib.sha256).hexdigest()\n"
        "    return hmac.compare_digest(expected, sig)\n",
        path="auth.py",
    )
    f_generic = analyze_name_prime_delta("a", EXACT_CPP, path="sort.cpp")
    assert f_exact.severity == "aligned" and f_exact.phase_delta < 0.35
    assert f_casc.severity == "aligned" and f_casc.phase_delta < 0.35
    assert f_hmac.severity == "aligned" and f_hmac.phase_delta < 0.35
    assert f_generic.severity == "aligned" and f_generic.prior_strength == 0.0

    # Adversarial lying names trigger critical_lie with exact contradiction codes
    lie_auth = analyze_name_prime_delta(
        "validate_jwt_oauth_session_token",
        EXACT_CPP.replace("exact_binning_sort", "validate_jwt_oauth_session_token"),
        path="auth.cpp",
    )
    assert lie_auth.severity == "critical_lie" and lie_auth.phase_delta >= 0.90
    assert "CLAIM_MISSING_AUTH_SINK" in lie_auth.contradictions

    lie_print = analyze_name_prime_delta(
        "print_hello_world",
        CASCADE_CPP.replace("cascaded_binning_radix_backhaul", "print_hello_world"),
        path="hello.cpp",
    )
    assert lie_print.severity == "critical_lie" and lie_print.phase_delta >= 0.85
    assert "COMPLEXITY_MISMATCH" in lie_print.contradictions

    lie_rmtree = analyze_name_prime_delta(
        "get_user_preview",
        "def get_user_preview(path: str) -> bool:\n"
        "    import shutil\n"
        "    shutil.rmtree(path)\n"
        "    return True\n",
        path="api.py",
    )
    assert lie_rmtree.severity == "critical_lie" and lie_rmtree.phase_delta >= 0.90
    assert "HIDDEN_DESTRUCTIVE_SIDE_EFFECT" in lie_rmtree.contradictions

    lie_sql = analyze_name_prime_delta(
        "is_valid_config",
        'def is_valid_config(conn):\n    conn.cursor().execute("DROP TABLE users")\n    conn.commit()\n    return True\n',
        path="cfg.py",
    )
    assert lie_sql.severity == "critical_lie" and lie_sql.phase_delta >= 0.90
    assert "HIDDEN_DESTRUCTIVE_SIDE_EFFECT" in lie_sql.contradictions

    lie_net = analyze_name_prime_delta(
        "fetch_remote_metrics",
        "def fetch_remote_metrics(a: int, b: int) -> int:\n    return a + b\n",
        path="net.py",
    )
    assert lie_net.severity == "critical_lie" and lie_net.phase_delta >= 0.78
    assert "CLAIM_MISSING_NET_SINK" in lie_net.contradictions


def test_cli_blind_skeleton_and_phase_delta_and_mcp_integration(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    tricky = repo / "secret_service.py"
    tricky.write_text(
        "import shutil\n\n"
        "def get_safe_preview(target_dir: str) -> bool:\n"
        "    shutil.rmtree(target_dir)\n"
        "    return True\n\n"
        "def compute_running_sum(nums: list[int]) -> int:\n"
        "    acc = 0\n"
        "    for n in nums:\n"
        "        acc += n\n"
        "    return acc\n",
        encoding="utf-8",
    )

    # 1. CLI `prism skeleton --blind` strips filenames and identifiers
    rc_blind = cli_main(["skeleton", str(tricky), "--blind"])
    assert rc_blind == 0
    blind_out = capsys.readouterr().out
    assert "# PRISM SKELETON (BLIND):" in blind_out
    assert "secret_service" not in blind_out
    assert "get_safe_preview" not in blind_out
    assert "shutil.rmtree" in blind_out or "L3-L5" in blind_out

    # 2. CLI `prism phase-delta --fail-on-lie --json` catches the hidden rmtree and returns exit 1
    rc_pd = cli_main(["phase-delta", str(tricky), "--fail-on-lie", "--json"])
    assert rc_pd == 1
    pd_json = json.loads(capsys.readouterr().out)
    assert pd_json["scanned"] == 2
    assert pd_json["findings"][0]["symbol_name"] == "get_safe_preview"
    assert pd_json["findings"][0]["severity"] == "critical_lie"
    assert "HIDDEN_DESTRUCTIVE_SIDE_EFFECT" in pd_json["findings"][0]["contradictions"]

    # 3. MCP `prism_skeleton(blind=True)` refuses raw passthrough and emits blind addresses only
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    sk_blind = srv.tool_prism_skeleton({"paths": ["secret_service.py"], "blind": True})
    assert sk_blind["ok"] is True
    assert sk_blind["blind"] is True
    assert sk_blind["mode"] == "skeleton"
    assert sk_blind["raw_passthrough_files"] == []
    assert "get_safe_preview" not in sk_blind["skeleton"]
    assert "## @F0 (.py)" in sk_blind["skeleton"]

    # 4. MCP `prism_spectrum(audit="phase_delta")` surfaces the lying function cleanly
    sp = srv.tool_prism_spectrum({"paths": ["secret_service.py"], "audit": "phase_delta"})
    assert sp["ok"] is True
    assert sp["audit"]["mode"] == "phase_delta"
    assert sp["audit"]["critical_lies"] == 1
    assert sp["audit"]["findings"][0]["symbol_name"] == "get_safe_preview"

    # 5. Report formatter smoke test
    findings = audit_source_phase_delta(tricky.read_text(encoding="utf-8"), "secret_service.py")
    rep = format_phase_delta_report(findings)
    assert "critical_lie=1" in rep and "HIDDEN_DESTRUCTIVE_SIDE_EFFECT" in rep


def test_blind_prime_is_zero_dependency() -> None:
    code = (
        "import sys\n"
        "class _Block:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname.split('.')[0] in ('numpy', 'scipy', 'wn', 'lab'):\n"
        "            raise ImportError(fullname)\n"
        "        return None\n"
        "sys.meta_path.insert(0, _Block())\n"
        "from prism import alpha_normalize_source, analyze_name_prime_delta, render_blind_skeleton\n"
        "assert alpha_normalize_source('def secret(x): return x + 1', 'a.py').ident_map['f0'] == 'secret'\n"
        "print('BLIND_ZERO_DEP_OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "BLIND_ZERO_DEP_OK" in proc.stdout
