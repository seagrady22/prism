"""The hub's HTTP routes, exercised against a real broker subprocess."""
from __future__ import annotations

import _thread
import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from prism import hub
from prism.hub import TOKEN_HEADER, NodeBroker, make_http_server, start_broker_process

PRISM_ROOT = Path(__file__).resolve().parents[1]
SKELETON = "prism/skeleton.py"


def _http_json(port: int, token: str, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json", TOKEN_HEADER: token},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return exc.code, json.loads(body) if body.strip().startswith("{") else {"error": body}


def _stop(proc) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
            proc.wait(timeout=5)


def test_http_routes_round_trip(tmp_path):
    state_dir = tmp_path / "state"
    proc, port, token = start_broker_process(PRISM_ROOT, port=0, state_dir=state_dir)

    def call(method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        return _http_json(port, token, method, path, payload)

    try:
        code, health = call("GET", "/health")
        assert code == 200 and health["ok"] is True

        code, snap = call("GET", "/status")
        assert code == 200 and snap["nodes"] == [] and snap["open_asks"] == []
        assert "claude" in snap["adapters"] and "ag" in snap["adapters"]

        code, n1 = call("POST", "/nodes", {
            "node_id": "N1",
            "title": "Inspect the skeleton",
            "agent": "claude",
            "files": [SKELETON, "prism/hub.py", "docs/how-prism-works.md"],
            "done_when": "Explain how sidechain focus picks modes.",
        })
        assert code == 201 and n1["node_id"] == "N1" and "packet_text" not in n1
        assert n1["raw_tokens"] > n1["packet_tokens"]
        assert (state_dir / "packets" / "N1.md").is_file()

        code, pkt = call("GET", "/packet/N1")
        assert code == 200 and "# NODE N1 [claude]" in pkt["packet"]
        assert call("GET", "/packet/NOPE")[0] == 404

        key = f"{SKELETON}::compress_skeleton"
        code, ducked = call("POST", "/duck", {"node_id": "N1", "key_ids": [key]})
        assert code == 200 and ducked["packet_tokens"] < n1["packet_tokens"]
        _, ducked_pkt = call("GET", "/packet/N1")
        assert f"## {SKELETON}" in ducked_pkt["packet"]
        assert "full] ::compress_skeleton" in ducked_pkt["packet"]

        code, dry = call("POST", "/dispatch",
                               {"node_id": "N1", "dry_run": True, "tmux_session": "prism-hub"})
        assert code == 200 and dry["dry_run"] is True
        assert dry["argv"][0] == "claude"
        assert dry["tmux_target"] == "prism-hub:0.2" and "N1.md" in dry["tmux_cmd"]

        code, ask = call("POST", "/asks", {"node_id": "N1", "question": "Keep the floor?"})
        assert code == 201 and ask["status"] == "open"
        code, ans = call("POST", "/answer", {"target": "N1", "answer": "Yes, keep it"})
        assert code == 200 and ans["status"] == "answered"
        _, after = call("GET", "/packet/N1")
        assert "Yes, keep it" in after["packet"]

        code, done = call("POST", "/complete", {"node_id": "N1", "found": "Verified."})
        assert code == 200 and done["status"] == "done"
        code, _ = call("POST", "/nodes",
                             {"node_id": "N2", "title": "Follow-up", "agent": "ag", "links_to": ["N1"]})
        assert code == 201
        _, n2_pkt = call("GET", "/packet/N2")
        assert "Verified." in n2_pkt["packet"]

        code, hyd = call("POST", "/hydrate",
                               {"node_id": "N1", "event_ids": [f"{SKELETON}::hydrate_spans"]})
        assert code == 200 and len(hyd["spans"]) == 1
        assert "def hydrate_spans" in hyd["spans"][0]["source"]

        assert call("GET", "/nope")[0] == 404
        assert call("POST", "/nodes", {"node_id": "BAD_ONLY"})[0] == 400
    finally:
        _stop(proc)


def test_the_client_never_asks_a_proxy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hub is on this computer. A company's proxy cannot reach it, and must not see the token."""
    with socket.create_server(("127.0.0.1", 0)) as closed:
        monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{closed.getsockname()[1]}")  # so asking the proxy fails
    monkeypatch.setenv("no_proxy", "")
    monkeypatch.setattr(urllib.request, "_opener", None)  # it keeps the settings of its first request
    srv = make_http_server(NodeBroker(tmp_path), port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert hub._api(srv.server_address[1], "GET", "/status", token=srv.token)["nodes"] == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_ctrl_c_ends_a_client_that_waits_for_the_hub() -> None:
    with socket.create_server(("127.0.0.1", 0)) as busy:  # takes the request and does not answer
        stop = threading.Timer(0.5, _thread.interrupt_main)
        hang_up = threading.Timer(15, busy.close)  # so that a client which does not hear Ctrl+C fails the test, not hangs it
        started = time.monotonic()
        for timer in (stop, hang_up):
            timer.start()
        try:
            with pytest.raises(KeyboardInterrupt):
                hub._api(busy.getsockname()[1], "GET", "/status", token="t")
        finally:
            for timer in (stop, hang_up):
                timer.cancel()
                timer.join(timeout=1)
    assert time.monotonic() - started < 10


def test_the_client_says_so_when_no_hub_answers() -> None:
    """Closing the hub's window leaves its token file behind, so a client may well ask for nothing."""
    with socket.create_server(("127.0.0.1", 0)) as gone:
        port = gone.getsockname()[1]
    with pytest.raises(SystemExit, match=f"No answer from the hub on port {port}"):
        hub._api(port, "GET", "/status", token="t")


def test_the_client_handles_http_protocol_errors_cleanly() -> None:
    """A non-HTTP reply or dropped response still exits with a clear one-line message."""
    with socket.create_server(("127.0.0.1", 0)) as bogus:
        port = bogus.getsockname()[1]

        def serve_garbage() -> None:
            conn, _ = bogus.accept()
            with conn:
                conn.recv(1024)
                conn.sendall(b"NOT_HTTP\r\n\r\n")

        t = threading.Thread(target=serve_garbage, daemon=True)
        t.start()
        try:
            with pytest.raises(SystemExit, match=f"No answer from the hub on port {port}"):
                hub._api(port, "GET", "/status", token="t")
        finally:
            t.join(timeout=2)


def test_hub_server_bind_does_not_call_reverse_dns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Loopback HubServer.server_bind must not call socket.getfqdn() (stalls 10-35s on macOS CI / offline hosts)."""
    def _forbid_getfqdn(*_args, **_kwargs):
        raise AssertionError("HubServer.server_bind must not trigger reverse DNS via socket.getfqdn()")

    monkeypatch.setattr(socket, "getfqdn", _forbid_getfqdn)
    srv = make_http_server(NodeBroker(tmp_path), host="127.0.0.1", port=0)
    try:
        assert srv.server_name == "127.0.0.1"
        assert srv.server_port == srv.server_address[1] > 0
    finally:
        srv.server_close()
