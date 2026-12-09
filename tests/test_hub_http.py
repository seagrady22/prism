"""The hub's HTTP routes, exercised against a real broker subprocess."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from prism.hub import start_broker_process

PRISM_ROOT = Path(__file__).resolve().parents[1]
SKELETON = "prism/skeleton.py"


def _http_json(port: int, method: str, path: str, payload: dict | None = None,
               headers: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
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
    proc, port = start_broker_process(PRISM_ROOT, port=0, state_dir=state_dir)
    try:
        code, health = _http_json(port, "GET", "/health")
        assert code == 200 and health["ok"] is True

        code, snap = _http_json(port, "GET", "/status")
        assert code == 200 and snap["nodes"] == [] and snap["open_asks"] == []
        assert "claude" in snap["adapters"] and "ag" in snap["adapters"]

        code, n1 = _http_json(port, "POST", "/nodes", {
            "node_id": "N1",
            "title": "Inspect the skeleton",
            "agent": "claude",
            "files": [SKELETON, "prism/hub.py", "notes/07-skeletons-sidechaining-and-multiband.md"],
            "done_when": "Explain how sidechain focus picks modes.",
        })
        assert code == 201 and n1["node_id"] == "N1" and "packet_text" not in n1
        assert n1["raw_tokens"] > n1["packet_tokens"]
        assert (state_dir / "packets" / "N1.md").is_file()

        code, pkt = _http_json(port, "GET", "/packet/N1")
        assert code == 200 and "# NODE N1 [claude]" in pkt["packet"]
        assert _http_json(port, "GET", "/packet/NOPE")[0] == 404

        key = f"{SKELETON}::compress_skeleton"
        code, ducked = _http_json(port, "POST", "/duck", {"node_id": "N1", "key_ids": [key]})
        assert code == 200 and ducked["packet_tokens"] < n1["packet_tokens"]
        _, ducked_pkt = _http_json(port, "GET", "/packet/N1")
        assert f"full] {key}" in ducked_pkt["packet"]

        code, dry = _http_json(port, "POST", "/dispatch",
                               {"node_id": "N1", "dry_run": True, "tmux_session": "prism-hub"})
        assert code == 200 and dry["dry_run"] is True
        assert dry["argv"][0] == "claude"
        assert dry["tmux_target"] == "prism-hub:0.2" and "N1.md" in dry["tmux_cmd"]

        code, ask = _http_json(port, "POST", "/asks", {"node_id": "N1", "question": "Keep the floor?"})
        assert code == 201 and ask["status"] == "open"
        code, ans = _http_json(port, "POST", "/answer", {"target": "N1", "answer": "Yes, keep it"})
        assert code == 200 and ans["status"] == "answered"
        _, after = _http_json(port, "GET", "/packet/N1")
        assert "Yes, keep it" in after["packet"]

        code, done = _http_json(port, "POST", "/complete", {"node_id": "N1", "found": "Verified."})
        assert code == 200 and done["status"] == "done"
        code, _ = _http_json(port, "POST", "/nodes",
                             {"node_id": "N2", "title": "Follow-up", "agent": "ag", "links_to": ["N1"]})
        assert code == 201
        _, n2_pkt = _http_json(port, "GET", "/packet/N2")
        assert "Verified." in n2_pkt["packet"]

        code, hyd = _http_json(port, "POST", "/hydrate",
                               {"node_id": "N1", "event_ids": [f"{SKELETON}::hydrate_spans"]})
        assert code == 200 and len(hyd["spans"]) == 1
        assert "def hydrate_spans" in hyd["spans"][0]["source"]

        assert _http_json(port, "GET", "/nope")[0] == 404
        assert _http_json(port, "POST", "/nodes", {"node_id": "BAD_ONLY"})[0] == 400
    finally:
        _stop(proc)
