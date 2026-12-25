"""Tests for Option-A In-VM Prism SPL Agent (`prism/spl_agent.py`) and `virtio-serial` secret-proxy relay."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading

import pytest

from prism.helix import run_double_helix
from prism.security_gate import SecurityError
from prism.spl_agent import (
    DUMMY_KEY_PREFIX,
    SPLGuestToolbox,
    StreamProxyTransport,
    VirtioSecretProxyRelay,
    assert_zero_real_keys_in_env,
    build_virtio_qemu_args,
    parse_agent_verdict,
    run_spl_agent_loop,
    validate_proxy_frame,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "laws").mkdir(parents=True)
    (repo / "src" / "pitch.py").write_text(
        "def transpose(step: int) -> str:\n"
        "    return 'C' if step % 12 == 0 else 'D'\n",
        encoding="utf-8",
    )
    (repo / "laws" / "pitch.ac").write_text(
        "domain pitch\n\n"
        "law octave\n"
        "    for step in [0, 12]\n"
        "    expect pitch_class = 0\n",
        encoding="utf-8",
    )
    (repo / ".env").write_text("SECRET_TOKEN=must_never_leak\n", encoding="utf-8")
    return repo


def test_assert_zero_real_keys_in_env_and_proxy_frame_validation() -> None:
    # Safe guest env with revocable dummy key passes
    assert_zero_real_keys_in_env(
        {
            "PATH": "/usr/bin",
            "SPL_UNIT_DUMMY_KEY": f"{DUMMY_KEY_PREFIX}A0_abc1234",
        }
    )

    # Any real provider API key pattern fails closed
    for env_k, fake_real_key in (
        ("ANTHROPIC_API_KEY", "sk-ant-api03-abcdefghijklmnopqrstuvwx"),
        ("OPENAI_API_KEY", "sk-proj-1234567890abcdefghijklmnop"),
        ("GEMINI_API_KEY", "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123"),
    ):
        with pytest.raises(SecurityError, match="zero-key invariant"):
            assert_zero_real_keys_in_env({env_k: fake_real_key})

    dummy = f"{DUMMY_KEY_PREFIX}A1_deadbeef"
    # Valid Anthropic, OpenAI, Gemini frames pass
    prov, meth, path, hdrs, _ = validate_proxy_frame(
        {
            "v": 1,
            "provider": "anthropic",
            "method": "POST",
            "path": "/v1/messages",
            "headers": {"x-api-key": dummy},
            "body": {"model": "anthropic-default"},
        }
    )
    assert (prov, meth, path) == ("anthropic", "POST", "/v1/messages")
    assert hdrs["x-api-key"] == dummy

    assert validate_proxy_frame(
        {
            "v": 1,
            "provider": "openai",
            "method": "POST",
            "path": "/v1/chat/completions",
            "headers": {"Authorization": f"Bearer {dummy}"},
            "body": {},
        }
    )[0] == "openai"

    assert validate_proxy_frame(
        {
            "v": 1,
            "provider": "gemini",
            "method": "POST",
            "path": "/v1beta/models/gemini-2.5-pro:generateContent",
            "headers": {"x-goog-api-key": dummy},
            "body": {},
        }
    )[0] == "gemini"

    # Invalid frames fail closed
    bad_frames = [
        {"v": 2, "provider": "anthropic", "path": "/v1/messages", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "evil", "path": "/v1/messages", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "anthropic", "method": "DELETE", "path": "/v1/messages", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "anthropic", "path": "/v1/messages/../admin", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "anthropic", "path": "/v1/%2e%2e/admin", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "anthropic", "path": "/v2/billing", "headers": {"x-api-key": dummy}},
        {"v": 1, "provider": "anthropic", "path": "/v1/messages", "headers": {}},
        {"v": 1, "provider": "anthropic", "path": "/v1/messages", "headers": {"x-api-key": "sk-ant-realkey000000000000"}},
    ]
    for bf in bad_frames:
        with pytest.raises(SecurityError):
            validate_proxy_frame(bf)

    qargs = build_virtio_qemu_args("/tmp/a0.sock")
    assert "-chardev" in qargs and "virtio-serial-device" in qargs
    assert any("server=off" in a for a in qargs)
    assert any("name=spl.secret.proxy" in a for a in qargs)

    # Forbidden headers (Host / CRLF in header name) fail closed
    for bad_hdrs in (
        {"x-api-key": dummy, "Host": "evil.example"},
        {"x-api-key": dummy, "X-Bad\r\nInject": "1"},
    ):
        with pytest.raises(SecurityError):
            validate_proxy_frame({"v": 1, "provider": "anthropic", "path": "/v1/messages", "headers": bad_hdrs})


def test_guest_toolbox_confinement_and_prism_tools(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path)
    out_dir = tmp_path / "out"
    tb = SPLGuestToolbox(repo, out_dir)

    ls = tb.execute("list_files", {})
    assert ls["ok"] is True
    assert "src/pitch.py" in ls["files"]
    assert "laws/pitch.ac" in ls["files"]
    assert ".env" not in ls["files"]

    sk = tb.execute("prism_skeleton", {"paths": ["src/pitch.py"], "task": "transpose"})
    assert sk["ok"] is True and "transpose" in sk["skeleton"]

    hy = tb.execute("prism_hydrate", {"path": "src/pitch.py", "lines": ["1-2"]})
    assert hy["ok"] is True and "def transpose" in hy["spans"][0]["source"]

    ac_chk = tb.execute("prism_ac_check", {"path": "laws/pitch.ac"})
    assert ac_chk["ok"] is True and ac_chk["domain"] == "pitch" and ac_chk["laws"] == ["octave"]

    ac_as = tb.execute("prism_ac_assess", {"path": "laws/pitch.ac", "inputs": {"step": 0}})
    assert ac_as["ok"] is True and ac_as["assessment"]["verified"]["pitch_class"] == {"$rational": "0"}

    df = tb.execute("prism_defects", {"paths": ["src/pitch.py"]})
    assert df["ok"] is True and df["findings"] == []

    wr = tb.execute("write_artifact", {"name": "verdict.txt", "content": "HOLDS\n"})
    assert wr["ok"] is True and (out_dir / "verdict.txt").read_text(encoding="utf-8") == "HOLDS\n"

    # Security boundaries: path traversal, denied .env, unsafe artifact names, malformed inputs all fail closed
    assert tb.execute("prism_hydrate", {"path": "../outside.txt"})["ok"] is False
    assert tb.execute("prism_hydrate", {"path": ".env"})["ok"] is False
    assert tb.execute("write_artifact", {"name": "../escape.txt", "content": "x"})["ok"] is False
    assert tb.execute("prism_ac_assess", {"path": "laws/pitch.ac", "inputs": "not_a_dict"})["ok"] is False
    assert tb.execute("prism_ac_continue", {"path": "laws/pitch.ac", "base": 1})["ok"] is True
    assert not (tmp_path / "escape.txt").exists()


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="virtio-serial Unix socket relay requires POSIX socket.AF_UNIX")
def test_virtio_relay_and_in_vm_agent_loop_end_to_end(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path)
    out_dir = tmp_path / "out"
    dummy_key = f"{DUMMY_KEY_PREFIX}A1_1234567"
    seen_requests: list[tuple[str, str]] = []

    class _MockSecretProxyHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            seen_requests.append((self.path, self.headers.get("x-api-key", "")))

            turn_idx = len(seen_requests)
            if turn_idx == 1:
                body = {
                    "id": "msg_1",
                    "type": "message",
                    "content": [
                        {"type": "text", "text": "Inspecting pitch.py and pitch.ac inside SPL VM."},
                        {"type": "tool_use", "id": "t1", "name": "prism_skeleton", "input": {"paths": ["src/pitch.py"]}},
                        {"type": "tool_use", "id": "t2", "name": "prism_ac_check", "input": {"path": "laws/pitch.ac"}},
                        {"type": "tool_use", "id": "t3", "name": "prism_ac_assess", "input": {"path": "laws/pitch.ac", "inputs": {"step": 0}}},
                    ],
                }
            else:
                # Confirm tool results made it back to turn 2
                assert any(m.get("role") == "user" and isinstance(m.get("content"), list) for m in payload["messages"])
                body = {
                    "id": "msg_2",
                    "type": "message",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "motion: CODE_BURN_DOWN\n"
                                "goalpost_integrity: INTACT\n"
                                "next_distinguishing_case: step=-13 -> note=B\n"
                                "verdict: HOLDS\n"
                            ),
                        }
                    ],
                }
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockSecretProxyHandler)
    port = srv.server_address[1]
    srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_thread.start()

    # Keep Unix socket path short for macOS 104-char AF_UNIX path limit
    sock_path = Path("/tmp") / f"prism_spl_relay_{os.getpid()}_{port}.sock"
    relay = VirtioSecretProxyRelay(sock_path, f"http://127.0.0.1:{port}", expected_dummy_key=dummy_key)
    relay.start()
    try:
        transport = StreamProxyTransport(sock_path)
        rep = run_spl_agent_loop(
            provider="anthropic",
            model="anthropic-default",
            dummy_key=dummy_key,
            brief="Verify laws/pitch.ac against src/pitch.py",
            repo_root=repo,
            out_dir=out_dir,
            transport=transport,
            slot_id="A1",
            check_guest_env=False,
        )
        assert rep["ok"] is True
        assert rep["tool_calls"] == 3
        assert all(t["ok"] for t in rep["tool_trace"])
        assert rep["verdict"]["motion"] == "CODE_BURN_DOWN"
        assert rep["verdict"]["goalpost_integrity"] == "INTACT"
        assert rep["verdict"]["verdict"] == "HOLDS"
        assert "src/pitch.py" in rep["cited_paths"]
        assert "laws/pitch.ac" in rep["cited_paths"]
        assert (out_dir / "A1_verdict.json").is_file()
        assert relay.requests_forwarded == 2
        assert relay.requests_blocked == 0
        assert seen_requests == [
            ("/anthropic/v1/messages", dummy_key),
            ("/anthropic/v1/messages", dummy_key),
        ]

        # Mismatched dummy token over Unix socket is blocked with 403
        bad_resp = transport.send(
            "anthropic",
            "/v1/messages",
            {"x-api-key": f"{DUMMY_KEY_PREFIX}WRONG_SLOT"},
            {"model": "anthropic-default"},
        )
        assert bad_resp["status"] == 403
        assert relay.requests_blocked == 1
    finally:
        relay.stop()
        srv.shutdown()
        srv.server_close()


def test_in_vm_agent_double_helix_dry_run_and_staged_briefs(tmp_path: Path) -> None:
    # Build tiny 2-commit git repo
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.com",
    )

    def _git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)

    _git("init", "-b", "main")
    (repo / "src").mkdir()
    (repo / "laws").mkdir()
    (repo / "src" / "pitch.py").write_text("def transpose(step: int) -> str:\n    return 'C'\n", encoding="utf-8")
    (repo / "laws" / "pitch.ac").write_text(
        "domain pitch\n\nlaw octave\n    for step in [0, 12]\n    expect pitch_class = 0\n",
        encoding="utf-8",
    )
    _git("add", ".")
    _git("commit", "-m", "initial")

    (repo / "src" / "pitch.py").write_text(
        "def transpose(step: int) -> str:\n    return 'C' if step % 12 == 0 else 'D'\n", encoding="utf-8"
    )
    (repo / "laws" / "pitch.ac").write_text(
        "domain pitch\n\n"
        "law octave\n"
        "    for step in [0, 12]\n"
        "    expect pitch_class = 0\n\n"
        "law fifth\n"
        "    for step in [7, 19]\n"
        "    expect pitch_class = 7\n",
        encoding="utf-8",
    )
    _git("add", ".")
    _git("commit", "-m", "add step 12")

    st_dir = tmp_path / "in_vm_state"
    res = run_double_helix(
        repo,
        partners="claude,codex",
        stagger=1,
        in_vm_agent=True,
        materialize_snapshots=True,
        state_dir=st_dir,
        include_working_tree=False,
    )
    assert res["ok"] is True
    assert res["spl_pool"]["in_vm_agent"] is True
    assert res["spl_pool"]["agent_spl_count"] == 4
    assert res["tag_team"]["mode"] == "in_vm_spl_agent_dry_run"
    assert set(res["tag_team"]["strands"]) == {"A0", "B0", "A1", "B1"}

    # User working copy MUST NOT have any .helix_brief_*.md files
    assert not list(repo.glob(".helix_brief_*.md"))

    after_sha = res["staggered_cell"]["after_short_sha"]
    for u in res["spl_pool"]["units"]:
        assert u["brief_staged"] is True
        assert "python3 -m prism.spl_agent" in u["spl"]["guest_cmd"]
        assert "--proxy-dev /dev/vport0p1" in u["spl"]["guest_cmd"]
        assert "-device" in u["virtio_proxy"]["qemu_args"]
        staged_brief = Path(u["snapshot_root"]) / f".helix_brief_{u['slot_id']}.md"
        assert staged_brief.is_file()
        if u["hindsight_blind"]:
            assert after_sha not in staged_brief.read_text(encoding="utf-8")

    # Sanity check parse_agent_verdict handles BOTH `key: VAL` and `key(VAL)` prompt syntax!
    pv = parse_agent_verdict("Motion: AC_EXPANDING\ngoalpost_integrity = INTACT\nverdict: **HOLDS**\n")
    assert pv["motion"] == "AC_EXPANDING" and pv["verdict"] == "HOLDS"
    pv_paren = parse_agent_verdict("motion(CODE_BURN_DOWN)\ngoalpost_integrity(DRIFT)\nverdict(FAULT)\n")
    assert pv_paren["motion"] == "CODE_BURN_DOWN"
    assert pv_paren["goalpost_integrity"] == "DRIFT"
    assert pv_paren["verdict"] == "FAULT"


def test_spl_guest_toolbox_prism_ac_probe(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    out_dir = tmp_path / "out"
    repo.mkdir()
    out_dir.mkdir()
    ac_src = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "pubchem_stoich.ac"
    (repo / "pubchem.ac").write_text(ac_src.read_text(encoding="utf-8"), encoding="utf-8")

    tb = SPLGuestToolbox(repo, out_dir)
    res = tb.execute("prism_ac_probe", {"path": "pubchem.ac", "prior_laws": 5, "limit": 3})
    assert res["ok"] is True
    assert res["domain"] == "pubchem_stoich"
    assert len(res["probes"]) == 3
    assert res["probes"][0]["distinguishes"] is True
    assert "dbe" in res["probes"][0]["divergent"]

    # One-shot `prism_ac_audit` combines compiled formulas, MDL compression, and diversified empty-space probes!
    aud = tb.execute("prism_ac_audit", {"path": "pubchem.ac", "prior_laws": 5, "limit": 3})
    assert aud["ok"] is True
    assert aud["domain"] == "pubchem_stoich"
    assert "dbe" in aud["formulas"]
    assert aud["compression"]["outputs"]["dbe"]["posture"] == "COMPRESSING_LAW"
    assert aud["probes"] and aud["probes"][0]["distinguishes"] is True
    assert isinstance(aud["invariants"], list)

    # Cross-output conservation laws flow through in-VM SPL `prism_ac_audit` (Euler V+F-E=2!)
    plat_src = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "platonic_geometry.ac"
    (repo / "platonic.ac").write_text(plat_src.read_text(encoding="utf-8"), encoding="utf-8")
    plat_aud = tb.execute("prism_ac_audit", {"path": "platonic.ac", "limit": 3})
    assert plat_aud["ok"] is True
    assert any(inv["equation"] == "faces + vertices - edges = 2" for inv in plat_aud["invariants"])

    # Round-trip wire rationals (`{"$rational": "7/10"}`) AND finite JSON floats from `prism_ac_audit`
    # straight back into `prism_ac_assess`, plus Z-lattice invariant propagation!
    ec_src = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "electrical_circuits.ac"
    (repo / "circuits.ac").write_text(ec_src.read_text(encoding="utf-8"), encoding="utf-8")
    ec_aud = tb.execute("prism_ac_audit", {"path": "circuits.ac", "limit": 4})
    assert ec_aud["ok"] is True
    assert any(inv["kind"] == "lattice_conservation" and inv["equation"] == "total_bins - neg_bins - pos_bins = 1" for inv in ec_aud["invariants"])
    knee = next(p for p in ec_aud["probes"] if p["kind"] == "guard_knee")
    assert knee["inputs"] == {"v_src": {"$rational": "7/10"}}

    rep_rat = tb.execute("prism_ac_assess", {"path": "circuits.ac", "inputs": knee["inputs"]})
    assert rep_rat["ok"] is True
    assert rep_rat["assessment"]["predicted"]["v_diode_out"] == {"$rational": "0"}

    rep_flt = tb.execute("prism_ac_assess", {"path": "circuits.ac", "inputs": {"v_src": 1.7}})
    assert rep_flt["ok"] is True
    assert rep_flt["assessment"]["predicted"]["v_diode_out"] == {"$rational": "1"}

    # Malformed or non-canonical rationals fail closed cleanly without misreporting contradiction
    for bad in ({"$rational": "1/0"}, {"$rational": " 1/2 "}, {"$rational": "1e500"}):
        bad_rat = tb.execute("prism_ac_assess", {"path": "circuits.ac", "inputs": {"v_src": bad}})
        assert bad_rat["ok"] is False and not bad_rat.get("contradiction")


def test_spl_guest_toolbox_prism_ac_diff_and_learn_loop(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    out_dir = tmp_path / "out"
    repo.mkdir()
    out_dir.mkdir()
    laws_dir = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws"
    (repo / "codata_si.ac").write_text((laws_dir / "codata_si.ac").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "si_molar.ac").write_text((laws_dir / "si_molar_electrochem.ac").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "platonic.ac").write_text((laws_dir / "platonic_geometry.ac").read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "pricing.ac").write_text(
        "domain pricing\n\n"
        "law standard\n"
        "    for x in [1, 2, 3]\n"
        "    expect cost = 2 * x\n\n"
        "law bulk_revision\n"
        "    for x in [10, 20, 30]\n"
        "    expect cost = x\n",
        encoding="utf-8",
    )

    tb = SPLGuestToolbox(repo, out_dir)
    assert any(spec["name"] == "prism_ac_diff" for spec in tb.tool_specs())

    # 1. File-to-file semantic diff inside confined repo root
    d_si = tb.execute("prism_ac_diff", {"old_path": "codata_si.ac", "new_path": "si_molar.ac", "limit": 4})
    assert d_si["ok"] is True
    assert d_si["old_domain"] == "codata_si_space"
    assert d_si["new_domain"] == "si_molar_electrochem"
    assert "h_exp" in d_si["formulas"]["changed"]
    assert "kb_exp" in d_si["formulas"]["added"]
    assert d_si["broken_prior_expectations"]
    assert any(p.get("distinguishes") for p in d_si["probes"])
    assert "codata_si.ac" in tb.cited_paths and "si_molar.ac" in tb.cited_paths

    # 2. Closed-loop `prism_ac_learn` -> `prism_ac_diff(old_path, new_source=proposed_source)`
    learned = tb.execute(
        "prism_ac_learn",
        {
            "path": "pricing.ac",
            "base": 1,
            "evidence": [
                {"inputs": {"x": 4}, "expected": {"cost": 8}},
                {"inputs": {"x": 5}, "expected": {"cost": 10}},
                {"inputs": {"x": 15}, "expected": {"cost": 15}},
            ],
        },
    )
    assert learned["ok"] is True and learned["proposals"] >= 1 and learned["proposed_source"]
    d_loop = tb.execute(
        "prism_ac_diff",
        {"old_path": "pricing.ac", "new_source": learned["proposed_source"], "limit": 4},
    )
    assert d_loop["ok"] is True
    assert "cost" in d_loop["formulas"]["changed"]
    assert d_loop["invariants"]["lost"] == []
    assert any(p.get("distinguishes") for p in d_loop["probes"])

    # 3. Conservation-law loss veto preview (breaking Euler's V + F - E = 2)
    broken_euler = (repo / "platonic.ac").read_text(encoding="utf-8").replace(
        "expect faces = 20", "expect faces = 21"
    )
    d_euler = tb.execute("prism_ac_diff", {"old_path": "platonic.ac", "new_source": broken_euler, "limit": 3})
    assert d_euler["ok"] is True
    assert "faces + vertices - edges = 2" in d_euler["invariants"]["lost"]

    # 4. Fail-closed confinement and argument validation
    assert tb.execute("prism_ac_diff", {"old_path": "../outside.ac", "new_path": "pricing.ac"})["ok"] is False
    assert tb.execute("prism_ac_diff", {"old_path": "pricing.ac", "old_source": "domain a", "new_path": "pricing.ac"})["ok"] is False
    assert tb.execute("prism_ac_diff", {"old_path": "pricing.ac"})["ok"] is False
    assert tb.execute("prism_ac_diff", {"old_path": "pricing.ac", "new_source": "x" * 300_000})["ok"] is False

    # 5. In-VM `prism_ac_codegen` + `prism_defects` boundary-defect visibility
    assert any(spec["name"] == "prism_ac_codegen" for spec in tb.tool_specs())
    cg_jl = tb.execute("prism_ac_codegen", {"path": "platonic.ac", "language": "julia"})
    assert cg_jl["ok"] is True
    assert cg_jl["domain"] == "platonic_geometry"
    assert "Rational{BigInt}" in cg_jl["code"]
    assert "faces + vertices - edges = 2" in cg_jl["code"]
    assert tb.execute("prism_ac_codegen", {"path": "../outside.ac", "language": "python"})["ok"] is False
    assert tb.execute("prism_ac_codegen", {"path": "platonic.ac", "language": "cobol"})["ok"] is False

    (repo / "bad_boundary.py").write_text(
        "def classify(x):\n    if isinstance(x, int):\n        return 1\n    elif isinstance(x, bool):\n        return 2\n",
        encoding="utf-8",
    )
    df_b = tb.execute("prism_defects", {"paths": ["bad_boundary.py"]})
    assert df_b["ok"] is True
    assert any(f["scar_type"] == "shadowed_bool_after_int" for f in df_b["boundary_findings"])


def test_parse_agent_verdict_blocks_live_t2_hijack_and_preserves_parenthesized_next_case(tmp_path: Path) -> None:
    """Fix 4: reproduce exact Wave 1 t2_live_agy_claude hijack, require INTACT goalpost, and keep parens in next_case."""
    live_t2_reply = (
        "I'll start with a read-only pass over the cited ranges in both files. I won't use the shell.\n"
        "verdict: FAULT\n"
        "- motion: UNVERIFIED. I didn't query prism-mcp, so the AC 0->7658 burn-down claim is unchecked. "
        "goalpost_integrity: UNVERIFIED.\n"
        "- `spl_agent.py::parse_agent_verdict` (L988-L1001): the regexes are unanchored and take the first match. "
        "They accept the `(` form, so an echoed template such as `verdict(HOLDS|FAULT)` parses as `HOLDS`. "
        "The same happens for `motion(...)` and `goalpost_integrity(INTACT|DRIFT)` (`INTACT`).\n"
        "- next_distinguishing_case: run `run_spl_gate(mount_paths)` with `compile(f.read_text(), str(f), 'exec')` "
        "(py_files=0) and assert status != PASS\n"
    )
    pv = parse_agent_verdict(live_t2_reply)
    assert pv["verdict"] == "FAULT"
    assert pv["motion"] == "UNVERIFIED"
    # MUST NOT be hijacked to INTACT by prose `goalpost_integrity(INTACT|DRIFT)`!
    assert pv["goalpost_integrity"] != "INTACT"
    assert pv["goalpost_integrity"] in ("UNSPECIFIED", "UNVERIFIED")
    # Parentheses inside next_distinguishing_case must NEVER truncate prematurely
    assert "compile(f.read_text(), str(f), 'exec')" in pv["next_distinguishing_case"]
    assert "(py_files=0) and assert status != PASS" in pv["next_distinguishing_case"]

    # Line-anchored goalpost_integrity: UNVERIFIED is preserved even if prose mentions goalpost_integrity(INTACT|DRIFT)
    anchored_unverified = (
        "verdict: HOLDS\n"
        "- **goalpost_integrity**: UNVERIFIED\n"
        "* motion: CODE_BURN_DOWN\n"
        "- Prose note: prompt asked for goalpost_integrity(INTACT|DRIFT) and verdict(HOLDS|FAULT).\n"
    )
    pv2 = parse_agent_verdict(anchored_unverified)
    assert pv2["verdict"] == "HOLDS"
    assert pv2["goalpost_integrity"] == "UNVERIFIED"
    assert pv2["motion"] == "CODE_BURN_DOWN"

    # Echoed template lines at line start with pipe alternatives must NEVER parse as HOLDS / INTACT
    echoed_template = (
        "verdict(HOLDS|FAULT)\n"
        "goalpost_integrity(INTACT|DRIFT)\n"
        "motion(CODE_BURN_DOWN|AC_EXPANDING)\n"
        "verdict: HOLDS|FAULT\n"
    )
    pv_tpl = parse_agent_verdict(echoed_template)
    assert pv_tpl["verdict"] == "UNSPECIFIED"
    assert pv_tpl["goalpost_integrity"] == "UNSPECIFIED"
    assert pv_tpl["motion"] == "UNSPECIFIED"

    # Parenthesized next_distinguishing_case with inner parens stays intact (with or without trailing period)
    pv_nc_paren = parse_agent_verdict("next_distinguishing_case(check foo(1, 2) == 3)\n")
    assert pv_nc_paren["next_distinguishing_case"] == "check foo(1, 2) == 3"
    pv_nc_dot = parse_agent_verdict("next_distinguishing_case(check foo(1, 2) == 3).\n")
    assert pv_nc_dot["next_distinguishing_case"] == "check foo(1, 2) == 3"

    # Markdown bold colon (`- **verdict:** HOLDS`), backticks, numbered lists, and slash-template rejection
    md_reply = (
        "- **verdict:** `HOLDS`\n"
        "- **motion:** `CODE_BURN_DOWN`\n"
        "- **goalpost_integrity:** `INTACT`\n"
        "- **next_distinguishing_case:** run test (a) with (b)\n"
    )
    pv_md = parse_agent_verdict(md_reply)
    assert pv_md["verdict"] == "HOLDS"
    assert pv_md["motion"] == "CODE_BURN_DOWN"
    assert pv_md["goalpost_integrity"] == "INTACT"
    assert pv_md["next_distinguishing_case"] == "run test (a) with (b)"

    assert parse_agent_verdict("1. verdict: FAULT\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: HOLDS / FAULT\n")["verdict"] == "UNSPECIFIED"

    # run_spl_agent_loop MUST fail closed when goalpost_integrity is UNVERIFIED or UNSPECIFIED (require INTACT!)
    repo = _make_sample_repo(tmp_path)
    out_dir = tmp_path / "out"

    class _StubTransport:
        def __init__(self, reply: str) -> None:
            self.reply = reply

        def send(self, provider, path, headers, body):
            return {"status": 200, "body": {"content": [{"type": "text", "text": self.reply}]}}

    for bad_reply in (
        "motion: CODE_BURN_DOWN\ngoalpost_integrity: UNVERIFIED\nverdict: HOLDS\n",
        "motion: CODE_BURN_DOWN\nverdict: HOLDS\n",
        "motion: CODE_BURN_DOWN\ngoalpost_integrity: DRIFT\nverdict: HOLDS\n",
    ):
        rep_fail = run_spl_agent_loop(
            provider="anthropic",
            model="anthropic-default",
            dummy_key=f"{DUMMY_KEY_PREFIX}S0_test123",
            brief="Verify",
            repo_root=repo,
            out_dir=out_dir,
            transport=_StubTransport(bad_reply),
            check_guest_env=False,
        )
        assert rep_fail["ok"] is False, f"Expected fail-closed for reply: {bad_reply!r}"

    rep_ok = run_spl_agent_loop(
        provider="anthropic",
        model="anthropic-default",
        dummy_key=f"{DUMMY_KEY_PREFIX}S0_test123",
        brief="Verify",
        repo_root=repo,
        out_dir=out_dir,
        transport=_StubTransport("motion: CODE_BURN_DOWN\ngoalpost_integrity: INTACT\nverdict: HOLDS\n"),
        check_guest_env=False,
    )
    assert rep_ok["ok"] is True


def test_wave2_verdict_pipe_headers_conflict_fail_closed_and_spl_security_hardening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wave 2 Fix 3: pipe-separated headers, conflict fail-closed, QEMU injection, 413 close, non-socket guard, HTTPProxyTransport, and dot-path preservation."""
    import stat as _stat
    import prism.spl_agent as spl_mod
    from prism.spl_agent import HTTPProxyTransport

    # 1. Pipe-separated single-line headers (exact live Wave 2 t3_w2_agy_strandA_claude format)
    pipe_reply = (
        "verdict: FAULT\n"
        "- motion: CO_EVOLVING | goalpost_integrity: INTACT | next_distinguishing_case: run `ac check` in SPL VM\n"
    )
    pv_pipe = parse_agent_verdict(pipe_reply)
    assert pv_pipe["motion"] == "CO_EVOLVING"
    assert pv_pipe["goalpost_integrity"] == "INTACT"
    assert pv_pipe["verdict"] == "FAULT"
    assert pv_pipe["next_distinguishing_case"] == "run `ac check` in SPL VM"

    pv_all3 = parse_agent_verdict("- motion: CO_EVOLVING | goalpost_integrity: INTACT | verdict: FAULT\n")
    assert (pv_all3["motion"], pv_all3["goalpost_integrity"], pv_all3["verdict"]) == ("CO_EVOLVING", "INTACT", "FAULT")

    # Template echoes, partial template-echo lines, and prose pipes MUST still be rejected
    for hijack in (
        "- motion: CODE_BURN_DOWN|AC_EXPANDING | goalpost_integrity: INTACT|DRIFT | verdict: HOLDS|FAULT\n",
        "- motion: CODE_BURN_DOWN|AC_EXPANDING | goalpost_integrity: INTACT | verdict: HOLDS\n",
        "verdict: HOLDS | FAULT\n",
        "verdict: HOLDS | FAULT | goalpost_integrity: INTACT\n",
        "goalpost_integrity(INTACT|DRIFT)\n",
        "- Prose note: table | verdict: HOLDS | goalpost_integrity: INTACT\n",
    ):
        pv_h = parse_agent_verdict(hijack)
        assert pv_h["verdict"] == "UNSPECIFIED"
        assert pv_h["goalpost_integrity"] == "UNSPECIFIED"

    # Quoted/backticked pipes inside next_distinguishing_case MUST NOT inject fake verdict/goalpost fields
    pv_nc_quote = parse_agent_verdict(
        "next_distinguishing_case: verify parser rejects 'motion: X | verdict: HOLDS'\n"
    )
    assert pv_nc_quote["verdict"] == "UNSPECIFIED"
    assert pv_nc_quote["next_distinguishing_case"] == "verify parser rejects 'motion: X | verdict: HOLDS'"

    pv_nc_bt = parse_agent_verdict(
        "- verdict: HOLDS | next_distinguishing_case: test `goalpost_integrity: DRIFT | verdict: FAULT`\n"
    )
    assert pv_nc_bt["verdict"] == "HOLDS"
    assert pv_nc_bt["goalpost_integrity"] == "UNSPECIFIED"
    assert pv_nc_bt["next_distinguishing_case"] == "test `goalpost_integrity: DRIFT | verdict: FAULT`"

    # Markdown fenced code blocks quoting fixtures MUST NOT hijack real verdicts outside the fence
    pv_fenced = parse_agent_verdict(
        "Quoting fixture:\n```text\nverdict: FAULT\ngoalpost_integrity: DRIFT\n```\n"
        "Actual result:\nverdict: HOLDS\ngoalpost_integrity: INTACT\nmotion: CODE_BURN_DOWN\n"
    )
    assert (pv_fenced["motion"], pv_fenced["goalpost_integrity"], pv_fenced["verdict"]) == (
        "CODE_BURN_DOWN",
        "INTACT",
        "HOLDS",
    )
    assert parse_agent_verdict("```\nverdict: HOLDS\n```\n")["verdict"] == "UNSPECIFIED"

    # Conflict fail-closed: FAULT always beats HOLDS regardless of order; DRIFT/UNVERIFIED always beat INTACT
    pv_quoted_holds_then_fault = parse_agent_verdict(
        "verdict: HOLDS\n"
        "goalpost_integrity: INTACT\n"
        "motion: CODE_PRE_AC\n"
        "verdict: FAULT\n"
        "goalpost_integrity: DRIFT\n"
        "motion: CODE_BURN_DOWN\n"
    )
    assert pv_quoted_holds_then_fault["verdict"] == "FAULT"
    assert pv_quoted_holds_then_fault["goalpost_integrity"] == "DRIFT"
    assert pv_quoted_holds_then_fault["motion"] == "CODE_BURN_DOWN"

    pv_fault_then_holds = parse_agent_verdict("verdict: FAULT\nverdict: HOLDS\ngoalpost_integrity: UNVERIFIED\ngoalpost_integrity: INTACT\n")
    assert pv_fault_then_holds["verdict"] == "FAULT"
    assert pv_fault_then_holds["goalpost_integrity"] == "UNVERIFIED"

    # 2. build_virtio_qemu_args rejects commas and control chars in socket_path and port_name
    for bad_sock in ("/tmp/a,server=on.sock", "/tmp/a\n.sock", "/tmp/a\x00.sock", "   "):
        with pytest.raises(SecurityError):
            build_virtio_qemu_args(bad_sock)
    for bad_port in ("spl,id=evil", "spl\nport", "spl port", ""):
        with pytest.raises(SecurityError):
            build_virtio_qemu_args("/tmp/clean.sock", port_name=bad_port)

    # 3. _record_path strips leading ./ cleanly without corrupting .github/...
    repo = _make_sample_repo(tmp_path)
    out_dir = tmp_path / "out_dot"
    tb = SPLGuestToolbox(repo, out_dir)
    tb._record_path(".github/workflows/ci.yml")
    tb._record_path("./.github/workflows/ci.yml")
    tb._record_path("././src/pitch.py")
    tb._record_path("/src/pitch.py")
    tb._record_path(".")
    assert tb.cited_paths == [".github/workflows/ci.yml", "src/pitch.py"]

    # 4. HTTPProxyTransport.send uses sanitized validate_proxy_frame output & enforces MAX_FRAME_BYTES
    seen_http: list[tuple[str, str]] = []
    oversize_response = False

    class _SanitizedProxyHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            seen_http.append((self.path, self.headers.get("x-api-key", "")))
            payload = (b'{"blob":"' + b"A" * 500 + b'"}') if oversize_response else b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _SanitizedProxyHandler)
    port = srv.server_address[1]
    srv_t = threading.Thread(target=srv.serve_forever, daemon=True)
    srv_t.start()
    try:
        dummy = f"{DUMMY_KEY_PREFIX}H0_abc123"
        http_t = HTTPProxyTransport(f"http://127.0.0.1:{port}")
        # Mixed-case/padded provider, padded path, padded header key/value -> sanitized before send!
        resp = http_t.send("  Anthropic ", " /v1/messages ", {" x-api-key ": f" {dummy} "}, {"m": 1})
        assert resp["status"] == 200 and resp["body"] == {"ok": True}
        assert seen_http == [("/anthropic/v1/messages", dummy)]

        # Enforce MAX_FRAME_BYTES on outbound (body AND headers) AND inbound
        monkeypatch.setattr(spl_mod, "MAX_FRAME_BYTES", 256)
        with pytest.raises(ValueError, match="2 MiB"):
            http_t.send("anthropic", "/v1/messages", {"x-api-key": dummy}, {"pad": "x" * 400})
        with pytest.raises(ValueError, match="2 MiB"):
            http_t.send("anthropic", "/v1/messages", {"x-api-key": dummy, "x-pad": "z" * 400}, {"m": 1})

        oversize_response = True
        big_resp = http_t.send("anthropic", "/v1/messages", {"x-api-key": dummy}, {"m": 1})
        assert big_resp["status"] == 502 and big_resp["body"] is None
    finally:
        srv.shutdown()
        srv.server_close()

    # 5. VirtioSecretProxyRelay.start refuses non-socket/symlink unlink, enforces 0o600, and _serve_client drains & closes on 413
    if hasattr(socket, "AF_UNIX"):
        import shutil as _shutil
        import tempfile as _tempfile

        reg_file = tmp_path / "do_not_unlink.txt"
        reg_file.write_text("keep me", encoding="utf-8")
        bad_relay = VirtioSecretProxyRelay(reg_file, "http://127.0.0.1:9")
        with pytest.raises(SecurityError, match="non-socket"):
            bad_relay.start()
        assert reg_file.read_text(encoding="utf-8") == "keep me"

        short_dir = Path(_tempfile.mkdtemp(prefix="p413_"))
        try:
            # Symlink to an existing socket or dangling target MUST be rejected without unlinking or following!
            victim_sock = short_dir / "victim.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as vs:
                vs.bind(str(victim_sock))
                sym_to_sock = short_dir / "sym_victim.sock"
                sym_to_sock.symlink_to(victim_sock)
                with pytest.raises(SecurityError, match="non-socket"):
                    VirtioSecretProxyRelay(sym_to_sock, "http://127.0.0.1:9").start()
                assert victim_sock.exists()

            dangling_target = short_dir / "never_create.sock"
            sym_dangling = short_dir / "sym_dangling.sock"
            sym_dangling.symlink_to(dangling_target)
            with pytest.raises(SecurityError, match="non-socket"):
                VirtioSecretProxyRelay(sym_dangling, "http://127.0.0.1:9").start()
            assert not dangling_target.exists()

            sock_p = short_dir / "relay.sock"
            relay = VirtioSecretProxyRelay(sock_p, "http://127.0.0.1:9")
            relay.start()
            try:
                assert _stat.S_IMODE(os.lstat(sock_p).st_mode) == 0o600
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
                    cli.settimeout(3.0)
                    cli.connect(str(sock_p))
                    # Send > 256B (monkeypatched MAX_FRAME_BYTES) followed by a second frame on same socket
                    cli.sendall(b'{"pad":"' + b"x" * 400 + b'"}\n{"second":1}\n')
                    with cli.makefile("rb", buffering=0) as r:
                        line1 = r.readline()
                        line2 = r.readline()
                parsed1 = json.loads(line1.decode("utf-8"))
                assert parsed1["status"] == 413
                assert line2 == b""  # connection drained & closed cleanly after 413 — zero desync & zero ECONNRESET!
                assert relay.requests_blocked == 1
            finally:
                relay.stop()
        finally:
            _shutil.rmtree(short_dir, ignore_errors=True)


def test_v024_wave3_spl_verdict_parser_security_loop_and_transport_fixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v0.24.0 Deliverable 3: tightened template echo rx, bool frame v, dummy-prefix key smuggling, loop exhaustion/artifact check, and StreamProxyTransport hardening."""
    import io

    # 1. Tightened _TEMPLATE_ECHO_SEG_RX: pipe/slash annotations after FAULT/DRIFT must NOT fail open to HOLDS/UNSPECIFIED
    pv_reason = parse_agent_verdict("verdict: FAULT | reason: broken\ngoalpost_integrity: DRIFT | detail: law weakened\n")
    assert pv_reason["verdict"] == "FAULT"
    assert pv_reason["goalpost_integrity"] == "DRIFT"

    pv_conflict_note = parse_agent_verdict("verdict: HOLDS\nverdict: FAULT | note: real defect at L137\n")
    assert pv_conflict_note["verdict"] == "FAULT"

    pv_slash_note = parse_agent_verdict("verdict: FAULT / missing bool check\n")
    assert pv_slash_note["verdict"] == "FAULT"

    # Adversarial prose after pipe/slash starting with English words that match enum tokens MUST NOT fail open!
    assert parse_agent_verdict("verdict: FAULT | holds false invariant\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: HOLDS\nverdict: FAULT | holds false invariant\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: FAULT | fault at line 137\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: FAULT / unverified assumption\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: HOLDS\nverdict: FAULT / unverified assumption\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("verdict: **FAULT** | holds nothing\n")["verdict"] == "FAULT"
    assert parse_agent_verdict("goalpost_integrity: DRIFT | drift in AC law 3\n")["goalpost_integrity"] == "DRIFT"

    # Genuine template echoes MUST still be rejected
    for tpl in (
        "verdict: HOLDS|FAULT\n",
        "verdict: HOLDS / FAULT\n",
        "verdict: HOLDS|FAULT (choose one)\n",
        "goalpost_integrity: INTACT|DRIFT\n",
        "motion: CODE_BURN_DOWN|AC_EXPANDING\n",
    ):
        assert parse_agent_verdict(tpl)["verdict"] == "UNSPECIFIED"
        assert parse_agent_verdict(tpl)["goalpost_integrity"] == "UNSPECIFIED"
        assert parse_agent_verdict(tpl)["motion"] == "UNSPECIFIED"

    # 2. validate_proxy_frame explicitly rejects bool (True == 1 in Python!) and float 1.0
    dummy = f"{DUMMY_KEY_PREFIX}W3_unit01"
    for bad_v in (True, False, 1.0, "1", None):
        with pytest.raises(SecurityError, match="Unsupported proxy frame version"):
            validate_proxy_frame(
                {"v": bad_v, "provider": "anthropic", "path": "/v1/messages", "headers": {"x-api-key": dummy}}
            )

    # 3. assert_zero_real_keys_in_env & validate_proxy_frame block real keys smuggled behind DUMMY_KEY_PREFIX
    for smuggled in (
        f"{DUMMY_KEY_PREFIX}sk-ant-api03-abcdefghijklmnopqrstuvwx",
        f"{DUMMY_KEY_PREFIX}S0_sk-proj-1234567890abcdefghijklmnop",
        f"{DUMMY_KEY_PREFIX}AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123",
    ):
        with pytest.raises(SecurityError, match="zero-key invariant"):
            assert_zero_real_keys_in_env({"SPL_UNIT_DUMMY_KEY": smuggled})
        with pytest.raises(SecurityError, match="smuggled"):
            validate_proxy_frame(
                {"v": 1, "provider": "anthropic", "path": "/v1/messages", "headers": {"x-api-key": smuggled}}
            )

    # 4. run_spl_agent_loop blocks smuggled real keys in dummy_key even with check_guest_env=False,
    # invalidates stale intermediate final_text on max_turns & max_tool_calls exhaustion, and checks write_artifact status
    repo = _make_sample_repo(tmp_path)

    with pytest.raises(SecurityError, match="smuggled"):
        run_spl_agent_loop(
            provider="anthropic",
            model="anthropic-default",
            dummy_key=f"{DUMMY_KEY_PREFIX}sk-ant-api03-abcdefghijklmnopqrstuvwx",
            brief="Check",
            repo_root=repo,
            out_dir=tmp_path / "out_smug",
            transport=object(),
            check_guest_env=False,
        )

    class _AlwaysToolCallTransport:
        def send(self, provider, path, headers, body):
            return {
                "status": 200,
                "body": {
                    "content": [
                        {"type": "text", "text": "motion: CODE_BURN_DOWN\ngoalpost_integrity: INTACT\nverdict: HOLDS"},
                        {"type": "tool_use", "id": "tc1", "name": "list_files", "input": {}},
                    ]
                },
            }

    rep_turns = run_spl_agent_loop(
        provider="anthropic",
        model="anthropic-default",
        dummy_key=dummy,
        brief="Check",
        repo_root=repo,
        out_dir=tmp_path / "out_turns",
        transport=_AlwaysToolCallTransport(),
        max_turns=2,
        max_tool_calls=10,
        check_guest_env=False,
    )
    assert rep_turns["ok"] is False
    assert rep_turns["exhausted"] == "max_turns"
    assert rep_turns["verdict"]["verdict"] == "UNSPECIFIED"

    rep_calls = run_spl_agent_loop(
        provider="anthropic",
        model="anthropic-default",
        dummy_key=dummy,
        brief="Check",
        repo_root=repo,
        out_dir=tmp_path / "out_calls",
        transport=_AlwaysToolCallTransport(),
        max_turns=5,
        max_tool_calls=1,
        check_guest_env=False,
    )
    assert rep_calls["ok"] is False
    assert rep_calls["exhausted"] == "max_tool_calls"
    assert rep_calls["verdict"]["verdict"] == "UNSPECIFIED"

    class _ImmediateHoldsTransport:
        def send(self, provider, path, headers, body):
            return {
                "status": 200,
                "body": {
                    "content": [
                        {"type": "text", "text": "motion: CODE_BURN_DOWN\ngoalpost_integrity: INTACT\nverdict: HOLDS"}
                    ]
                },
            }

    orig_exec = SPLGuestToolbox.execute

    def _fail_write_artifact(self, name, args=None):
        if name == "write_artifact":
            return {"ok": False, "error": "disk full"}
        return orig_exec(self, name, args)

    monkeypatch.setattr(SPLGuestToolbox, "execute", _fail_write_artifact)
    rep_art_fail = run_spl_agent_loop(
        provider="anthropic",
        model="anthropic-default",
        dummy_key=dummy,
        brief="Check",
        repo_root=repo,
        out_dir=tmp_path / "out_art",
        transport=_ImmediateHoldsTransport(),
        check_guest_env=False,
    )
    assert rep_art_fail["ok"] is False
    assert "disk full" in rep_art_fail["artifact_error"]

    # 5. StreamProxyTransport.send: partial short-write loop + response id verification (+ POSIX FIFO timeout)
    class _ShortWriteDevice:
        def __init__(self, resp_id: str) -> None:
            self.written = bytearray()
            self.write_calls = 0
            self.resp_id = resp_id

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def write(self, data) -> int:
            self.write_calls += 1
            if self.write_calls == 2:
                raise BlockingIOError("EAGAIN simulated on virtio-serial")
            chunk = bytes(data)[:7]  # simulate 7-byte short writes on virtio-serial chardev
            self.written.extend(chunk)
            return len(chunk)

        def readline(self, limit: int = -1) -> bytes:
            return (json.dumps({"v": 1, "id": self.resp_id, "status": 200, "body": {"ok": True}}) + "\n").encode("utf-8")

    fake_dev_path = tmp_path / "vport_fake"
    fake_dev_path.write_bytes(b"")
    dev_ok = _ShortWriteDevice("req-1")
    monkeypatch.setattr(Path, "open", lambda self, *a, **kw: dev_ok if self == fake_dev_path else io.open(self, *a, **kw))
    tr = StreamProxyTransport(fake_dev_path, timeout_s=2.0)
    resp_ok = tr.send("anthropic", "/v1/messages", {"x-api-key": dummy}, {"m": 1})
    assert resp_ok["status"] == 200 and resp_ok["id"] == "req-1"
    assert dev_ok.write_calls > 3
    sent_frame = json.loads(dev_ok.written.decode("utf-8"))
    assert sent_frame["id"] == "req-1" and sent_frame["provider"] == "anthropic"

    # Response id mismatch MUST raise ValueError
    dev_bad_id = _ShortWriteDevice("req-999")
    monkeypatch.setattr(Path, "open", lambda self, *a, **kw: dev_bad_id if self == fake_dev_path else io.open(self, *a, **kw))
    with pytest.raises(ValueError, match="id mismatch"):
        tr.send("anthropic", "/v1/messages", {"x-api-key": dummy}, {"m": 1})

    # POSIX character-device (PTY slave, matching /dev/vport0p1 S_ISCHR) timeout_s enforcement on stalling read
    if os.name != "nt":
        monkeypatch.undo()
        import pty as _pty
        import tty as _tty

        m_fd, s_fd = _pty.openpty()
        try:
            _tty.setraw(s_fd)
            slave_path = os.ttyname(s_fd)
            tr_to = StreamProxyTransport(slave_path, timeout_s=0.15)
            with pytest.raises(TimeoutError):
                tr_to.send("anthropic", "/v1/messages", {"x-api-key": dummy}, {"m": 1})
        finally:
            os.close(m_fd)
            os.close(s_fd)


def test_v024_wave4_alnum_prefix_key_smuggling_and_goalpost_shift_fail_closed(tmp_path: Path) -> None:
    """Wave 4 fixes 1 & 2: block alphanumeric-prefix key smuggling and fail closed on AC_GOALPOST_SHIFT motion."""
    # 1. Alphanumeric-prefix real key smuggling MUST raise SecurityError across env, frame, and agent loop
    smuggled_cases = (
        ("anthropic", "/v1/messages", "x-api-key", f"{DUMMY_KEY_PREFIX}A0sk-ant-1234567890abcdef"),
        ("openai", "/v1/chat/completions", "Authorization", f"Bearer {DUMMY_KEY_PREFIX}A0sk-proj-1234567890abcdefghijklmnop"),
        ("openai", "/v1/chat/completions", "Authorization", f"Bearer {DUMMY_KEY_PREFIX}A0sk-svcacct-1234567890abcdefghijklmnop"),
        ("openai", "/v1/chat/completions", "Authorization", f"Bearer {DUMMY_KEY_PREFIX}A0sk-admin-1234567890abcdefghijklmnop"),
        ("openai", "/v1/chat/completions", "Authorization", f"Bearer {DUMMY_KEY_PREFIX}A0sk-1234567890abcdefghij"),
        ("gemini", "/v1beta/models/gemini-2.5-pro:generateContent", "x-goog-api-key", f"{DUMMY_KEY_PREFIX}A0AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123"),
        ("anthropic", "/v1/messages", "x-api-key", f"{DUMMY_KEY_PREFIX}A0ghp_1234567890abcdefghijklmnopqrstuvwxyz"),
        ("anthropic", "/v1/messages", "x-api-key", f"{DUMMY_KEY_PREFIX}A0gho_1234567890abcdefghijklmnopqrstuvwxyz"),
        ("anthropic", "/v1/messages", "x-api-key", f"{DUMMY_KEY_PREFIX}A0github_pat_1234567890abcdefghijklmnop"),
        ("anthropic", "/v1/messages", "x-api-key", f"{DUMMY_KEY_PREFIX}A0AKIAIOSFODNN7EXAMPLE"),
    )
    repo = _make_sample_repo(tmp_path)
    for idx, (prov, path, hdr_k, hdr_v) in enumerate(smuggled_cases):
        raw_tok = hdr_v[7:] if hdr_v.startswith("Bearer ") else hdr_v
        with pytest.raises(SecurityError, match="zero-key invariant"):
            assert_zero_real_keys_in_env({"SPL_UNIT_DUMMY_KEY": raw_tok})
        with pytest.raises(SecurityError, match="smuggled"):
            validate_proxy_frame(
                {"v": 1, "provider": prov, "path": path, "headers": {hdr_k: hdr_v}, "body": {}}
            )
        with pytest.raises(SecurityError, match="smuggled"):
            run_spl_agent_loop(
                provider=prov,
                model="anthropic-default",
                dummy_key=raw_tok,
                brief="Verify",
                repo_root=repo,
                out_dir=tmp_path / f"out_smug_w4_{idx}",
                transport=object(),
                check_guest_env=False,
            )

    # Distinctive provider prefixes + digit-prefixed legacy sk- smuggled in env vars or non-auth proxy headers also fail closed
    for leaked in (
        "prefix0sk-ant-1234567890abcdef",
        "prefix0sk-proj-1234567890abcdefghijklmnop",
        "prefix0sk-admin-1234567890abcdefghijklmnop",
        "A0sk-1234567890abcdefghij",
        "prefix0AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123",
        "prefix0ghp_1234567890abcdefghijklmnopqrstuvwxyz",
        "prefix0gho_1234567890abcdefghijklmnopqrstuvwxyz",
        "prefix0github_pat_1234567890abcdefghijklmnop",
        "prefix0AKIAIOSFODNN7EXAMPLE",
    ):
        with pytest.raises(SecurityError, match="zero-key invariant"):
            assert_zero_real_keys_in_env({"CUSTOM_ENV": leaked})
        with pytest.raises(SecurityError, match="smuggled"):
            validate_proxy_frame(
                {
                    "v": 1,
                    "provider": "anthropic",
                    "path": "/v1/messages",
                    "headers": {"x-api-key": f"{DUMMY_KEY_PREFIX}A0_ok", "X-Custom-Leak": leaked},
                    "body": {},
                }
            )

    # Zero false positives on benign env vars containing 'sk-' inside words and normal SPL dummy keys
    assert_zero_real_keys_in_env(
        {
            "PATH": "/opt/flask-authentication-service/bin:/usr/bin",
            "DISK_CFG": "disk-encryption-configuration-path",
            "AKIA_LABEL": "AKIA_lowercase_not_a_key",
            "SPL_UNIT_DUMMY_KEY": f"{DUMMY_KEY_PREFIX}A0_deadbeef1234567890abcdef",
        }
    )

    # 2. run_spl_agent_loop MUST fail closed when motion == AC_GOALPOST_SHIFT even if verdict=HOLDS & goalpost=INTACT
    class _StubTransport:
        def __init__(self, reply: str) -> None:
            self.reply = reply

        def send(self, provider, path, headers, body):
            return {"status": 200, "body": {"content": [{"type": "text", "text": self.reply}]}}

    for shift_reply in (
        "motion: AC_GOALPOST_SHIFT\ngoalpost_integrity: INTACT\nverdict: HOLDS\n",
        "motion: AC_GOALPOST_SHIFT\nmotion: CODE_BURN_DOWN\ngoalpost_integrity: INTACT\nverdict: HOLDS\n",
    ):
        rep_shift = run_spl_agent_loop(
            provider="anthropic",
            model="anthropic-default",
            dummy_key=f"{DUMMY_KEY_PREFIX}A0_clean1234",
            brief="Verify",
            repo_root=repo,
            out_dir=tmp_path / "out_shift",
            transport=_StubTransport(shift_reply),
            check_guest_env=False,
        )
        assert rep_shift["ok"] is False
        assert rep_shift["verdict"]["motion"] == "AC_GOALPOST_SHIFT"
        assert rep_shift["verdict"]["verdict"] == "HOLDS"
        assert rep_shift["verdict"]["goalpost_integrity"] == "INTACT"

    rep_clean = run_spl_agent_loop(
        provider="anthropic",
        model="anthropic-default",
        dummy_key=f"{DUMMY_KEY_PREFIX}A0_clean1234",
        brief="Verify",
        repo_root=repo,
        out_dir=tmp_path / "out_clean",
        transport=_StubTransport("motion: CODE_BURN_DOWN\ngoalpost_integrity: INTACT\nverdict: HOLDS\n"),
        check_guest_env=False,
    )
    assert rep_clean["ok"] is True
