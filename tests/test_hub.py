"""Tests for Prism Hub — Local Node Broker, HTTP API, User-Input Ask Queue & Hyper CLI."""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

from prism.hub import (
    TOKEN_HEADER,
    NodeBroker,
    detect_installed_adapters,
    make_http_server,
    render_hyper_workspace_script,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_broker_precompresses_node_ducks_on_sidechain_and_routes_user_asks(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / ".prism_hub")
    n1 = broker.add_node(
        "N1",
        "Inspect sidechain compression",
        agent="claude",
        files=("prism/skeleton.py", "prism/bands.py", "docs/how-prism-works.md"),
        done_when="Verify ducking gain floor and release recovery.",
    )
    assert n1.raw_tokens > n1.packet_tokens
    assert n1.compression_ratio >= 2.0
    assert (tmp_path / ".prism_hub" / "packets" / "N1.md").is_file()

    # Sidechain duck shrinks packet further while keeping key function lossless
    n1_ducked = broker.sidechain_duck("N1", ["prism/skeleton.py::compress_skeleton"])
    assert n1_ducked.packet_tokens < n1.packet_tokens
    assert "## prism/skeleton.py" in n1_ducked.packet_text
    assert "[MODEL:full] ::compress_skeleton" in n1_ducked.packet_text

    # Dispatch against a mock CLI worker that emits an `ASK:` user-input request!
    mock_ask_cmd = [sys.executable, "-c", "import sys; _ = sys.stdin.read(); print('ASK: Keep floor at 0.12?')"]
    res_ask = broker.dispatch_node("N1", cmd_override=mock_ask_cmd)
    assert res_ask["status"] == "waiting_input"
    assert res_ask["ask"]["question"] == "Keep floor at 0.12?"

    # Human answers via Control Deck -> injects sidechain-priority answer & marks ready
    ans = broker.answer_ask("N1", "Yes, keep 0.12")
    assert ans.status == "answered"
    assert broker.nodes["N1"].status == "ready"
    assert "Yes, keep 0.12" in broker.nodes["N1"].packet_text

    # Re-dispatch completes cleanly and feeds 1-hop `found` into linked node N2!
    mock_done_cmd = [sys.executable, "-c", "import sys; _ = sys.stdin.read(); print('Verified floor=0.12 passes.')"]
    res_done = broker.dispatch_node("N1", cmd_override=mock_done_cmd)
    assert res_done["status"] == "done"

    n2 = broker.add_node("N2", "Follow-up node", agent="ag", links_to=("N1",))
    assert "Verified floor=0.12 passes." in n2.packet_text

    # On-demand lossless span hydration
    spans = broker.hydrate_node_spans("N1", ["prism/bands.py::multiband_compress_bands"])
    assert len(spans) == 1 and "def multiband_compress_bands" in spans[0]["source"]


def test_http_server_and_hyper_launcher_round_trip(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / ".prism_hub")
    srv = make_http_server(broker, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        def call(method: str, path: str, payload: dict | None = None) -> dict:
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=data,
                method=method,
                headers={"Content-Type": "application/json", TOKEN_HEADER: srv.token},
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))

        added = call("POST", "/nodes", {
            "node_id": "N-API",
            "title": "Minimal API node",
            "agent": "ag-sdk",
            "files": ["prism/skeleton.py"],
        })
        assert added["node_id"] == "N-API"
        assert added["compression_ratio"] >= 1.5

        dry = call("POST", "/dispatch", {"node_id": "N-API", "dry_run": True, "tmux_session": "prism-hub"})
        assert dry["dry_run"] is True and dry["agent"] == "ag-sdk"
        assert dry["tmux_target"] == "prism-hub:0.3"
        assert "N-API.md" in dry["tmux_cmd"]

        snap = call("GET", "/status")
        assert len(snap["nodes"]) == 1
    finally:
        srv.shutdown()
        srv.server_close()

    script = render_hyper_workspace_script(str(PRISM_ROOT), port=8765)
    assert "tmux new-session" in script
    assert "mouse on" in script
    assert "Control Deck paused (broker still live" in script
    assert "Already inside tmux session" in script
    assert "CLAUDE NODE SLOT" in script
    assert "ANTIGRAVITY NODE SLOT" in script
    adapters = detect_installed_adapters()
    assert isinstance(adapters, dict)
    assert "codex" in adapters
