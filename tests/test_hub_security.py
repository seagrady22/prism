"""The hub answers only a local client holding its per-launch token, and never runs a command sent to it.

Before 2026-12-09 any web page open in a browser could start a program on this machine:
a text/plain POST to /dispatch with `cmd_override` needs no preflight, and nothing checked
Origin, Host or a token. These tests send that request and its variants and check nothing ran.
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from prism.hub import MAX_BODY_BYTES, TOKEN_HEADER, NodeBroker, main as hub_main, make_http_server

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
    _like_a_folder_on_c(tmp_path)
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    first = make_http_server(broker, port=0)
    second = make_http_server(broker, port=0)
    try:
        assert first.token != second.token and len(first.token) >= 40
        assert first.token_file.read_text().strip() == first.token
        assert _is_private(first.token_file, 0o600)
    finally:
        first.server_close()
        second.server_close()
    assert not first.token_file.exists() and not second.token_file.exists()


def test_the_hub_binds_loopback_only(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    with pytest.raises(ValueError, match="loopback"):
        make_http_server(broker, host="0.0.0.0", port=0)


def test_a_second_hub_does_not_take_the_port_of_a_running_one(tmp_path):
    """Windows lets it, unless told otherwise. Then both run, and the first gets every request meant for the second."""
    first = make_http_server(NodeBroker(tmp_path / "one"), port=0)
    port = first.server_address[1]
    try:
        with pytest.raises(OSError):
            make_http_server(NodeBroker(tmp_path / "two"), port=port)
        with pytest.raises(SystemExit, match=f"cannot start on port {port}"):
            hub_main(["serve", "--repo", str(tmp_path / "two"), "--port", str(port)])
    finally:
        first.server_close()
    make_http_server(NodeBroker(tmp_path / "two"), port=port).server_close()  # free again at once


def test_the_state_dir_keeps_itself_out_of_git(tmp_path):
    NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    assert "*" in (tmp_path / "state" / ".gitignore").read_text().splitlines()


def test_security_headers_are_sent_on_every_response(hub):
    srv, _ = hub
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    try:
        conn.request("GET", "/health", headers=_trusted(srv))
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 200
        assert resp.getheader("X-Content-Type-Options") == "nosniff"
        assert resp.getheader("X-Frame-Options") == "DENY"
        assert "frame-ancestors 'none'" in (resp.getheader("Content-Security-Policy") or "")
        assert resp.getheader("Cache-Control") == "no-store"
    finally:
        conn.close()


def test_negative_content_length_and_chunked_encoding_are_refused(hub):
    srv, _ = hub
    code, _ = _request(srv, "POST", "/nodes", b"", _trusted(srv, **{"Content-Length": "-5"}))
    assert code == 400
    code, _ = _request(srv, "POST", "/nodes", b"0\r\n\r\n", _trusted(srv, **{"Transfer-Encoding": "chunked"}))
    assert code == 411


def test_a_refusal_reaches_a_client_that_is_still_sending(hub):
    """The hub refuses these on the headers alone. The body comes later, and the reason must still arrive."""
    srv, _ = hub
    for header, body, code in (
        ({"Transfer-Encoding": "chunked"}, b"0\r\n\r\n", b"411"),
        ({"Content-Length": str(MAX_BODY_BYTES + 1)}, b"x" * (MAX_BODY_BYTES + 1), b"413"),
    ):
        head = "".join(f"{k}: {v}\r\n" for k, v in _trusted(srv, **header).items())
        with socket.create_connection(srv.server_address[:2], timeout=10) as client:
            client.sendall(f"POST /nodes HTTP/1.1\r\nHost: 127.0.0.1:{srv.server_address[1]}\r\n{head}\r\n".encode())
            time.sleep(0.2)  # by now the hub has answered
            client.sendall(body)
            reply = b""
            while b"\r\n" not in reply and len(reply) < 64:
                chunk = client.recv(64)
                if not chunk:
                    break
                reply += chunk
            assert reply.startswith(b"HTTP/1.0 " + code), reply


def test_tmux_session_injection_and_session_pinning_are_refused(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state", allowed_tmux_session="prism-hub")
    broker.add_node("N1", "probe", agent="claude")
    srv = make_http_server(broker, host="127.0.0.1", port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        # Flags, pane IDs, target syntax, shell chars -> 400
        for bad_sess in ("-L evil", "%0", "other:0.0", "a;id", "../x", ""):
            body = json.dumps({"node_id": "N1", "dry_run": True, "tmux_session": bad_sess}).encode()
            assert _request(srv, "POST", "/dispatch", body, _trusted(srv))[0] == 400, bad_sess
        # Valid session name that does NOT match pinned `allowed_tmux_session` -> 403
        body = json.dumps({"node_id": "N1", "dry_run": True, "tmux_session": "other-session"}).encode()
        assert _request(srv, "POST", "/dispatch", body, _trusted(srv))[0] == 403
        # Pinned session succeeds
        body = json.dumps({"node_id": "N1", "dry_run": True, "tmux_session": "prism-hub"}).encode()
        assert _request(srv, "POST", "/dispatch", body, _trusted(srv))[0] == 200
    finally:
        srv.shutdown()
        srv.server_close()


ALL_USERS = "*S-1-5-11"  # "Authenticated Users" in every language of Windows


def _like_a_folder_on_c(folder: Path) -> None:
    """On Windows a new folder takes over its parent's rights, and under C:\\ every user may change files."""
    if os.name == "nt":
        subprocess.run(["icacls", str(folder), "/grant", f"{ALL_USERS}:(OI)(CI)(M)"], check=True, capture_output=True)


def _is_private(path: Path, mode: int) -> bool:
    if os.name != "nt":
        return stat.S_IMODE(path.stat().st_mode) == mode
    if sys.version_info < (3, 12, 4):
        return True  # Python does not make private folders there yet
    found = subprocess.run(["icacls", str(path), "/findsid", ALL_USERS], check=True, capture_output=True, text=True)
    return path.name not in found.stdout


def test_state_dir_and_packets_are_private_and_symlink_safe(tmp_path):
    _like_a_folder_on_c(tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (repo / ".env").write_text("API_KEY=secret\n", encoding="utf-8")

    state_dir = tmp_path / "state"
    broker = NodeBroker(repo, state_dir=state_dir)
    assert _is_private(state_dir, 0o700)
    assert _is_private(state_dir / "packets", 0o700)

    # Planted symlink at packet destination is unlinked, never followed!
    victim = tmp_path / "victim.txt"
    victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
    (state_dir / "packets" / "N1.md").symlink_to(victim)

    broker.add_node("N1", "probe", files=["app.py"])
    assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"
    pkt = state_dir / "packets" / "N1.md"
    assert not pkt.is_symlink() and _is_private(pkt, 0o600)

    # Sensitive files, oversized files, and bare-string `files` payloads are refused
    import pytest as _pt
    with _pt.raises(ValueError, match="sensitive"):
        broker.add_node("N2", "env", files=[".env"])
    huge = repo / "huge.py"
    huge.write_text("x = 1\n" * 400_000, encoding="utf-8")
    with _pt.raises(ValueError, match="per-file limit"):
        broker.add_node("N3", "big", files=["huge.py"])


def test_malformed_field_types_invalid_packet_route_and_dispatch_timeout(hub):
    srv, _ = hub
    # Passing a bare string for `files` must be rejected (400), not iterated character-by-character!
    body = json.dumps({"node_id": "N2", "title": "t", "files": "prism/hub.py"}).encode()
    assert _request(srv, "POST", "/nodes", body, _trusted(srv))[0] == 400
    assert _request(srv, "GET", "/packet/..%2Fbad", headers=_trusted(srv))[0] == 400


def test_dispatch_worker_timeout_does_not_hang(tmp_path):
    broker = NodeBroker(PRISM_ROOT, state_dir=tmp_path / "state")
    broker.add_node("N1", "slow")
    res = broker.dispatch_node(
        "N1",
        cmd_override=[sys.executable, "-c", "import time; time.sleep(5)"],
        timeout=0.15,
    )
    assert res["status"] == "error" and "timed out" in res["found"]


def test_hyper_script_quotes_metacharacters_and_passes_bash_syntax_check():
    import subprocess
    from prism.hub import render_hyper_workspace_script

    tricky_repo = "/tmp/repo with spaces $(echo NOPE) `id`"
    script = render_hyper_workspace_script(tricky_repo, port=8765, session="prism-hub")
    if os.name != "nt":  # the script is for tmux; "bash" on Windows may be the one that starts WSL
        proc = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
        assert proc.returncode == 0, proc.stderr
    assert "--tmux-session prism-hub" in script

    with pytest.raises(ValueError, match="Unsafe ag_cmd"):
        render_hyper_workspace_script("/tmp/repo", ag_cmd="agy; rm -rf /")


def test_skeleton_walk_refuses_symlink_escape_sensitive_files_and_oversized_files(tmp_path):
    from prism.skeleton import _walk

    outside = tmp_path / "outside.py"
    outside.write_text("def leaked():\n    return 1\n", encoding="utf-8")
    root = tmp_path / "project"
    root.mkdir()
    (root / "ok.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / "escape.py").symlink_to(outside)
    (root / "huge.py").write_text("x = 1\n" * 400_000, encoding="utf-8")

    walked = [p.name for p in _walk(root)]
    assert walked == ["ok.py"]
