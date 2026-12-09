"""Cross-backend contract parity, switching, SSE, and bidirectional PTY tests (Python vs Rust)."""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from prism.hub import (
    BACKEND_ENV_VAR,
    RUST_BIN_ENV_VAR,
    describe_backends,
    find_rust_broker_binary,
    render_hyper_workspace_script,
    resolve_hub_backend,
    start_broker_process,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]
HAS_RUST_BIN = find_rust_broker_binary(PRISM_ROOT) is not None


def _http_json(port: int, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, json.loads(body) if body.strip().startswith("{") else {"error": body}


def _stop_proc(proc) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
            proc.wait(timeout=5)


def test_backend_resolution_and_switching(monkeypatch, tmp_path):
    monkeypatch.delenv(BACKEND_ENV_VAR, raising=False)
    monkeypatch.delenv(RUST_BIN_ENV_VAR, raising=False)

    # Default policy is "auto": Rust wins when compiled, Python falls back cleanly when missing
    name, path = resolve_hub_backend(None, repo_root=PRISM_ROOT)
    if HAS_RUST_BIN:
        assert name == "rust" and path is not None and path.is_file()
    else:
        assert name == "python" and path is None

    # Simulate environment without compiled Rust binary -> "auto" falls back to Python, explicit "rust" errors
    import prism.hub as hub_mod
    with monkeypatch.context() as m:
        m.setattr(hub_mod, "find_rust_broker_binary", lambda repo_root=None: None)
        assert resolve_hub_backend(None, repo_root=PRISM_ROOT) == ("python", None)
        assert resolve_hub_backend("auto", repo_root=PRISM_ROOT) == ("python", None)
        with pytest.raises(FileNotFoundError, match="cargo build --release"):
            resolve_hub_backend("rust", repo_root=PRISM_ROOT)

    # Explicit env var pins Python even when Rust binary is present
    monkeypatch.setenv(BACKEND_ENV_VAR, "python")
    assert resolve_hub_backend(None, repo_root=PRISM_ROOT) == ("python", None)

    # Explicit arg overrides env var
    if HAS_RUST_BIN:
        name, path = resolve_hub_backend("rust", repo_root=PRISM_ROOT)
        assert name == "rust" and path is not None and path.is_file()
        auto_name, auto_path = resolve_hub_backend("auto", repo_root=PRISM_ROOT)
        assert auto_name == "rust" and auto_path == path

    # Invalid backend raises ValueError
    with pytest.raises(ValueError, match="Unsupported backend"):
        resolve_hub_backend("zig", repo_root=PRISM_ROOT)

    # Hyper script wires PRISM_BACKEND override cleanly
    script_rust = render_hyper_workspace_script(str(PRISM_ROOT), port=8765, backend="rust")
    assert 'BACKEND="${PRISM_BACKEND:-rust}"' in script_rust
    assert '--backend \\"$BACKEND\\"' in script_rust

    script_py = render_hyper_workspace_script(str(PRISM_ROOT), port=8765, backend="python")
    assert 'BACKEND="${PRISM_BACKEND:-python}"' in script_py

    info = describe_backends(PRISM_ROOT)
    assert info["backends"]["python"]["available"] is True
    assert info["backends"]["rust"]["available"] is HAS_RUST_BIN


@pytest.mark.parametrize("backend", ["python", "rust"])
def test_http_contract_parity_across_backends(backend, tmp_path):
    if backend == "rust" and not HAS_RUST_BIN:
        pytest.skip("prism-hub-rs binary not compiled in this environment")

    state_dir = tmp_path / f"state_{backend}"
    proc, port, resolved = start_broker_process(
        PRISM_ROOT,
        backend=backend,
        port=0,
        state_dir=state_dir,
    )
    try:
        assert resolved == backend

        # 1. Health & status
        code, health = _http_json(port, "GET", "/health")
        assert code == 200 and health["ok"] is True and health["backend"] == backend

        code, snap = _http_json(port, "GET", "/status")
        assert code == 200 and snap["backend"] == backend
        assert snap["nodes"] == [] and snap["open_asks"] == []
        assert "claude" in snap["adapters"] and "ag" in snap["adapters"]

        # 2. Add node (POST /nodes)
        code, n1 = _http_json(
            port,
            "POST",
            "/nodes",
            {
                "node_id": "N1",
                "title": "Inspect sidechain compression",
                "agent": "claude",
                "files": [
                    "prism/envelope.py",
                    "prism/spectrum.py",
                    "notes/07-skeletons-sidechaining-and-multiband.md",
                ],
                "done_when": "Verify ducking gain floor and release recovery.",
            },
        )
        assert code == 201
        assert n1["node_id"] == "N1"
        assert "packet_text" not in n1
        assert n1["raw_tokens"] > n1["packet_tokens"]
        assert n1["compression_ratio"] >= 2.0
        assert (state_dir / "packets" / "N1.md").is_file()

        # 3. Fetch packet (GET /packet/N1 and 404 on unknown)
        code, pkt = _http_json(port, "GET", "/packet/N1")
        assert code == 200 and pkt["node_id"] == "N1"
        assert "# NODE N1 [claude]" in pkt["packet"]
        code_404, _ = _http_json(port, "GET", "/packet/DOES_NOT_EXIST")
        assert code_404 == 404

        # 4. Sidechain duck (POST /duck)
        code, ducked = _http_json(
            port,
            "POST",
            "/duck",
            {"node_id": "N1", "key_ids": ["prism/envelope.py::sidechain_compress_signal"]},
        )
        assert code == 200
        assert ducked["packet_tokens"] < n1["packet_tokens"]
        _, ducked_pkt = _http_json(port, "GET", "/packet/N1")
        assert "[MODEL:full] prism/envelope.py::sidechain_compress_signal" in ducked_pkt["packet"]

        # 5. Dry-run dispatch (POST /dispatch)
        code, dry = _http_json(
            port,
            "POST",
            "/dispatch",
            {"node_id": "N1", "dry_run": True, "tmux_session": "prism-hub"},
        )
        assert code == 200 and dry["dry_run"] is True
        assert dry["tmux_target"] == "prism-hub:0.2"
        assert "N1.md" in dry["tmux_cmd"]

        # 6. Headless dispatch emitting `ASK:` -> opens ask & waits
        ask_cmd = [sys.executable, "-c", "import sys; _ = sys.stdin.read(); print('ASK: Keep floor at 0.12?')"]
        code, res_ask = _http_json(port, "POST", "/dispatch", {"node_id": "N1", "cmd_override": ask_cmd})
        assert code == 200 and res_ask["status"] == "waiting_input"
        assert res_ask["ask"]["question"] == "Keep floor at 0.12?"

        # 7. Answer ask (POST /answer)
        code, ans = _http_json(port, "POST", "/answer", {"target": "N1", "answer": "Yes, keep 0.12"})
        assert code == 200 and ans["status"] == "answered"
        _, after_ans_pkt = _http_json(port, "GET", "/packet/N1")
        assert "Yes, keep 0.12" in after_ans_pkt["packet"]

        # 8. Re-dispatch completes cleanly and links 1-hop `found` into N2
        done_cmd = [sys.executable, "-c", "import sys; _ = sys.stdin.read(); print('Verified floor=0.12 passes.')"]
        code, res_done = _http_json(port, "POST", "/dispatch", {"node_id": "N1", "cmd_override": done_cmd})
        assert code == 200 and res_done["status"] == "done"

        code, n2 = _http_json(
            port,
            "POST",
            "/nodes",
            {"node_id": "N2", "title": "Follow-up node", "agent": "ag", "links_to": ["N1"]},
        )
        assert code == 201
        _, n2_pkt = _http_json(port, "GET", "/packet/N2")
        assert "Verified floor=0.12 passes." in n2_pkt["packet"]

        # 9. Exact lossless span hydration (POST /hydrate)
        code, hyd = _http_json(
            port,
            "POST",
            "/hydrate",
            {"node_id": "N1", "event_ids": ["prism/envelope.py::sidechain_duck_bands"]},
        )
        assert code == 200 and len(hyd["spans"]) == 1
        assert "def sidechain_duck_bands" in hyd["spans"][0]["source"]

        # 10. Manual ask + complete (POST /asks, POST /complete)
        code, manual_ask = _http_json(port, "POST", "/asks", {"node_id": "N2", "question": "Proceed?"})
        assert code == 201 and manual_ask["status"] == "open"
        code, completed = _http_json(port, "POST", "/complete", {"node_id": "N2", "found": "All clear."})
        assert code == 200 and completed["status"] == "done" and completed["found"] == "All clear."

        # 11. Unknown route returns 404; missing payload fields return 400
        code_nf, _ = _http_json(port, "GET", "/nope")
        assert code_nf == 404
        code_bad, _ = _http_json(port, "POST", "/nodes", {"node_id": "BAD_ONLY"})
        assert code_bad == 400
    finally:
        _stop_proc(proc)


def test_python_and_rust_exact_token_and_hydration_parity(tmp_path):
    if not HAS_RUST_BIN:
        pytest.skip("prism-hub-rs binary not compiled in this environment")

    py_proc, py_port, _ = start_broker_process(PRISM_ROOT, backend="python", port=0, state_dir=tmp_path / "py")
    rs_proc, rs_port, _ = start_broker_process(PRISM_ROOT, backend="rust", port=0, state_dir=tmp_path / "rs")
    try:
        payload = {
            "node_id": "PARITY",
            "title": "Parity check",
            "agent": "claude",
            "files": ["prism/envelope.py", "prism/skeleton.py", "docs/ROADMAP.md"],
            "sidechain_key_ids": ["prism/skeleton.py::compress_skeleton"],
        }
        _, py_node = _http_json(py_port, "POST", "/nodes", payload)
        _, rs_node = _http_json(rs_port, "POST", "/nodes", payload)

        # Raw token counts match exactly across Python ast.parse and Rust native parser!
        assert rs_node["raw_tokens"] == py_node["raw_tokens"]
        # Compressed packet token counts agree within 2%
        diff_pct = abs(rs_node["packet_tokens"] - py_node["packet_tokens"]) / max(1, py_node["packet_tokens"])
        assert diff_pct < 0.02

        # Exact-span hydration is 100% byte-for-byte identical
        hyd_req = {"node_id": "PARITY", "event_ids": ["prism/skeleton.py::compress_skeleton", "docs/ROADMAP.md#prism-002-rust-tokio-pty-node-broker-drop-in-prism-hub-rs"]}
        _, py_hyd = _http_json(py_port, "POST", "/hydrate", hyd_req)
        _, rs_hyd = _http_json(rs_port, "POST", "/hydrate", hyd_req)
        assert py_hyd["spans"] == rs_hyd["spans"]
    finally:
        _stop_proc(py_proc)
        _stop_proc(rs_proc)


def test_python_backend_rejects_pty_with_helpful_hint(tmp_path):
    proc, port, _ = start_broker_process(PRISM_ROOT, backend="python", port=0, state_dir=tmp_path / "py")
    try:
        _http_json(port, "POST", "/nodes", {"node_id": "N1", "title": "Test PTY hint"})
        code, body = _http_json(port, "POST", "/dispatch", {"node_id": "N1", "pty": True})
        assert code == 400
        assert "Rust backend" in body["error"]
    finally:
        _stop_proc(proc)


def test_rust_bidirectional_pty_and_sse_streaming(tmp_path):
    if not HAS_RUST_BIN:
        pytest.skip("prism-hub-rs binary not compiled in this environment")

    proc, port, _ = start_broker_process(PRISM_ROOT, backend="rust", port=0, state_dir=tmp_path / "rs_pty")
    sse_events: list[str] = []
    stop_sse = threading.Event()

    def _listen_sse() -> None:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/events")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                while not stop_sse.is_set():
                    line = resp.readline()
                    if not line:
                        break
                    decoded = line.decode("utf-8", errors="replace").strip()
                    if decoded.startswith("event:"):
                        sse_events.append(decoded.split(":", 1)[1].strip())
        except Exception:
            pass

    sse_thread = threading.Thread(target=_listen_sse, daemon=True)
    sse_thread.start()
    time.sleep(0.15)  # allow SSE subscriber to register

    try:
        code, _ = _http_json(port, "POST", "/nodes", {"node_id": "N-LIVE", "title": "Interactive PTY test"})
        assert code == 201

        # Spawn an interactive process inside a real PTY that emits ASK: and blocks waiting for stdin!
        interactive_worker = [
            "/bin/sh",
            "-c",
            "printf 'ASK: Approve release 1.0?\\n'; read ans; printf 'CONFIRMED:%s\\n' \"$ans\"",
        ]
        code, disp = _http_json(
            port,
            "POST",
            "/dispatch",
            {"node_id": "N-LIVE", "pty": True, "cmd_override": interactive_worker},
        )
        assert code == 200 and disp["mode"] == "pty" and disp["status"] == "running"

        # Wait for the live PTY worker to emit `ASK:` while staying alive
        deadline = time.monotonic() + 5.0
        ask_seen = False
        while time.monotonic() < deadline:
            _, snap = _http_json(port, "GET", "/status")
            if snap["open_asks"]:
                assert snap["open_asks"][0]["question"] == "Approve release 1.0?"
                assert snap["nodes"][0]["status"] == "waiting_input"
                ask_seen = True
                break
            time.sleep(0.05)
        assert ask_seen, "Rust PTY supervisor did not detect live ASK: prompt in time"

        # Inject the human answer via `/answer` straight into the open PTY mid-turn!
        code, ans = _http_json(port, "POST", "/answer", {"target": "N-LIVE", "answer": "YES_SHIP_IT"})
        assert code == 200 and ans["status"] == "answered"

        # Wait for the SAME PTY process to finish and report CONFIRMED:YES_SHIP_IT
        deadline = time.monotonic() + 5.0
        done_seen = False
        while time.monotonic() < deadline:
            _, pty_info = _http_json(port, "GET", "/pty/N-LIVE/output")
            _, snap = _http_json(port, "GET", "/status")
            if not pty_info["running"] and snap["nodes"][0]["status"] == "done":
                assert "CONFIRMED:YES_SHIP_IT" in pty_info["output_tail"]
                done_seen = True
                break
            time.sleep(0.05)
        assert done_seen, "Interactive PTY worker did not complete after mid-turn answer injection"

        # Verify SSE pushed live events (node_added, ask_opened, ask_answered, pty_exited)
        stop_sse.set()
        sse_thread.join(timeout=1.0)
        assert "node_added" in sse_events
        assert "ask_opened" in sse_events
        assert "ask_answered" in sse_events
    finally:
        stop_sse.set()
        _stop_proc(proc)
