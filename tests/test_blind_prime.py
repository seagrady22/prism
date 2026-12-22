"""Tests for Blind / Address-Only Prime Normalization and Name-vs-Prime Phase Delta."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from unicodedata import category

import pytest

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


def test_prism_packet_blind_mode_across_all_five_modes_and_cache_isolation(tmp_path: Path) -> None:
    import pytest

    repo = tmp_path / "blind_pkt_repo"
    repo.mkdir()
    # Two files with DIFFERENT secret paths and DIFFERENT function/variable names,
    # containing one structurally identical operational prime (exact binning sort) plus distinct logic.
    f_alpha = repo / "acme_alpha_engine.py"
    f_alpha.write_text(
        "import hashlib\n"
        "from acme_internal_secret import vault_key\n\n"
        "def acme_bin_collapse_alpha(records: list[int], bucket_cap: int) -> list[int]:\n"
        "    counts = [0] * bucket_cap\n"
        "    for item in records:\n"
        "        if 0 <= item < bucket_cap:\n"
        "            counts[item] += 1\n"
        "    out = []\n"
        "    for idx in range(bucket_cap):\n"
        "        if counts[idx] > 0:\n"
        "            out.extend([idx] * counts[idx])\n"
        "    return out\n\n"
        "def acme_verify_digest_alpha(payload: bytes, expected_sig: str) -> bool:\n"
        "    digest = hashlib.sha256(payload).hexdigest()\n"
        "    if not expected_sig:\n"
        "        raise ValueError('missing')\n"
        "    return digest == expected_sig\n",
        encoding="utf-8",
    )
    f_beta = repo / "zeta_beta_pipeline.py"
    f_beta.write_text(
        "import hashlib\n"
        "from zeta_private_mod import secret_salt\n\n"
        "def zeta_histogram_rebuild_beta(values: list[int], max_slot: int) -> list[int]:\n"
        "    bins = [0] * max_slot\n"
        "    for val in values:\n"
        "        if 0 <= val < max_slot:\n"
        "            bins[val] += 1\n"
        "    result = []\n"
        "    for k in range(max_slot):\n"
        "        if bins[k] > 0:\n"
        "            result.extend([k] * bins[k])\n"
        "    return result\n\n"
        "def zeta_retry_gate_beta(attempts: int, limit: int, backlog: int) -> int:\n"
        "    if attempts < 0:\n"
        "        raise ValueError('neg')\n"
        "    if attempts >= limit:\n"
        "        return 0\n"
        "    if backlog > 100:\n"
        "        return max(1, limit - attempts)\n"
        "    return 1\n",
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    secret_tokens = (
        "acme_alpha_engine",
        "zeta_beta_pipeline",
        "acme_bin_collapse_alpha",
        "zeta_histogram_rebuild_beta",
        "acme_verify_digest_alpha",
        "zeta_retry_gate_beta",
        "acme_internal_secret",
        "zeta_private_mod",
    )

    # 1. Invalid blind type rejected cleanly
    with pytest.raises(ValueError, match="blind"):
        srv.tool_prism_packet({"paths": ["acme_alpha_engine.py"], "task": "audit", "blind": "yes"})

    # 2. mode="skeleton" — cache isolation (named first, then blind must NOT return cached named text)
    pk_named = srv.tool_prism_packet(
        {"paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"], "task": "audit hashlib", "mode": "skeleton"}
    )
    assert "acme_alpha_engine" in pk_named["packet"]
    pk_blind = srv.tool_prism_packet(
        {
            "paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"],
            "task": "audit hashlib",
            "mode": "skeleton",
            "blind": True,
        }
    )
    assert pk_blind["ok"] is True and pk_blind["blind"] is True
    assert pk_blind["raw_passthrough_files"] == []
    assert pk_blind["blind_file_map"] == {"@F0": "acme_alpha_engine.py", "@F1": "zeta_beta_pipeline.py"}
    assert "@F0 (.py)" in pk_blind["packet"] and "@F1 (.py)" in pk_blind["packet"]
    for tok in secret_tokens:
        assert tok not in pk_blind["packet"], f"leaked {tok!r} in blind skeleton packet"

    # Single tiny file must NOT raw-passthrough when blind=True
    pk_single_blind = srv.tool_prism_packet(
        {"paths": ["acme_alpha_engine.py"], "task": "audit hashlib", "mode": "skeleton", "blind": True}
    )
    assert pk_single_blind["raw_passthrough_files"] == []
    assert "acme_verify_digest_alpha" not in pk_single_blind["packet"]

    # 3. mode="mid_side" — renamed structurally identical primes collapse into MID · Identical!
    ms_blind = srv.tool_prism_packet(
        {
            "paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"],
            "task": "compare structure",
            "mode": "mid_side",
            "blind": True,
        }
    )
    assert ms_blind["ok"] is True and ms_blind["blind"] is True
    assert ms_blind["shared_identical_blocks"] >= 1
    assert ms_blind["blind_file_map"] == {"@F0": "acme_alpha_engine.py", "@F1": "zeta_beta_pipeline.py"}
    assert "blind=on" in ms_blind["packet"]
    for tok in secret_tokens:
        assert tok not in ms_blind["packet"], f"leaked {tok!r} in blind mid_side packet"

    # 4. mode="vocoder" — zero path/symbol leakage in full, stub, and @ring_diff_untested
    voc_blind = srv.tool_prism_packet(
        {
            "paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"],
            "task": "cross-modulate retry and digest",
            "mode": "vocoder",
            "blind": True,
        }
    )
    assert voc_blind["ok"] is True and voc_blind["blind"] is True
    assert "blind=on" in voc_blind["packet"]
    assert voc_blind["blind_file_map"]["@F0"] == "acme_alpha_engine.py"
    assert voc_blind["blind_file_map"]["@F1"] == "zeta_beta_pipeline.py"
    for tok in secret_tokens:
        assert tok not in voc_blind["packet"], f"leaked {tok!r} in blind vocoder packet"

    # 5. mode="ambisonic" — zero leakage across VBAP and W/X/Y/Z channels, identical prime in W
    amb_blind = srv.tool_prism_packet(
        {
            "paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"],
            "task": "compare hashlib and retry",
            "mode": "ambisonic",
            "blind": True,
        }
    )
    assert amb_blind["ok"] is True and amb_blind["blind"] is True
    assert amb_blind["bformat"]["shared_identical_blocks"] >= 1
    for tok in secret_tokens:
        assert tok not in amb_blind["packet"], f"leaked {tok!r} in blind ambisonic packet"

    # 6. mode="granular" — zero path/symbol leakage and deduplicates renamed identical grains
    gc_blind = srv.tool_prism_packet(
        {
            "paths": ["acme_alpha_engine.py", "zeta_beta_pipeline.py"],
            "task": "range extend ValueError",
            "mode": "granular",
            "blind": True,
        }
    )
    assert gc_blind["ok"] is True and gc_blind["blind"] is True
    assert "blind=on" in gc_blind["packet"]
    for tok in secret_tokens:
        assert tok not in gc_blind["packet"], f"leaked {tok!r} in blind granular packet"

    # 7. tools/list JSON schema remains strictly < 1,000 tokens with prism_packet.blind included
    resp_list = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    raw_schema = json.dumps(resp_list, separators=(",", ":"), ensure_ascii=False)
    assert len(raw_schema) / 4.0 < 1000.0
    pkt_def = [t for t in resp_list["result"]["tools"] if t["name"] == "prism_packet"][0]
    assert pkt_def["inputSchema"]["properties"]["blind"] == {"type": "boolean"}


def test_skeptic_regressions_recursive_fstring_tight_budget_and_cache_budget(tmp_path: Path) -> None:
    # 1. Recursive primitive-named functions keep recursive call identity while member access stays intact
    py_rec = "def read(x, stream):\n    return stream.read(1) if x == 0 else read(x - 1, stream)\n"
    norm_py = alpha_normalize_source(py_rec, "rec.py", defined_names=("read",))
    assert "def f0(v0, v1):" in norm_py.blind_source
    assert "v1.read(1)" in norm_py.blind_source
    assert "f0(v0 - 1, v1)" in norm_py.blind_source

    cpp_rec = "int read(int size) { return size > 0 ? read(size - 1) : 0; }\n"
    norm_cpp = alpha_normalize_source(cpp_rec, "rec.cpp", defined_names=("read",))
    assert "int f0(int v0)" in norm_cpp.blind_source
    assert "f0(v0 - 1)" in norm_cpp.blind_source

    # 2. Python f-string interpolations never leak parameter names and keep !r/!s/!a specifiers intact
    py_fstr = 'def secret_fn(user_ssn):\n    return f"hi {user_ssn} {user_ssn!r}"\n'
    norm_fstr = alpha_normalize_source(py_fstr, "fstr.py", defined_names=("secret_fn",))
    assert "user_ssn" not in norm_fstr.blind_source
    assert 'f"hi {v0} {v0!r}"' in norm_fstr.blind_source

    # 3. Strict budget_tokens=128 ceiling across all 5 prism_packet modes
    repo = tmp_path / "tight_repo"
    repo.mkdir()
    (repo / "big_a.py").write_text(
        "\n".join(
            f"def secret_alpha_{i}(x, y):\n    if x > {i}:\n        return x + y + {i}\n    return y\n"
            for i in range(30)
        ),
        encoding="utf-8",
    )
    (repo / "big_b.py").write_text(
        "\n".join(
            f"def secret_beta_{i}(a, b):\n    if a > {i}:\n        return a * b + {i}\n    return b\n"
            for i in range(30)
        ),
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(repo)])
    for mode in ("skeleton", "vocoder", "mid_side", "ambisonic", "granular"):
        res = srv.tool_prism_packet(
            {
                "paths": ["big_a.py", "big_b.py"],
                "task": "return",
                "mode": mode,
                "budget_tokens": 128,
                "blind": True,
            }
        )
        assert res["ok"] is True
        assert res["packet_tokens"] <= 128, f"{mode} overran budget: {res['packet_tokens']}"
        assert "secret_alpha_" not in res["packet"] and "secret_beta_" not in res["packet"]

    # 4. bounded_slack cache hit syncs requested budget_tokens in metadata and rendered footer
    p1 = srv.tool_prism_packet({"paths": ["big_a.py"], "task": "return", "mode": "skeleton", "budget_tokens": 512})
    p2 = srv.tool_prism_packet({"paths": ["big_a.py"], "task": "return", "mode": "skeleton", "budget_tokens": 490})
    assert p1["ok"] is True and p2["ok"] is True
    assert p2["budget_tokens"] == 490
    assert "| budget=490 tok" in p2["packet"]


def test_neon_skeptic_regressions_p0_p1_p2(tmp_path: Path) -> None:
    from prism.blind_prime import alpha_normalize_signature
    from prism.dsp_fx import ambisonic_bformat_encode
    from prism.skeleton_types import SkeletonEvent

    # P0-1: prism_skeleton forwards blind=True to all 4 non-skeleton modes
    r_p0 = tmp_path / "p0_repo"
    r_p0.mkdir()
    (r_p0 / "acme_vault.py").write_text(
        "def acme_secret_fn(x: str) -> str:\n    return x.upper()\n", encoding="utf-8"
    )
    (r_p0 / "zeta_vault.py").write_text(
        "def zeta_secret_fn(y: str) -> str:\n    return y.upper()\n", encoding="utf-8"
    )
    srv0 = PrismMCPServer(allowed_roots=[str(r_p0)])
    for m in ("mid_side", "vocoder", "ambisonic", "granular"):
        res = srv0.tool_prism_skeleton(
            {"paths": ["acme_vault.py", "zeta_vault.py"], "task": "upper acme_vault", "mode": m, "blind": True}
        )
        assert res["ok"] is True and res.get("blind") is True, m
        assert "blind_file_map" in res, m
        for leak in ("acme_vault", "zeta_vault", "acme_secret_fn", "zeta_secret_fn"):
            assert leak not in res["packet"], f"P0-1 leak {leak!r} in prism_skeleton(mode={m}, blind=True)"

    # P0-2: mid_side Fuzzy Mid Clustering never leaks raw const tables / docstrings / diffs
    r_fz = tmp_path / "fuzzy_repo"
    r_fz.mkdir()
    (r_fz / "alpha_cfg.py").write_text(
        "ACME_SECRET_PIPELINE = (\n"
        "    'alpha_stage_one', 'shared_stage_two', 'shared_stage_three',\n"
        "    'shared_stage_four', 'shared_stage_five', 'shared_stage_six',\n"
        "    'shared_stage_seven', 'shared_stage_eight', 'shared_stage_nine',\n"
        ")\n",
        encoding="utf-8",
    )
    (r_fz / "beta_cfg.py").write_text(
        "ZETA_SECRET_PIPELINE = (\n"
        "    'beta_stage_one', 'shared_stage_two', 'shared_stage_three',\n"
        "    'shared_stage_four', 'shared_stage_five', 'shared_stage_six',\n"
        "    'shared_stage_seven', 'shared_stage_eight', 'shared_stage_nine',\n"
        ")\n",
        encoding="utf-8",
    )
    srv_fz = PrismMCPServer(allowed_roots=[str(r_fz)])
    ms_fz = srv_fz.tool_prism_packet(
        {"paths": ["alpha_cfg.py", "beta_cfg.py"], "task": "pipeline", "mode": "mid_side", "blind": True}
    )
    assert "ACME_SECRET_PIPELINE" not in ms_fz["packet"]
    assert "ZETA_SECRET_PIPELINE" not in ms_fz["packet"]

    # P1-1: Rust lifetimes, C++14 digit separators, and Markdown backticks/apostrophes never leak
    rs = alpha_normalize_source(
        "fn acme_verify<'a>(acme_secret_token: &'a str) -> &'a str { acme_secret_token }",
        path="auth.rs",
    ).blind_source
    assert "acme_verify" not in rs and "acme_secret_token" not in rs

    cpp14 = alpha_normalize_source(
        "int a = 1'000; int acme_secret_val = acme_hidden_helper(a); int b = 2'000;",
        path="num.cpp",
    ).blind_source
    assert "acme_secret_val" not in cpp14 and "acme_hidden_helper" not in cpp14

    md = alpha_normalize_source(
        "Don't skip `acme_secret_deploy` in `acme_diff.py` because it's critical.",
        path="notes.md",
    ).blind_source
    assert "acme_secret_deploy" not in md and "acme_diff" not in md

    # P1-2: Mid-block Python grain with IndentationError still strips # comments and docstrings
    grain_py = (
        "        # don't leak acme_comment_secret; it's hidden\n"
        "        return acme_val\n"
        "def acme_next():\n"
        '    """Acme secret docstring."""\n'
        "    return 1\n"
    )
    ng = alpha_normalize_source(grain_py, path="grain.py").blind_source
    assert "acme_comment_secret" not in ng
    assert "Acme secret docstring" not in ng
    assert "acme_next" not in ng and "def f0(" in ng

    # P1-3: Concatenated and single-line suite Python docstrings are stripped
    doc_py = (
        "def acme_fn(acme_u):\n"
        '    "doc1 acme_secret " \\\n'
        '    "doc2"\n'
        "    return acme_u\n"
        'def acme_one(): """Secret acme_inline_doc"""\n'
    )
    nd = alpha_normalize_source(doc_py, path="doc.py").blind_source
    assert "acme_secret" not in nd and "acme_inline_doc" not in nd

    # P1-4: Task/query text is never echoed in blind packet headers
    for mode in ("skeleton", "mid_side", "granular"):
        res_t = srv0.tool_prism_packet(
            {
                "paths": ["acme_vault.py", "zeta_vault.py"],
                "task": "upper acme_vault::acme_secret_fn",
                "mode": mode,
                "blind": True,
            }
        )
        assert "acme_vault" not in res_t["packet"] and "acme_secret_fn" not in res_t["packet"], mode

    # P1-5: C++ qualified defined_names + JS spread (...values) + Rust range (0..end)
    cpp_m = alpha_normalize_source("int parse(int x) { return x + 1; }", path="v.cpp", defined_names=("Acme.parse",)).blind_source
    assert "int f0(int v0)" in cpp_m
    js_sp = alpha_normalize_source("function f(values) { return [...values]; }", path="a.js").blind_source
    assert "values" not in js_sp
    rs_rng = alpha_normalize_source("fn f(end: usize) { for i in 0..end {} }", path="a.rs").blind_source
    assert "end" not in rs_rng

    # P1-6: mode="mid_side" on 10-file directory with only 1 lexical match does NOT crash
    r_dir = tmp_path / "dir10"
    r_dir.mkdir()
    for i in range(10):
        body = "def unique_xyz_needle(): return 1\n" if i == 0 else f"def other_fn_{i}(): return {i}\n"
        (r_dir / f"m{i}.py").write_text(body, encoding="utf-8")
    srv_d = PrismMCPServer(allowed_roots=[str(r_dir)])
    res_d = srv_d.tool_prism_packet({"paths": ["."], "task": "unique_xyz_needle", "mode": "mid_side"})
    assert res_d["ok"] is True and len(res_d["files"]) >= 2

    # P1-7: ambisonic_bformat_encode with empty event signatures does NOT raise IndexError
    ev_empty = [
        SkeletonEvent(
            event_id=f"f.py::fn_{i}", path="f.py", kind="func", band="BUSINESS",
            start_line=i + 1, end_line=i + 1, signature="", body_terms=frozenset(),
            raw_tokens=10, full_tokens=10, stub_tokens=2, addr_tokens=2,
            novelty_crest=0.5, section_progress=i / 12.0,
        )
        for i in range(12)
    ]
    amb_e = ambisonic_bformat_encode({"f.py": "\n".join("pass" for _ in range(12))}, {"f.py": ev_empty}, budget_tokens=250)
    assert amb_e["packet_tokens"] <= 250

    # P2-1: alpha_normalize_signature preserves default string literals containing ' # ' or ' // '
    sig_s = alpha_normalize_signature(
        'def acme_split(acme_arg: str = "a # b", acme_other: int = 1) -> str:',
        path="a.py",
        symbol_name="acme_split",
    )
    assert '"a # b"' in sig_s and "acme_split" not in sig_s and "acme_arg" not in sig_s and "acme_other" not in sig_s

    # P2-2: tool_prism_skeleton(max_tokens=64, blind=True) strictly stays <= 64 tokens
    sk64 = srv0.tool_prism_skeleton(
        {"paths": ["acme_vault.py", "zeta_vault.py"], "max_tokens": 64, "passthrough_below_tokens": 0, "blind": True}
    )
    assert sk64["ok"] is True and sk64["skeleton_tokens"] <= 64


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("a.py", "def {f}({a}):\n    {b} = {a} * 2\n    return f\"{{{b}:02d}} {{{a}!r}}\" + {f}({b})\n"),
        ("cut.py", "def {f}({a}, {b},\n"),
        ("a.js", "export function {f}({a}) {{\n  const {b} = {a} * 2;\n  return {f}({b}).{a};\n}}\n"),
        ("a.ts", "export const {f} = async ({a}: number): Promise<{b}> => {a};\n"),
        ("a.cs", "public int {f}(int {a}) {{ return {a} * {b}; }}\n"),
        ("a.go", "func {f}({a} int) int {{ return {a} + {b} }}\n"),
        ("a.rs", "fn {f}({a}: u32) -> u32 {{ {a} + {b} }}\n"),
        ("a.ps1", "function Get-{f}(${a}) {{ ${b} = ${a} * 2; ${b} }}\n"),
        ("a.bas", "Function {f}({a})\n    {b} = {a} * 2\nEnd Function\n"),
        ("a.rb", "def {f}({a})\n  {b} = {a} * 2\nend\n"),
        ("a.sql", "SELECT {a}, {b} FROM {f} WHERE {a} > 3\n"),
        ("a.md", "## {f}\n\n`{a}` is not {b}.\n"),
    ],
)
@pytest.mark.parametrize(
    "names",
    [("größe_lesen", "länge", "Überall"), ("合計", "注文", "金額"), ("итог", "заказ", "сумма"), ("जोड़", "संख्या", "मूल्य"), ("re\u0301sume\u0301", "caf\u00e9", "e\u0301te\u0301")],
    ids=["German", "Japanese", "Russian", "Hindi", "accents of their own"],
)
def test_names_with_other_letters_are_hidden_like_any_other(path: str, source: str, names: tuple[str, str, str]) -> None:
    f, a, b = names
    if path == "a.py" and sys.version_info < (3, 12) and any(category(c) in ("Mn", "Mc") for c in "".join(names)):
        pytest.skip("tokenize cuts a name at such a sign before Python 3.12")
    norm = alpha_normalize_source(source.format(f=f, a=a, b=b), path)
    assert norm.blind_source == alpha_normalize_source(source.format(f="read_size", a="length", b="all_of_it"), path).blind_source
    assert set(names) <= set(norm.reverse_map)


def test_fstring_operators_quotes_and_regex_flags_preserved() -> None:
    import re
    from prism.blind_prime import _with_other_letters

    src = "def f(é, 合計):\n    return f\"{é != 合計} {'é'} {é:02d}\"\n"
    norm = alpha_normalize_source(src, "a.py")
    assert "合計" not in norm.blind_source
    assert "'é'" in norm.blind_source
    assert "!= " in norm.blind_source
    flagged = re.compile(r"[A-Za-z_][A-Za-z0-9_]*", re.MULTILINE | re.DOTALL)
    upgraded = _with_other_letters(flagged)
    assert (upgraded.flags & (re.MULTILINE | re.DOTALL)) == (re.MULTILINE | re.DOTALL)
