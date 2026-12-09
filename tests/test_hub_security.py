"""The hub answers only a local client holding its per-launch token, and never runs a command sent to it.

Before 2026-12-09 any web page open in a browser could start a program on this machine:
a text/plain POST to /dispatch with `cmd_override` needs no preflight, and nothing checked
Origin, Host or a token. These tests send that request and its variants and check nothing ran.
"""
from __future__ import annotations

import http.client
import json
import stat
import sys
import threading
from pathlib import Path

import pytest

from prism.hub import TOKEN_HEADER, NodeBroker, make_http_server

PRISM_ROOT = Path(__file__).resolve().parents[1]
ROUTES = [
    ("GET", "/health"),
    ("GET", "/status"),
    ("GET", "/packet/N1"),
    ("POST", "/nodes"),
    ("POST", "/dispatch"),
    ("POST", "/duck"),
    ("POST", "/asks"),
    ("POST", "/answer"),
    ("POST", "/hydrate"),
    ("POST", "/complete"),
]


@pytest.fixture()
def hub(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    broker.add_node("N1", "probe", agent="claude")
    srv = make_http_server(broker, host="127.0.0.1", port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, tmp_path
    srv.shutdown()
    srv.server_close()


def _request(srv, method: str, path: str, body: bytes = b"", headers: dict | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    try:
        conn.request(method, path, body=body or None, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _trusted(srv, **extra) -> dict:
    return {"Content-Type": "application/json", TOKEN_HEADER: srv.token, **extra}


def _marker_command(marker: Path) -> list[str]:
    return [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('ran')"]


def test_a_web_page_cannot_run_a_command(hub):
    srv, tmp = hub
    marker = tmp / "ran.txt"
    body = json.dumps({"node_id": "N1", "cmd_override": _marker_command(marker)}).encode()
    port = srv.server_address[1]
    # What any page can send cross-site with no preflight: text/plain, its own Origin, no token.
    simple = {"Content-Type": "text/plain", "Origin": "http://evil.example", "Sec-Fetch-Site": "cross-site"}
    assert _request(srv, "POST", "/dispatch", body, simple)[0] == 403
    # DNS rebinding: the page's own host name now points at 127.0.0.1, so the browser sends no Origin check.
    rebound = {"Content-Type": "text/plain", "Host": f"evil.example:{port}"}
    assert _request(srv, "POST", "/dispatch", body, rebound)[0] == 403
    # The same request from a local tool without the token.
    assert _request(srv, "POST", "/dispatch", body, {"Content-Type": "application/json"})[0] == 401
    assert not marker.exists()


def test_the_token_holder_cannot_send_a_command_either(hub):
    srv, tmp = hub
    marker = tmp / "ran.txt"
    body = json.dumps({"node_id": "N1", "cmd_override": _marker_command(marker)}).encode()
    code, reply = _request(srv, "POST", "/dispatch", body, _trusted(srv))
    assert code == 400 and b"cmd_override" in reply
    assert not marker.exists()


@pytest.mark.parametrize("method,path", ROUTES)
def test_every_route_needs_the_token(hub, method, path):
    srv, _ = hub
    body = b"{}" if method == "POST" else b""
    plain = {"Content-Type": "application/json"}
    assert _request(srv, method, path, body, plain)[0] == 401
    assert _request(srv, method, path, body, {**plain, TOKEN_HEADER: "not-the-token"})[0] == 401
    assert _request(srv, method, path, body, _trusted(srv))[0] not in (401, 403)


def test_browser_headers_and_foreign_hosts_are_refused_even_with_the_token(hub):
    srv, _ = hub
    port = srv.server_address[1]
    for extra in (
        {"Origin": "http://evil.example"},
        {"Origin": f"http://127.0.0.1:{port}"},
        {"Sec-Fetch-Site": "same-origin"},
        {"Host": f"evil.example:{port}"},
        {"Host": "127.0.0.1:1"},
    ):
        assert _request(srv, "GET", "/status", headers=_trusted(srv, **extra))[0] == 403, extra
    assert _request(srv, "GET", "/status", headers=_trusted(srv, Host=f"localhost:{port}"))[0] == 200


def test_posts_must_be_json(hub):
    srv, _ = hub
    body = json.dumps({"node_id": "N2", "title": "t"}).encode()
    assert _request(srv, "POST", "/nodes", body, _trusted(srv, **{"Content-Type": "text/plain"}))[0] == 415
    assert _request(srv, "POST", "/nodes", b"[1, 2]", _trusted(srv))[0] == 400
    assert _request(srv, "POST", "/nodes", b"{not json", _trusted(srv))[0] == 400


def test_oversized_bodies_are_refused_unread(hub):
    srv, _ = hub
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    try:
        conn.putrequest("POST", "/nodes")
        for name, value in _trusted(srv, **{"Content-Length": str(50_000_000)}).items():
            conn.putheader(name, value)
        conn.endheaders()
        assert conn.getresponse().status == 413
    finally:
        conn.close()


def test_node_ids_and_files_stay_inside_their_folders(hub):
    srv, tmp = hub
    for bad_id in ("../escape", "a/b", "..", "", "x" * 65, "-lead"):
        body = json.dumps({"node_id": bad_id, "title": "t"}).encode()
        assert _request(srv, "POST", "/nodes", body, _trusted(srv))[0] == 400, bad_id
    secret = tmp / "secret.py"
    secret.write_text("def leaked():\n    return 'outside the repo'\n")
    climb = "../" * 40 + str(secret).lstrip("/")
    for bad_file in (str(secret), climb, f"prism/{climb}"):
        body = json.dumps({"node_id": "N9", "title": "t", "files": [bad_file]}).encode()
        code, reply = _request(srv, "POST", "/nodes", body, _trusted(srv))
        assert code == 400 and b"outside the repo" in reply, bad_file
    assert sorted(p.name for p in (tmp / "state" / "packets").iterdir()) == ["N1.md"]


def test_dotted_paths_inside_the_repo_still_load(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "notes.md").write_text("# Kept\n\nbody\n")
    broker = NodeBroker(repo, state_dir=tmp_path / "state")
    node = broker.add_node("N1", "t", files=["./.github/notes.md"])
    assert ".github/notes.md" in node.packet_text


def test_the_token_is_fresh_private_and_removed_on_close(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    first = make_http_server(broker, port=0)
    second = make_http_server(broker, port=0)
    try:
        assert first.token != second.token and len(first.token) >= 40
        assert first.token_file.read_text().strip() == first.token
        assert stat.S_IMODE(first.token_file.stat().st_mode) == 0o600
    finally:
        first.server_close()
        second.server_close()
    assert not first.token_file.exists() and not second.token_file.exists()


def test_the_hub_binds_loopback_only(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    with pytest.raises(ValueError, match="loopback"):
        make_http_server(broker, host="0.0.0.0", port=0)


def test_the_state_dir_keeps_itself_out_of_git(tmp_path):
    NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    assert "*" in (tmp_path / "state" / ".gitignore").read_text().splitlines()
