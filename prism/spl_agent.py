"""Zero-dependency In-VM Prism SPL Agent Harness & `virtio-serial` ↔ `spl_secret_proxy` Relay.

Ships inside `/opt/prism-pkg` (Python 3.10+ stdlib only) so each Tag-Team / Helix agent can run
directly inside its own airgapped SPL Kernel A microVM (`-nic none`, UID `nobody`, Landlock RO)
while keeping ALL real LLM API keys strictly on the host inside `spl_secret_proxy.py`:

  1. **Zero-Network Guest Transport (`SPL-PROXY-FRAME-V1`):**
     Frames LLM API requests as bounded NDJSON over a QEMU `virtio-serial` chardev
     (`/dev/vport0p1`) or Unix socket connected strictly to the host-side `VirtioSecretProxyRelay`,
     which forwards ONLY allowlisted provider paths (`/anthropic/v1/messages`,
     `/openai/v1/chat/completions`, `/openai/v1/responses`, `/gemini/v1beta/models/...`) to
     `spl_secret_proxy.py` using the unit's revocable `SPL_DUMMY_KEY_DO_NOT_USE_<unit>` token.
  2. **Confined In-VM Prism Toolbox (`SPLGuestToolbox`):**
     Exposes `prism_skeleton`, `prism_hydrate`, `prism_ac_check`, `prism_ac_assess`,
     `prism_ac_probe`, `prism_ac_audit`, `prism_ac_continue`, `prism_ac_learn`, `prism_ac_diff`,
     `prism_glue`, `prism_defects`, `list_files`, and atomic `/workspace/out` artifact writes strictly inside
     confined roots honoring `prism/security_gate.py`.
  3. **Zero-Key Fail-Closed Guard (`assert_zero_real_keys_in_env`):**
     Refuses to start inside a guest if any real API key pattern appears in guest environment vars.
  4. **Structured Verdict Parser (`parse_agent_verdict`):**
     Extracts `motion`, `goalpost_integrity`, `next_distinguishing_case`, `verdict`, and
     `cited_paths` for mechanical cross-strand reconciliation and shot-angle tracking.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import selectors
import socket
import stat
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Mapping, Sequence
import urllib.error
import urllib.request

from prism import ac as prism_ac
from prism._safe_io import safe_read_regular_file
from prism.defects import scan_boundary_defects, scan_python_defects
from prism.security_gate import SecurityError, _matches_deny_list
from prism.skeleton import compress_skeleton, extract_skeleton, hydrate_spans, render_skeleton

__all__ = [
    "PROXY_FRAME_VERSION",
    "MAX_FRAME_BYTES",
    "ALLOWED_PROVIDERS",
    "DUMMY_KEY_PREFIX",
    "VIRTIO_PORT_NAME",
    "assert_zero_real_keys_in_env",
    "validate_proxy_frame",
    "build_virtio_qemu_args",
    "VirtioSecretProxyRelay",
    "StreamProxyTransport",
    "HTTPProxyTransport",
    "SPLGuestToolbox",
    "run_spl_agent_loop",
    "parse_agent_verdict",
    "main",
]

PROXY_FRAME_VERSION = 1
MAX_FRAME_BYTES = 2 * 1024 * 1024  # 2 MiB hard cap matching spl_secret_proxy.py
DUMMY_KEY_PREFIX = "SPL_DUMMY_KEY_DO_NOT_USE_"
VIRTIO_PORT_NAME = "spl.secret.proxy"

ALLOWED_PROVIDERS: Mapping[str, tuple[str, ...]] = {
    "anthropic": ("/v1/messages", "/v1/models"),
    "openai": ("/v1/responses", "/v1/chat/completions", "/v1/models"),
    "gemini": ("/v1beta/models",),
}

_REAL_KEY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(r"sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?<![A-Za-z])sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)
_DUMMY_SMUGGLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    *_REAL_KEY_PATTERNS,
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
)


def _contains_real_key_pattern(value: str) -> bool:
    """Return True if `value` contains a real LLM API key pattern, even behind an alphanumeric prefix."""
    if any(rx.search(value) for rx in _REAL_KEY_PATTERNS):
        return True
    if DUMMY_KEY_PREFIX in value:
        tail = value.split(DUMMY_KEY_PREFIX, 1)[1]
        if any(rx.search(tail) for rx in _DUMMY_SMUGGLE_PATTERNS):
            return True
    return False


_FORBIDDEN_PATH_TOKENS: tuple[str, ...] = ("..", "%2e", "%2f", "%5c", "%00", "%25", "\\", "\x00", "\r", "\n")
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]+$")
_FORBIDDEN_HEADERS: frozenset[str] = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "upgrade",
        "forwarded",
        "x-forwarded-for",
        "x-forwarded-host",
        "x-forwarded-proto",
    }
)
_MODEL_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_VIRTIO_PORT_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_UMASK_LOCK = threading.Lock()
_GEMINI_MODEL_ALIASES: Mapping[str, str] = {
    "neon": "gemini-2.5-pro",
    "gemini neon (high)": "gemini-2.5-pro",
    "gemini neon (xhigh)": "gemini-2.5-pro",
    "carbon": "gemini-2.5-flash",
    "gemini carbon (high)": "gemini-2.5-flash",
    "helium": "gemini-2.5-flash-lite",
    "gemini helium (high)": "gemini-2.5-flash-lite",
}


def assert_zero_real_keys_in_env(env: Mapping[str, str] | None = None) -> None:
    """Fail closed if a real LLM API key ever leaks into an SPL guest environment."""
    target = os.environ if env is None else env
    for k, v in target.items():
        if not isinstance(v, str) or not v:
            continue
        # Always scan even DUMMY_KEY_PREFIX* values so a real key cannot be smuggled behind the prefix.
        if _contains_real_key_pattern(v):
            raise SecurityError(
                f"SPL zero-key invariant violated: real API key pattern detected in guest env {k!r}."
            )


def validate_proxy_frame(frame: Mapping[str, Any]) -> tuple[str, str, str, dict[str, str], Any]:
    """Validate an incoming `SPL-PROXY-FRAME-V1` request strictly before forwarding to `spl_secret_proxy`."""
    if not isinstance(frame, Mapping):
        raise SecurityError("Proxy frame must be a JSON object.")
    v = frame.get("v")
    if isinstance(v, bool) or not isinstance(v, int) or v != PROXY_FRAME_VERSION:
        raise SecurityError(f"Unsupported proxy frame version: {v!r}")
    provider = str(frame.get("provider", "")).strip().lower()
    if provider not in ALLOWED_PROVIDERS:
        raise SecurityError(f"Disallowed provider {provider!r}; allowed: {', '.join(sorted(ALLOWED_PROVIDERS))}")
    method = str(frame.get("method", "POST")).strip().upper()
    if method not in ("POST", "GET"):
        raise SecurityError(f"Disallowed HTTP method {method!r}")
    path = str(frame.get("path", "")).strip()
    low_path = path.lower()
    if not path.startswith("/") or any(tok in low_path for tok in _FORBIDDEN_PATH_TOKENS):
        raise SecurityError(f"Blocked unsafe proxy path: {path!r}")
    allowed_prefixes = ALLOWED_PROVIDERS[provider]
    if not any(path == pfx or path.startswith(pfx + "/") or path.startswith(pfx + ":") for pfx in allowed_prefixes):
        raise SecurityError(f"Path {path!r} outside allowlist for provider {provider!r}")

    raw_headers = frame.get("headers") or {}
    if not isinstance(raw_headers, Mapping):
        raise SecurityError("Frame headers must be a JSON object.")
    headers: dict[str, str] = {}
    has_dummy = False
    for hk, hv in raw_headers.items():
        raw_k = str(hk).strip()
        lk = raw_k.lower()
        sv = str(hv).strip()
        if not raw_k or not _HEADER_NAME_RE.fullmatch(raw_k):
            raise SecurityError(f"Invalid header name: {hk!r}")
        if lk in _FORBIDDEN_HEADERS:
            raise SecurityError(f"Blocked forbidden header: {hk!r}")
        if any(c in sv for c in ("\r", "\n", "\x00")):
            raise SecurityError(f"Invalid header value for {hk!r}")
        if lk in ("x-api-key", "x-goog-api-key", "authorization"):
            token_val = sv[7:].strip() if (lk == "authorization" and sv.lower().startswith("bearer ")) else sv
            if not token_val.startswith(DUMMY_KEY_PREFIX):
                raise SecurityError("Guest proxy requests must carry a revocable SPL dummy capability token.")
            if _contains_real_key_pattern(token_val):
                raise SecurityError("Real API key pattern smuggled inside SPL dummy capability token.")
            has_dummy = True
        elif _contains_real_key_pattern(sv):
            raise SecurityError(f"Real API key pattern smuggled inside proxy header {raw_k!r}.")
        headers[raw_k] = sv
    if not has_dummy:
        raise SecurityError("Missing revocable SPL_DUMMY_KEY_DO_NOT_USE_* capability token in request headers.")
    return provider, method, path, headers, frame.get("body")


def build_virtio_qemu_args(socket_path: str | Path, *, port_name: str = VIRTIO_PORT_NAME) -> list[str]:
    """Return QEMU arguments wiring a `-nic none` guest to a host-side listening `VirtioSecretProxyRelay`."""
    raw_sock = str(socket_path)
    if not raw_sock.strip() or "," in raw_sock or any(ord(c) < 32 or ord(c) == 127 for c in raw_sock):
        raise SecurityError(f"Unsafe virtio socket path rejected (possible QEMU option injection): {raw_sock!r}")
    sock = str(Path(socket_path).expanduser().resolve())
    if not sock or "," in sock or any(ord(c) < 32 or ord(c) == 127 for c in sock):
        raise SecurityError(f"Unsafe resolved virtio socket path rejected: {sock!r}")
    if not isinstance(port_name, str) or not _VIRTIO_PORT_NAME_RE.fullmatch(port_name):
        raise SecurityError(f"Unsafe virtio port_name rejected: {port_name!r}")
    return [
        "-chardev",
        f"socket,id=splproxy,path={sock},server=off",
        "-device",
        "virtio-serial-device",
        "-device",
        f"virtserialport,chardev=splproxy,name={port_name}",
    ]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class VirtioSecretProxyRelay:
    """Host-side Unix-socket relay bridging a `-nic none` SPL guest `virtio-serial` port to `spl_secret_proxy`."""

    def __init__(
        self,
        socket_path: str | Path,
        proxy_base_url: str,
        *,
        expected_dummy_key: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        raw_sock = Path(socket_path).expanduser()
        if raw_sock.name in ("", ".", ".."):
            raise SecurityError(f"Unsafe virtio socket path: {socket_path!r}")
        self.socket_path = raw_sock.parent.resolve() / raw_sock.name
        self.proxy_base_url = proxy_base_url.rstrip("/")
        self.expected_dummy_key = expected_dummy_key
        self.timeout_s = float(timeout_s)
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self.requests_forwarded = 0
        self.requests_blocked = 0

    def handle_frame_dict(self, frame: Mapping[str, Any]) -> dict[str, Any]:
        req_id = str(frame.get("id", "")) if isinstance(frame, Mapping) else ""
        try:
            provider, method, path, headers, body = validate_proxy_frame(frame)
            if self.expected_dummy_key:
                auth_tokens: list[str] = []
                for hk, hv in headers.items():
                    lk = hk.lower()
                    if lk in ("x-api-key", "x-goog-api-key", "authorization"):
                        tok = hv[7:].strip() if (lk == "authorization" and hv.lower().startswith("bearer ")) else hv
                        auth_tokens.append(tok)
                if not auth_tokens or any(t != self.expected_dummy_key for t in auth_tokens):
                    raise SecurityError("Capability token mismatch for this SPL unit.")
        except SecurityError as exc:
            self.requests_blocked += 1
            return {"v": PROXY_FRAME_VERSION, "id": req_id, "status": 403, "body": None, "error": str(exc)}

        url = f"{self.proxy_base_url}/{provider}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req_headers = dict(headers)
        if data is not None and not any(k.lower() == "content-type" for k in req_headers):
            req_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        opener = urllib.request.build_opener(_NoRedirect())
        try:
            with opener.open(req, timeout=self.timeout_s) as resp:
                raw = resp.read(MAX_FRAME_BYTES + 1)
                if len(raw) > MAX_FRAME_BYTES:
                    return {"v": PROXY_FRAME_VERSION, "id": req_id, "status": 502, "body": None, "error": "Response exceeds 2 MiB cap"}
                self.requests_forwarded += 1
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    parsed = {"raw_text": raw.decode("utf-8", errors="replace")}
                return {"v": PROXY_FRAME_VERSION, "id": req_id, "status": int(resp.status), "body": parsed, "error": None}
        except urllib.error.HTTPError as exc:
            err_body = exc.read(4096).decode("utf-8", errors="replace") if exc.fp else str(exc)
            return {"v": PROXY_FRAME_VERSION, "id": req_id, "status": int(exc.code), "body": None, "error": err_body}
        except (urllib.error.URLError, OSError) as exc:
            return {"v": PROXY_FRAME_VERSION, "id": req_id, "status": 502, "body": None, "error": str(exc)}

    def _serve_client(self, conn: socket.socket) -> None:
        conn.settimeout(self.timeout_s)
        with conn, conn.makefile("rwb", buffering=0) as rw:
            while not self._stop.is_set():
                try:
                    raw_line = rw.readline(MAX_FRAME_BYTES + 1)
                except OSError:
                    break
                if not raw_line:
                    break
                oversized = len(raw_line) > MAX_FRAME_BYTES
                if oversized:
                    self.requests_blocked += 1
                    resp = {"v": PROXY_FRAME_VERSION, "id": "", "status": 413, "body": None, "error": "Frame exceeds 2 MiB cap"}
                else:
                    try:
                        frame = json.loads(raw_line.decode("utf-8"))
                        resp = self.handle_frame_dict(frame)
                    except Exception as exc:
                        self.requests_blocked += 1
                        resp = {"v": PROXY_FRAME_VERSION, "id": "", "status": 400, "body": None, "error": f"Malformed frame: {exc}"}
                try:
                    rw.write((json.dumps(resp, separators=(",", ":")) + "\n").encode("utf-8"))
                except OSError:
                    break
                if oversized:
                    # Shut down write half after 413, then drain unread inbound bytes (bounded by
                    # time & size) before closing `conn` so Linux AF_UNIX never raises ECONNRESET
                    # on the peer and unread tail bytes can never desync subsequent frames.
                    try:
                        conn.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    drain_cap = max(MAX_FRAME_BYTES, 65536)
                    drained = 0
                    deadline = time.monotonic() + 0.5
                    try:
                        conn.settimeout(0.15)
                        while drained < drain_cap and time.monotonic() < deadline:
                            chunk = conn.recv(min(65536, drain_cap - drained))
                            if not chunk:
                                break
                            drained += len(chunk)
                    except OSError:
                        pass
                    break

    def start(self) -> None:
        if not hasattr(socket, "AF_UNIX"):
            raise RuntimeError("VirtioSecretProxyRelay requires POSIX Unix domain sockets (socket.AF_UNIX).")
        self.socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            st = os.lstat(self.socket_path)
        except FileNotFoundError:
            st = None
        if st is not None:
            if not stat.S_ISSOCK(st.st_mode):
                raise SecurityError(f"Refusing to unlink non-socket path at {self.socket_path}")
            self.socket_path.unlink()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            if hasattr(os, "umask"):
                with _UMASK_LOCK:
                    old_umask = os.umask(0o177)
                    try:
                        srv.bind(str(self.socket_path))
                    finally:
                        os.umask(old_umask)
            else:
                srv.bind(str(self.socket_path))
            os.chmod(self.socket_path, 0o600)
            srv.listen(4)
            srv.settimeout(0.2)
        except Exception:
            try:
                srv.close()
            except OSError:
                pass
            raise
        self._sock = srv

        def _loop() -> None:
            while not self._stop.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._serve_client, args=(conn,), daemon=True).start()

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        try:
            st = os.lstat(self.socket_path)
        except OSError:
            st = None
        if st is not None and stat.S_ISSOCK(st.st_mode):
            try:
                self.socket_path.unlink()
            except OSError:
                pass


class StreamProxyTransport:
    """Guest-side `SPL-PROXY-FRAME-V1` transport over a `virtio-serial` device or Unix socket."""

    def __init__(self, endpoint: str | Path, *, timeout_s: float = 30.0) -> None:
        self.endpoint = Path(endpoint)
        self.timeout_s = float(timeout_s)
        self._seq = 0

    def _wait_fd_ready(self, fd: int | None, *, mode: str, deadline: float) -> None:
        if fd is None or os.name == "nt":
            return
        rem = deadline - time.monotonic()
        if rem <= 0:
            raise TimeoutError(f"SPL secret proxy transport timed out after {self.timeout_s}s.")
        ev_mask = selectors.EVENT_WRITE if mode == "w" else selectors.EVENT_READ
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(fd, ev_mask)
                ready = sel.select(timeout=rem)
        except (OSError, ValueError):
            return
        if not ready:
            raise TimeoutError(f"SPL secret proxy transport timed out after {self.timeout_s}s.")

    def send(self, provider: str, path: str, headers: Mapping[str, str], body: Mapping[str, Any]) -> dict[str, Any]:
        self._seq += 1
        req_id = f"req-{self._seq}"
        frame = {
            "v": PROXY_FRAME_VERSION,
            "id": req_id,
            "provider": provider,
            "method": "POST",
            "path": path,
            "headers": dict(headers),
            "body": dict(body),
        }
        payload = (json.dumps(frame, separators=(",", ":")) + "\n").encode("utf-8")
        if len(payload) > MAX_FRAME_BYTES:
            raise ValueError("Outbound proxy frame exceeds 2 MiB cap.")
        # Support Unix domain socket (host tests / QEMU chardev) or character device (/dev/vport0p1)
        if self.endpoint.is_socket():
            if not hasattr(socket, "AF_UNIX"):
                raise RuntimeError("StreamProxyTransport Unix socket mode requires POSIX socket.AF_UNIX.")
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout_s)
                s.connect(str(self.endpoint))
                s.sendall(payload)
                with s.makefile("rb", buffering=0) as r:
                    raw = r.readline(MAX_FRAME_BYTES + 1)
        else:
            deadline = time.monotonic() + self.timeout_s
            with self.endpoint.open("r+b", buffering=0) as dev:
                dev_fd: int | None = None
                is_reg = False
                try:
                    cand_fd = dev.fileno()
                    if isinstance(cand_fd, int) and cand_fd >= 0:
                        dev_fd = cand_fd
                        is_reg = stat.S_ISREG(os.fstat(dev_fd).st_mode)
                except (AttributeError, OSError, ValueError):
                    dev_fd = None
                view = memoryview(payload)
                written = 0
                while written < len(payload):
                    self._wait_fd_ready(dev_fd, mode="w", deadline=deadline)
                    try:
                        n = dev.write(view[written:])
                    except BlockingIOError:
                        n = None
                    if n is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(f"SPL secret proxy transport timed out after {self.timeout_s}s.")
                        time.sleep(0.005)
                        continue
                    if n <= 0:
                        raise OSError("Short write (0 bytes) on SPL secret proxy transport.")
                    written += n
                if dev_fd is not None and not is_reg and os.name != "nt":
                    buf = bytearray()
                    while len(buf) <= MAX_FRAME_BYTES:
                        self._wait_fd_ready(dev_fd, mode="r", deadline=deadline)
                        try:
                            ch = dev.read(1)
                        except BlockingIOError:
                            ch = None
                        if ch is None:
                            if time.monotonic() >= deadline:
                                raise TimeoutError(f"SPL secret proxy transport timed out after {self.timeout_s}s.")
                            time.sleep(0.005)
                            continue
                        if not ch:
                            break
                        buf.extend(ch)
                        if ch == b"\n":
                            break
                    raw = bytes(buf)
                else:
                    self._wait_fd_ready(dev_fd, mode="r", deadline=deadline)
                    raw = dev.readline(MAX_FRAME_BYTES + 1)
        if not raw:
            raise OSError("Empty response from SPL secret proxy transport.")
        if len(raw) > MAX_FRAME_BYTES:
            raise ValueError("Inbound proxy frame exceeds 2 MiB cap.")
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("SPL secret proxy response must be a JSON object.")
        if parsed.get("id") != req_id:
            raise ValueError(
                f"SPL secret proxy frame id mismatch: expected {req_id!r}, got {parsed.get('id')!r}."
            )
        return parsed


class HTTPProxyTransport:
    """Direct loopback HTTP transport to `spl_secret_proxy.py` (for host/local verification)."""

    def __init__(self, proxy_base_url: str, *, timeout_s: float = 30.0) -> None:
        self.proxy_base_url = proxy_base_url.rstrip("/")
        self.timeout_s = float(timeout_s)

    def send(self, provider: str, path: str, headers: Mapping[str, str], body: Mapping[str, Any]) -> dict[str, Any]:
        v_provider, v_method, v_path, v_headers, v_body = validate_proxy_frame(
            {
                "v": PROXY_FRAME_VERSION,
                "provider": provider,
                "method": "POST",
                "path": path,
                "headers": headers,
                "body": body,
            }
        )
        data = json.dumps(v_body).encode("utf-8") if v_body is not None else None
        frame_bytes = len(
            json.dumps(
                {
                    "v": PROXY_FRAME_VERSION,
                    "provider": v_provider,
                    "method": v_method,
                    "path": v_path,
                    "headers": v_headers,
                    "body": v_body,
                },
                separators=(",", ":"),
            ).encode("utf-8")
        )
        if frame_bytes > MAX_FRAME_BYTES:
            raise ValueError("Outbound proxy frame exceeds 2 MiB cap.")
        url = f"{self.proxy_base_url}/{v_provider}{v_path}"
        hdrs = dict(v_headers)
        if data is not None and not any(k.lower() == "content-type" for k in hdrs):
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=hdrs, method=v_method)
        opener = urllib.request.build_opener(_NoRedirect())
        with opener.open(req, timeout=self.timeout_s) as resp:
            raw = resp.read(MAX_FRAME_BYTES + 1)
            if len(raw) > MAX_FRAME_BYTES:
                return {
                    "v": PROXY_FRAME_VERSION,
                    "status": 502,
                    "body": None,
                    "error": "Response exceeds 2 MiB cap",
                }
            return {
                "v": PROXY_FRAME_VERSION,
                "status": int(resp.status),
                "body": json.loads(raw.decode("utf-8")),
                "error": None,
            }


# ---------------------------------------------------------------------------
# Confined In-VM Prism Toolbox
# ---------------------------------------------------------------------------


def _decode_ac_json_value(obj: Any) -> Any:
    """Decode Prism AC wire rationals `{"$rational": "p/q"}` and finite JSON floats into exact Fractions."""
    if isinstance(obj, Mapping):
        if len(obj) == 1 and "$rational" in obj:
            raw = obj["$rational"]
            if not isinstance(raw, str) or len(raw) > 64 or not re.fullmatch(r"-?[0-9]+(?:/[0-9]+)?", raw):
                raise ValueError("invalid $rational, expected a string such as '1/3'")
            return Fraction(raw)
        return {k: _decode_ac_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_decode_ac_json_value(v) for v in obj]
    if type(obj) is float:
        if not math.isfinite(obj):
            raise ValueError("non-finite float in AC inputs")
        return Fraction(str(obj))
    return obj


class SPLGuestToolbox:
    """Zero-dependency Prism tool surface confined to `repo_root` (RO) and `out_dir` (WO)."""

    def __init__(self, repo_root: str | Path, out_dir: str | Path, *, glue_seat=None) -> None:
        self._glue_seat = glue_seat
        self.repo_root = Path(os.path.realpath(str(repo_root)))
        self.out_dir = Path(os.path.realpath(str(out_dir)))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.cited_paths: list[str] = []

    def _confine_repo(self, rel_path: str) -> Path:
        cand = Path(os.path.realpath(str(self.repo_root / rel_path)))
        try:
            common = os.path.commonpath([str(cand), str(self.repo_root)])
        except ValueError as exc:
            raise SecurityError(f"Path escapes confined repo root: {rel_path!r}") from exc
        if common != str(self.repo_root):
            raise SecurityError(f"Path escapes confined repo root: {rel_path!r}")
        if _matches_deny_list(str(cand)):
            raise SecurityError(f"Path blocked by Prism security gate: {rel_path!r}")
        return cand

    def _record_path(self, rel: str) -> None:
        norm = rel.replace("\\", "/")
        while norm.startswith("./") or norm.startswith("/"):
            norm = norm[2:] if norm.startswith("./") else norm[1:]
        if norm == ".":
            norm = ""
        if norm and norm not in self.cited_paths:
            self.cited_paths.append(norm)

    def tool_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "list_files",
                "description": "List non-denied files under the read-only repo root.",
                "parameters": {"type": "object", "properties": {"subdir": {"type": "string"}}},
            },
            {
                "name": "prism_skeleton",
                "description": "Build a compact Prism skeleton map of one or more repo files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "paths": {"type": "array", "items": {"type": "string"}},
                        "task": {"type": "string"},
                        "max_tokens": {"type": "integer"},
                    },
                    "required": ["paths"],
                },
            },
            {
                "name": "prism_hydrate",
                "description": "Hydrate exact verbatim source lines or event_ids from a repo file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "lines": {"type": "array", "items": {"type": "string"}},
                        "event_ids": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "prism_ac_check",
                "description": "Check and compile a Prism .ac file, returning domains, laws, records, formulas, and release series.",
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            },
            {
                "name": "prism_ac_assess",
                "description": "Evaluate a Prism .ac file on one JSON input using AC 0.20 verified vs predicted vs unknown support.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}, "inputs": {"type": "object"}},
                    "required": ["path", "inputs"],
                },
            },
            {
                "name": "prism_ac_probe",
                "description": "Synthesize minimal unobserved inputs in empty space around verified .ac examples, optionally finding distinguishing witnesses against a prior law prefix.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "prior_laws": {"type": "integer"},
                        "limit": {"type": "integer"},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "prism_ac_audit",
                "description": "One-shot AC 0.20 audit returning compiled symbolic formulas, MDL compression ratio/posture, and diversified empty-space poles, knees, sign-flips, and distinguishing witnesses.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "prior_laws": {"type": "integer"},
                        "limit": {"type": "integer"},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "prism_ac_continue",
                "description": "Run AC 0.20 continuation analysis (continue_from) from a base law index, returning preserved/changed/added decisions and falsifying witnesses.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}, "base": {"type": "integer"}},
                    "required": ["path"],
                },
            },
            {
                "name": "prism_ac_learn",
                "description": "Run AC 0.20 counterexample-guided learn() from evidence [{inputs, expected}] to propose reviewable recovered_* laws.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "base": {"type": "integer"},
                        "evidence": {"type": "array", "items": {"type": "object"}},
                    },
                    "required": ["path", "evidence"],
                },
            },
            {
                "name": "prism_ac_diff",
                "description": "Semantic diff between two .ac releases (workspace paths or inline candidate source, e.g. from prism_ac_learn): formula changes, MDL node delta, Q/Z/B conservation law loss/gain, broken prior expectations, and distinguishing empty-space witnesses.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "old_path": {"type": "string"},
                        "old_source": {"type": "string"},
                        "new_path": {"type": "string"},
                        "new_source": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                },
            },
            {
                "name": "prism_glue",
                "description": "Plan local distinguishing questions from a finite Glue request. "
                               "Returns a minimal batch, an adaptive next question and scope. "
                               "Consult can dispatch to host-provided callbacks. Verify evidence separately.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["plan", "refine", "memory", "experience", "adapt", "bridge", "recursive", "align", "corroborate", "step", "traps", "scaffold"]
                                   + (["consult"] if self._glue_seat is not None else [])},
                        "request": {"type": "object",
                            "description": "family, revision, authority. Default plan uses questions "
                                           "[{id,prompt,answers}], optional evidence and suggestions. "
                                           "Refine uses token pairs with optional case, alphabet and "
                                           "evidence [{scope,source,left,right,changed}]. Memory uses "
                                           "alphabet, depth and evidence [{scope,source,word,answer}]. "
                                           "Experience profiles a complete memory request. Adapt accepts "
                                           "target and optional families, cases and budget. "
                                           "Corroborate takes family, revision, question, history, faults, optional exclusive and evidence. "
                                           "Align takes a panel and either mode markers with markers or mode coverage with authority. "
                                           "Recursive takes family, revision, events and Boolean leaves. "
                                           "Bridge takes goals by candidate, source-specific questions and evidence. "
                                           "Step runs any Glue method behind the unified Height-2 RESOLVED/ASK/ESCALATE envelope. "
                                           "Traps builds an AC -> Requirements Trap Registry lighting up every jump branch. "
                                           "Consult asks an attached seat for advisory replies only. "
                                           "An open ask seat takes family, revision, authority, id and prompt."},
                    },
                    "required": ["request"],
                },
            },
            {
                "name": "prism_ac_codegen",
                "description": "Synthesize standalone exact-rational code (python, julia, javascript, c, fortran, or rust) plus runtime conservation invariant checks from a compiled .ac file inside the confined workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "language": {"type": "string", "enum": ["python", "julia", "javascript", "c", "fortran", "rust"]},
                        "with_tests": {"type": "boolean"},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "prism_defects",
                "description": "Run zero-dependency Python AST security & boundary defect scans on specified repo paths.",
                "parameters": {
                    "type": "object",
                    "properties": {"paths": {"type": "array", "items": {"type": "string"}}},
                    "required": ["paths"],
                },
            },
            {
                "name": "write_artifact",
                "description": "Write a bounded verdict/report file into /workspace/out (never modifies /workspace/repo).",
                "parameters": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["name", "content"],
                },
            },
        ]

    def execute(self, name: str, args: Mapping[str, Any]) -> dict[str, Any]:
        try:
            if not isinstance(args, Mapping):
                raise TypeError(f"Tool arguments must be a JSON object, got {type(args).__name__}")
            if name == "list_files":
                sub = str(args.get("subdir") or ".").strip() or "."
                base = self._confine_repo(sub)
                found: list[str] = []
                for dp, dns, fns in os.walk(base):
                    dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
                    for fn in sorted(fns):
                        fp = Path(dp) / fn
                        if fp.is_symlink() or _matches_deny_list(str(fp)):
                            continue
                        found.append(fp.relative_to(self.repo_root).as_posix())
                        if len(found) >= 120:
                            break
                    if len(found) >= 120:
                        break
                return {"ok": True, "files": found}

            if name == "prism_skeleton":
                raw_paths = args.get("paths") or []
                task = str(args.get("task") or "")
                max_tok = max(300, min(4000, int(args.get("max_tokens") or 2000)))
                all_evs = []
                sources: dict[str, str] = {}
                for rp in raw_paths[:16]:
                    fp = self._confine_repo(str(rp))
                    txt, _, err = safe_read_regular_file(fp, strict_utf8=False, follow_symlink=False)
                    if txt is None or err:
                        continue
                    rel = fp.relative_to(self.repo_root).as_posix()
                    self._record_path(rel)
                    sources[rel] = txt
                    all_evs.extend(extract_skeleton(txt, rel))
                comp = compress_skeleton(all_evs, task=task)
                rendered = render_skeleton(comp, sources)
                if len(rendered) > max_tok * 4:
                    rendered = rendered[: max_tok * 4] + "\n... [truncated]"
                return {"ok": True, "skeleton": rendered, "event_count": len(all_evs)}

            if name == "prism_hydrate":
                rp = str(args.get("path") or "")
                fp = self._confine_repo(rp)
                txt, _, err = safe_read_regular_file(fp, strict_utf8=False, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or f"Cannot read {rp}"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                lines_arg = args.get("lines") or []
                if lines_arg:
                    src_lines = txt.splitlines()
                    chunks: list[dict[str, Any]] = []
                    for spec in lines_arg[:8]:
                        parts = str(spec).split("-", 1)
                        s_ln = max(1, int(parts[0]))
                        e_ln = min(len(src_lines), int(parts[1]) if len(parts) == 2 else s_ln)
                        chunks.append({"range": f"{s_ln}-{e_ln}", "source": "\n".join(src_lines[s_ln - 1 : e_ln])})
                    return {"ok": True, "path": rel, "spans": chunks}
                evs = extract_skeleton(txt, rel)
                eids = [str(e) for e in (args.get("event_ids") or [])]
                hyd = hydrate_spans(evs, {rel: txt}, eids)
                return {"ok": True, "path": rel, "spans": [{"event_id": h.event_id, "source": h.source} for h in hyd]}

            if name == "prism_ac_check":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                domain, laws = prism_ac.parse(txt)
                _, combined = prism_ac.combine(laws)
                prog = prism_ac.compile_release(laws)
                formulas = {k: prism_ac.formula(r) for k, r in prog["outputs"].items()}
                ser = prism_ac.series(txt)
                return {
                    "ok": True,
                    "path": rel,
                    "domain": domain,
                    "laws": [l.name for l in laws],
                    "records": len(combined),
                    "outputs": sorted(prog["outputs"].keys()),
                    "formulas": formulas,
                    "series_count": len(ser.get("versions") or []),
                }

            if name == "prism_ac_assess":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                raw_inputs = args.get("inputs")
                if not isinstance(raw_inputs, Mapping):
                    return {"ok": False, "error": "inputs must be a JSON object"}
                try:
                    decoded_inputs = _decode_ac_json_value(raw_inputs)
                except (ValueError, ZeroDivisionError) as exc:
                    return {"ok": False, "error": f"invalid AC input scalar: {exc}"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                _, laws = prism_ac.parse(txt)
                prog = prism_ac.compile_release(laws)
                try:
                    rep = prism_ac.assess(prog, dict(decoded_inputs), laws)
                except ValueError as exc:
                    return {"ok": False, "contradiction": True, "error": str(exc)}
                return {"ok": True, "assessment": json.loads(json.dumps(rep, default=prism_ac.serial))}

            if name == "prism_ac_probe":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                dom, laws = prism_ac.parse(txt)
                prog = prism_ac.compile_release(laws)
                prior = None
                prior_n = args.get("prior_laws")
                if prior_n is not None:
                    n = int(prior_n)
                    if not 1 <= n < len(laws):
                        return {"ok": False, "error": f"prior_laws must satisfy 1 <= n < {len(laws)}"}
                    prior = prism_ac.compile_release(laws[:n])
                lim = max(1, min(32, int(args.get("limit") or 6)))
                probes = prism_ac.probe_empty_space(prog, laws, prior=prior, limit=lim)
                return {
                    "ok": True,
                    "path": rel,
                    "domain": dom,
                    "laws": len(laws),
                    "probes": json.loads(json.dumps(probes, default=prism_ac.serial)),
                }

            if name == "prism_ac_audit":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                dom, laws = prism_ac.parse(txt)
                prog = prism_ac.compile_release(laws)
                comp = prism_ac.rule_compression(prog, laws)
                prior = None
                prior_n = args.get("prior_laws")
                if prior_n is not None:
                    n = int(prior_n)
                    if not 1 <= n < len(laws):
                        return {"ok": False, "error": f"prior_laws must satisfy 1 <= n < {len(laws)}"}
                    prior = prism_ac.compile_release(laws[:n])
                lim = max(1, min(32, int(args.get("limit") or 6)))
                probes = prism_ac.probe_empty_space(prog, laws, prior=prior, limit=lim)
                invs = prism_ac.output_invariants(prog, laws)
                formulas = {k: prism_ac.formula(r) for k, r in sorted(prog["outputs"].items())}
                return {
                    "ok": True,
                    "path": rel,
                    "domain": dom,
                    "laws": len(laws),
                    "records": comp["total_records"],
                    "formulas": formulas,
                    "compression": comp,
                    "invariants": invs,
                    "probes": json.loads(json.dumps(probes, default=prism_ac.serial)),
                }

            if name == "prism_ac_continue":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                base_idx = max(1, int(args.get("base") or 1))
                cont = prism_ac.continue_from(txt, base_idx)
                compact = [
                    {
                        "index": v["index"],
                        "law": v["law"],
                        "decisions": json.loads(json.dumps(v["decisions"], default=prism_ac.serial)),
                        "scores": v["scores"],
                    }
                    for v in cont["versions"]
                ]
                return {"ok": True, "path": rel, "domain": cont["domain"], "versions": compact}

            if name == "prism_ac_learn":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    return {"ok": False, "error": err or "Cannot read AC file"}
                ev_list = args.get("evidence")
                if not isinstance(ev_list, list) or not ev_list:
                    return {"ok": False, "error": "evidence must be a non-empty list of {inputs, expected} objects"}
                try:
                    decoded_ev = _decode_ac_json_value(ev_list)
                except (ValueError, ZeroDivisionError) as exc:
                    return {"ok": False, "error": f"invalid AC evidence scalar: {exc}"}
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                base_idx = max(1, int(args.get("base") or 1))
                learned = prism_ac.learn(txt, decoded_ev, base_idx)
                return {
                    "ok": True,
                    "path": rel,
                    "domain": learned["domain"],
                    "proposals": learned["proposals"],
                    "recovered": learned["recovered"],
                    "proposed_source": learned["source"],
                    "trace": learned["trace"],
                }

            if name == "prism_ac_diff":
                def _load_side(side: str) -> tuple[str, str | None]:
                    p_val = args.get(f"{side}_path")
                    s_val = args.get(f"{side}_source")
                    if p_val is not None and s_val is not None:
                        raise ValueError(f"Specify either {side}_path or {side}_source, not both.")
                    if p_val is not None:
                        fp_s = self._confine_repo(str(p_val))
                        txt_s, _, err_s = safe_read_regular_file(fp_s, strict_utf8=True, follow_symlink=False)
                        if txt_s is None or err_s:
                            raise ValueError(err_s or f"Cannot read {side} AC file")
                        rel_s = fp_s.relative_to(self.repo_root).as_posix()
                        self._record_path(rel_s)
                        return txt_s, rel_s
                    if isinstance(s_val, str) and s_val.strip():
                        if len(s_val.encode("utf-8")) > 256_000:
                            raise ValueError(f"{side}_source exceeds 256 KB cap.")
                        return s_val, None
                    raise ValueError(f"Missing {side}_path or non-empty {side}_source.")

                old_txt, old_rel = _load_side("old")
                new_txt, new_rel = _load_side("new")
                old_dom, old_laws = prism_ac.parse(old_txt)
                new_dom, new_laws = prism_ac.parse(new_txt)
                old_prog = prism_ac.compile_release(old_laws)
                new_prog = prism_ac.compile_release(new_laws)
                lim = max(1, min(32, int(args.get("limit") or 6)))
                rep = prism_ac.diff_releases(old_prog, old_laws, new_prog, new_laws, limit=lim)
                payload: dict[str, Any] = {
                    "ok": True,
                    "old_domain": old_dom,
                    "new_domain": new_dom,
                    **json.loads(json.dumps(rep, default=prism_ac.serial)),
                }
                if old_rel is not None:
                    payload["old_path"] = old_rel
                if new_rel is not None:
                    payload["new_path"] = new_rel
                return payload

            if name == "prism_glue":
                from prism.glue import adapt, align, bridge, corroborate, experience, memory, plan, recursive, refine, scaffold, step, traps
                action = args.get("action", "plan")
                if action == "consult":
                    if self._glue_seat is None:
                        raise ValueError("no Glue seat attached")
                    return {"ok": True, "advice": self._glue_seat.consult(args["request"])}
                if action == "step":
                    return {"ok": True, "step": step(args["request"])}
                if action == "traps":
                    return {"ok": True, "traps": traps(args["request"])}
                if action == "scaffold":
                    return {"ok": True, "scaffold": scaffold(args["request"])}
                if action == "corroborate":
                    return {"ok": True, "corroboration": corroborate(args["request"])}
                if action == "align":
                    return {"ok": True, "alignment": align(args["request"])}
                if action == "recursive":
                    return {"ok": True, "recursive": recursive(args["request"])}
                if action == "bridge":
                    return {"ok": True, "bridge": bridge(args["request"])}
                if action == "adapt":
                    return {"ok": True, "adaptation": adapt(args["request"])}
                if action == "experience":
                    return {"ok": True, "experience": experience(args["request"])}
                if action == "memory":
                    return {"ok": True, "memory": memory(args["request"])}
                if action == "refine":
                    return {"ok": True, "refinement": refine(args["request"])}
                if action != "plan":
                    raise ValueError("unknown Glue action")
                return {"ok": True, "plan": plan(args["request"])}

            if name == "prism_ac_codegen":
                fp = self._confine_repo(str(args.get("path") or ""))
                txt, _, err = safe_read_regular_file(fp, strict_utf8=True, follow_symlink=False)
                if txt is None or err:
                    raise ValueError(err or "Cannot read AC file")
                rel = fp.relative_to(self.repo_root).as_posix()
                self._record_path(rel)
                lang = str(args.get("language") or "python").strip().lower()
                raw_wt = args.get("with_tests", False)
                if isinstance(raw_wt, bool):
                    with_tests = raw_wt
                elif isinstance(raw_wt, str) and raw_wt.strip().lower() in ("true", "false"):
                    with_tests = raw_wt.strip().lower() == "true"
                else:
                    raise ValueError(f"with_tests must be a boolean, got {raw_wt!r}")
                dom, laws = prism_ac.parse(txt)
                prog = prism_ac.compile_release(laws)
                invs = prism_ac.output_invariants(prog, laws)
                probes = prism_ac.probe_empty_space(prog, laws, limit=12) if with_tests else None
                code = prism_ac.emit_code(
                    prog,
                    dom,
                    language=lang,
                    invariants=invs,
                    with_tests=with_tests,
                    laws=laws if with_tests else None,
                    probes=probes,
                )
                if len(code.encode("utf-8")) > 256_000:
                    cmt = "//" if lang in ("c", "javascript", "rust") else ("!" if lang == "fortran" else "#")
                    code = code[:250_000] + f"\n{cmt} [truncated at 256 KB cap]\n"
                return {
                    "ok": True,
                    "path": rel,
                    "domain": dom,
                    "language": lang,
                    "outputs": len(prog.get("outputs") or {}),
                    "invariants": len(invs),
                    "code": code,
                }

            if name == "prism_defects":
                srcs: dict[str, str] = {}
                for rp in (args.get("paths") or [])[:16]:
                    fp = self._confine_repo(str(rp))
                    txt, _, err = safe_read_regular_file(fp, strict_utf8=False, follow_symlink=False)
                    if txt is not None and not err:
                        rel = fp.relative_to(self.repo_root).as_posix()
                        self._record_path(rel)
                        srcs[rel] = txt
                hits = scan_python_defects(srcs, max_findings=20)
                bhits = scan_boundary_defects(srcs, max_findings=20)
                return {"ok": True, "findings": hits, "boundary_findings": bhits}

            if name == "write_artifact":
                raw_name = str(args.get("name") or "").strip()
                if (
                    not raw_name
                    or "/" in raw_name
                    or "\\" in raw_name
                    or ":" in raw_name
                    or "\x00" in raw_name
                    or ".." in raw_name
                    or raw_name.startswith(".")
                ):
                    raise SecurityError(f"Unsafe output artifact name: {raw_name!r}")
                content = str(args.get("content") or "")
                if len(content.encode("utf-8")) > 256_000:
                    raise ValueError("Output artifact exceeds 256 KB cap.")
                dest = self.out_dir / raw_name
                fd, tmp_name = tempfile.mkstemp(dir=str(self.out_dir), prefix=".tmp_", suffix=".out")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                        fh.write(content)
                    os.replace(tmp_name, dest)
                except Exception:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
                return {"ok": True, "written": raw_name, "bytes": dest.stat().st_size}

            return {"ok": False, "error": f"Unknown tool: {name!r}"}
        except (SecurityError, ValueError, TypeError, KeyError, OSError, ArithmeticError, RecursionError) as exc:
            return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Provider-Normalized Tool-Calling Agent Loop & Verdict Extraction
# ---------------------------------------------------------------------------


_LINE_LEAD = r"^\s*(?:(?:[-*]|\d+[.)])\s*)?(?:\*{1,2}|`)?"
_MOTION_VALS = (
    r"CODE_BURN_DOWN|AC_EXPANDING|AC_GOALPOST_SHIFT|CO_EVOLVING|CODE_CHURN_NO_BURN|CODE_PRE_AC|UNVERIFIED"
)
_GOALPOST_VALS = r"INTACT|DRIFT|UNVERIFIED"
_VERDICT_VALS = r"HOLDS|FAULT|UNVERIFIED"


_MD_OPT = r"(?:\*{1,2}|`)?"
_TPL_PLAIN_TAIL_RX = re.compile(r"^(?:\s*\))?[\s.,;:\u2014\u2013-]*$")
_TPL_UPPER_TAIL_RX = re.compile(r"^(?:\s*\))?(?:\s*[\(\[\u2014\u2013.,;:].*)?$")


def _build_field_rx(field_name: str, values_pat: str) -> re.Pattern[str]:
    return re.compile(
        _LINE_LEAD
        + field_name
        + _MD_OPT
        + r"\s*(?:[:=]"
        + _MD_OPT
        + r"\s*"
        + _MD_OPT
        + r"("
        + values_pat
        + r")\b"
        + _MD_OPT
        + r"(?!\s*[|/]\s*"
        + _MD_OPT
        + r"(?!\1\b)(?:"
        + values_pat
        + r")\b"
        + _MD_OPT
        + r"(?:\s*[|/]\s*"
        + _MD_OPT
        + r"(?:"
        + values_pat
        + r")\b"
        + _MD_OPT
        + r")*(?:\s*\))?[\s.,;:\u2014\u2013-]*$)|\(\s*"
        + _MD_OPT
        + r"("
        + values_pat
        + r")"
        + _MD_OPT
        + r"\s*\))",
        re.IGNORECASE | re.MULTILINE,
    )


def _build_template_echo_rx(field_name: str, values_pat: str) -> re.Pattern[str]:
    return re.compile(
        _LINE_LEAD
        + field_name
        + _MD_OPT
        + r"\s*[:=(]"
        + _MD_OPT
        + r"\s*"
        + _MD_OPT
        + r"(?P<v1>"
        + values_pat
        + r")\b"
        + _MD_OPT
        + r"\s*[|/]\s*"
        + _MD_OPT
        + r"(?P<v2>"
        + values_pat
        + r")\b"
        + _MD_OPT
        + r"(?:\s*[|/]\s*"
        + _MD_OPT
        + r"(?:"
        + values_pat
        + r")\b"
        + _MD_OPT
        + r")*(?P<tail>.*)$",
        re.IGNORECASE,
    )


_STRUCTURED_FIELD_NAMES = r"(?:motion|goalpost_integrity|verdict|next_distinguishing_case)"
_STRUCTURED_LINE_START_RX = re.compile(
    _LINE_LEAD + _STRUCTURED_FIELD_NAMES + r"(?:\*{1,2}|`)?\s*[:=(]",
    re.IGNORECASE,
)
_PIPE_FIELD_SPLIT_AT_RX = re.compile(
    r"\s*\|\s*(?=(?:\*{1,2}|`)?" + _STRUCTURED_FIELD_NAMES + r"(?:\*{1,2}|`)?\s*[:=(])",
    re.IGNORECASE,
)
_TEMPLATE_ECHO_SPEC_RXS: tuple[re.Pattern[str], ...] = (
    _build_template_echo_rx("motion", _MOTION_VALS),
    _build_template_echo_rx("goalpost_integrity", _GOALPOST_VALS),
    _build_template_echo_rx("verdict", _VERDICT_VALS),
)
_TEMPLATE_ECHO_SEG_RX = re.compile(
    _LINE_LEAD
    + "(?:"
    + "|".join(
        rf"(?:{fname}{_MD_OPT}\s*[:=(]{_MD_OPT}\s*{_MD_OPT}(?:{vals})\b{_MD_OPT}\s*[|/]\s*{_MD_OPT}(?:{vals})\b{_MD_OPT}(?:\s*[|/]\s*{_MD_OPT}(?:{vals})\b{_MD_OPT})*(?:\s*\))?[\s.,;:\u2014\u2013-]*$)"
        for fname, vals in (
            ("motion", _MOTION_VALS),
            ("goalpost_integrity", _GOALPOST_VALS),
            ("verdict", _VERDICT_VALS),
        )
    )
    + ")",
    re.IGNORECASE,
)


def _is_template_echo_segment(seg: str) -> bool:
    """Return True only when `seg` is a genuine `<field>: <ENUM1>|<ENUM2>` template echo (never prose notes)."""
    for rx in _TEMPLATE_ECHO_SPEC_RXS:
        m = rx.match(seg)
        if m is None:
            continue
        v1 = m.group("v1")
        v2 = m.group("v2")
        if v1.upper() == v2.upper():
            return False
        tail = m.group("tail")
        if _TPL_PLAIN_TAIL_RX.match(tail):
            return True
        if v2.isupper() and _TPL_UPPER_TAIL_RX.match(tail):
            return True
        return False
    return False
_FENCE_OPEN_RX = re.compile(r"^\s*(`{3,}|~{3,})")
_MOTION_RX = _build_field_rx("motion", _MOTION_VALS)
_GOALPOST_RX = _build_field_rx("goalpost_integrity", _GOALPOST_VALS)
_VERDICT_RX = _build_field_rx("verdict", _VERDICT_VALS)
_NEXT_CASE_RX = re.compile(
    _LINE_LEAD
    + r"next_distinguishing_case(?:\*{1,2}|`)?\s*(?:[:=](?:\*{1,2}|`)?\s*([^\n]+)|\(\s*([^\n]+?)\s*\)\.?\s*$)",
    re.IGNORECASE | re.MULTILINE,
)


def _match_val(m: re.Match[str] | None) -> str:
    if m is None:
        return ""
    return (m.group(1) if m.group(1) is not None else (m.group(2) or "")).strip()


def _split_unquoted_field_pipes(line: str) -> list[str]:
    """Split a structured verdict line on `| <field>:` outside backticks and quoted spans."""
    parts: list[str] = []
    start = 0
    in_quote: str | None = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_quote is not None:
            if ch == "\\" and in_quote in ("'", '"') and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("`", '"'):
            in_quote = ch
            i += 1
            continue
        if ch == "'" and (i == 0 or not line[i - 1].isalnum()):
            in_quote = "'"
            i += 1
            continue
        if ch == "|":
            m = _PIPE_FIELD_SPLIT_AT_RX.match(line, i)
            if m is not None:
                parts.append(line[start:i].rstrip())
                start = m.end()
                i = start
                continue
        i += 1
    parts.append(line[start:].strip())
    return parts


def parse_agent_verdict(text: str, *, cited_paths: Sequence[str] = ()) -> dict[str, Any]:
    """Parse structured Helix/Double-Helix verdict fields from an agent's final reply.

    Supports both one-field-per-line and pipe-separated single-line headers
    (e.g. ``- motion: CO_EVOLVING | goalpost_integrity: INTACT | verdict: FAULT``)
    while ignoring Markdown fenced code blocks, preserving quoted/backticked pipes inside
    ``next_distinguishing_case``, rejecting template echoes (``HOLDS|FAULT``, ``INTACT|DRIFT``),
    and failing closed on conflicts (``FAULT`` beats ``HOLDS``; ``DRIFT``/``UNVERIFIED`` beat ``INTACT``).
    """
    src = text or ""
    motions: list[str] = []
    goalposts: list[str] = []
    verdicts: list[str] = []
    next_cases: list[str] = []

    fence_char = ""
    fence_len = 0
    for line in src.splitlines():
        if fence_char:
            stripped = line.strip()
            if stripped and set(stripped) == {fence_char} and len(stripped) >= fence_len:
                fence_char = ""
                fence_len = 0
            continue
        m_fence = _FENCE_OPEN_RX.match(line)
        if m_fence is not None:
            tok = m_fence.group(1)
            # Backtick info strings cannot contain backticks (CommonMark)
            if tok[0] != "`" or "`" not in line[m_fence.end() :]:
                fence_char = tok[0]
                fence_len = len(tok)
                continue
        if not _STRUCTURED_LINE_START_RX.match(line):
            continue
        segs = _split_unquoted_field_pipes(line)
        if any(_is_template_echo_segment(seg) for seg in segs):
            continue
        for seg in segs:
            val = _match_val(_MOTION_RX.match(seg))
            if val:
                motions.append(val.upper())
                continue
            val = _match_val(_GOALPOST_RX.match(seg))
            if val:
                goalposts.append(val.upper())
                continue
            val = _match_val(_VERDICT_RX.match(seg))
            if val:
                verdicts.append(val.upper())
                continue
            val = _match_val(_NEXT_CASE_RX.match(seg))
            if val:
                next_cases.append(val)

    if "AC_GOALPOST_SHIFT" in motions:
        mot = "AC_GOALPOST_SHIFT"
    elif motions:
        mot = motions[-1]
    else:
        mot = "UNSPECIFIED"

    if "DRIFT" in goalposts:
        gp = "DRIFT"
    elif "UNVERIFIED" in goalposts:
        gp = "UNVERIFIED"
    elif goalposts:
        gp = goalposts[-1]
    else:
        gp = "UNSPECIFIED"

    if "FAULT" in verdicts:
        verd = "FAULT"
    elif "UNVERIFIED" in verdicts:
        verd = "UNVERIFIED"
    elif verdicts:
        verd = verdicts[-1]
    else:
        verd = "UNSPECIFIED"

    nc = next_cases[-1] if next_cases else ""
    return {
        "motion": mot,
        "goalpost_integrity": gp,
        "verdict": verd,
        "next_distinguishing_case": nc[:200] if nc else "",
        "cited_paths": list(cited_paths),
        "raw_excerpt": src.strip()[:1200],
    }


def _provider_request_and_parse(
    transport: Any,
    *,
    provider: str,
    model: str,
    dummy_key: str,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tool_specs: Sequence[Mapping[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Send one normalized turn through the SPL secret-proxy transport and return `(text, tool_calls)`."""
    if provider == "anthropic":
        headers = {"x-api-key": dummy_key, "anthropic-version": "2023-06-01"}
        tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
            for t in tool_specs
        ]
        body = {
            "model": model,
            "max_tokens": 1024,
            "system": system_prompt,
            "tools": tools,
            "messages": messages,
        }
        resp = transport.send("anthropic", "/v1/messages", headers, body)
        if resp.get("status", 500) >= 400 or not isinstance(resp.get("body"), dict):
            raise RuntimeError(f"Anthropic proxy error ({resp.get('status')}): {resp.get('error')}")
        blocks = resp["body"].get("content") or []
        texts: list[str] = []
        calls: list[dict[str, Any]] = []
        for blk in blocks:
            if isinstance(blk, dict) and blk.get("type") == "text":
                texts.append(str(blk.get("text") or ""))
            elif isinstance(blk, dict) and blk.get("type") == "tool_use":
                calls.append({"id": str(blk.get("id") or ""), "name": str(blk.get("name") or ""), "args": blk.get("input") or {}})
        return "\n".join(texts).strip(), calls

    if provider == "openai":
        headers = {"Authorization": f"Bearer {dummy_key}"}
        tools = [
            {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tool_specs
        ]
        oai_msgs = [{"role": "system", "content": system_prompt}, *messages]
        body = {"model": model, "messages": oai_msgs, "tools": tools}
        resp = transport.send("openai", "/v1/chat/completions", headers, body)
        if resp.get("status", 500) >= 400 or not isinstance(resp.get("body"), dict):
            raise RuntimeError(f"OpenAI proxy error ({resp.get('status')}): {resp.get('error')}")
        choices = resp["body"].get("choices") or []
        msg = choices[0].get("message") if choices else {}
        text = str(msg.get("content") or "").strip()
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_a = fn.get("arguments") or "{}"
            parsed_a = json.loads(raw_a) if isinstance(raw_a, str) else (raw_a or {})
            calls.append({"id": str(tc.get("id") or ""), "name": str(fn.get("name") or ""), "args": parsed_a})
        return text, calls

    if provider == "gemini":
        headers = {"x-goog-api-key": dummy_key}
        slug = _GEMINI_MODEL_ALIASES.get(model.strip().lower(), model.strip())
        if not _MODEL_SLUG_RE.fullmatch(slug):
            raise SecurityError(f"Unsafe Gemini model slug: {model!r}")
        path = f"/v1beta/models/{slug}:generateContent"
        contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": str(m["content"])}]} for m in messages]
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "tools": [
                {
                    "functionDeclarations": [
                        {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
                        for t in tool_specs
                    ]
                }
            ],
        }
        resp = transport.send("gemini", path, headers, body)
        if resp.get("status", 500) >= 400 or not isinstance(resp.get("body"), dict):
            raise RuntimeError(f"Gemini proxy error ({resp.get('status')}): {resp.get('error')}")
        cands = resp["body"].get("candidates") or []
        parts = (cands[0].get("content") or {}).get("parts") or [] if cands else []
        texts = [str(p.get("text") or "") for p in parts if isinstance(p, dict) and "text" in p]
        calls = [
            {"id": f"g-{i}", "name": str(p["functionCall"]["name"]), "args": p["functionCall"].get("args") or {}}
            for i, p in enumerate(parts)
            if isinstance(p, dict) and isinstance(p.get("functionCall"), dict)
        ]
        return "\n".join(texts).strip(), calls

    raise ValueError(f"Unsupported provider: {provider!r}")


def run_spl_agent_loop(
    *,
    provider: str,
    model: str,
    dummy_key: str,
    brief: str,
    repo_root: str | Path,
    out_dir: str | Path,
    transport: Any,
    max_turns: int = 6,
    max_tool_calls: int = 24,
    slot_id: str = "S0",
    check_guest_env: bool = True,
    glue_seat: Any = None,
) -> dict[str, Any]:
    """Run a bounded, zero-dep tool-calling Prism agent strictly inside an SPL guest."""
    if check_guest_env:
        assert_zero_real_keys_in_env()
    if not isinstance(dummy_key, str) or not dummy_key.startswith(DUMMY_KEY_PREFIX):
        raise SecurityError(f"SPL agent requires a revocable {DUMMY_KEY_PREFIX}* capability token.")
    if _contains_real_key_pattern(dummy_key):
        raise SecurityError("Real API key pattern smuggled inside SPL dummy capability token.")

    toolbox = SPLGuestToolbox(repo_root, out_dir, glue_seat=glue_seat)
    system_prompt = (
        f"SPL IN-VM PRISM AGENT ({slot_id}). You are running inside an airgapped SPL microVM (-nic none). "
        "Use prism_glue for finite distinguishing questions when competing policies are supplied. "
        "Use prism_skeleton, prism_hydrate, prism_ac_check, prism_ac_assess, prism_ac_audit, prism_ac_diff, and "
        "prism_defects to ground every claim in file:line & law names. End with <=10 lines, each field on its own line: "
        "motion: ..., goalpost_integrity: INTACT|DRIFT, next_distinguishing_case: ..., verdict: HOLDS|FAULT."
    )
    if glue_seat is not None:
        system_prompt += " You may consult the attached Glue seat. Peer replies are advisory only."
    messages: list[dict[str, Any]] = [{"role": "user", "content": brief}]
    tool_trace: list[dict[str, Any]] = []
    final_text = ""
    completed = False
    exhausted_reason: str | None = None
    turns_executed = 0

    for turn in range(1, max(1, max_turns) + 1):
        turns_executed = turn
        text, calls = _provider_request_and_parse(
            transport,
            provider=provider,
            model=model,
            dummy_key=dummy_key,
            system_prompt=system_prompt,
            messages=messages,
            tool_specs=toolbox.tool_specs(),
        )
        if not calls:
            final_text = text
            completed = True
            break
        # Intermediate turn with pending tool calls: never let pre-tool chatter stand as a final verdict
        final_text = ""
        remaining_calls = max(0, max_tool_calls - len(tool_trace))
        if remaining_calls <= 0:
            exhausted_reason = "max_tool_calls"
            break
        truncated_calls = len(calls) > remaining_calls
        if truncated_calls:
            calls = calls[:remaining_calls]

        if provider == "anthropic":
            assistant_blocks: list[dict[str, Any]] = []
            if text:
                assistant_blocks.append({"type": "text", "text": text})
            result_blocks: list[dict[str, Any]] = []
            for tc in calls:
                assistant_blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["args"]})
                out = toolbox.execute(tc["name"], tc["args"])
                tool_trace.append({"turn": turn, "tool": tc["name"], "ok": bool(out.get("ok"))})
                result_blocks.append({"type": "tool_result", "tool_use_id": tc["id"], "content": json.dumps(out)[:12_000]})
            messages.append({"role": "assistant", "content": assistant_blocks})
            messages.append({"role": "user", "content": result_blocks})
        elif provider == "openai":
            messages.append(
                {
                    "role": "assistant",
                    "content": text or None,
                    "tool_calls": [
                        {"id": tc["id"], "type": "function", "function": {"name": tc["name"], "arguments": json.dumps(tc["args"])}}
                        for tc in calls
                    ],
                }
            )
            for tc in calls:
                out = toolbox.execute(tc["name"], tc["args"])
                tool_trace.append({"turn": turn, "tool": tc["name"], "ok": bool(out.get("ok"))})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out)[:12_000]})
        else:
            summaries: list[str] = []
            for tc in calls:
                out = toolbox.execute(tc["name"], tc["args"])
                tool_trace.append({"turn": turn, "tool": tc["name"], "ok": bool(out.get("ok"))})
                summaries.append(f"TOOL {tc['name']}: {json.dumps(out)[:8000]}")
            messages.append({"role": "assistant", "content": text or "(tool_call)"})
            messages.append({"role": "user", "content": "\n".join(summaries)})

        if truncated_calls:
            exhausted_reason = "max_tool_calls"
            break

    if not completed:
        final_text = ""
        if exhausted_reason is None:
            exhausted_reason = "max_turns"

    verdict = parse_agent_verdict(final_text, cited_paths=toolbox.cited_paths)
    # Fail closed: require loop completion, explicit HOLDS, explicitly verified INTACT goalpost integrity,
    # and no AC_GOALPOST_SHIFT motion.
    verdict_ok = (
        completed
        and (verdict["verdict"] == "HOLDS")
        and (verdict["goalpost_integrity"] == "INTACT")
        and (verdict["motion"] != "AC_GOALPOST_SHIFT")
    )
    report: dict[str, Any] = {
        "ok": verdict_ok,
        "slot_id": slot_id,
        "provider": provider,
        "model": model,
        "turns": turns_executed,
        "tool_calls": len(tool_trace),
        "tool_trace": tool_trace,
        "cited_paths": toolbox.cited_paths,
        "verdict": verdict,
    }
    if exhausted_reason is not None:
        report["exhausted"] = exhausted_reason
    artifact_res = toolbox.execute(
        "write_artifact",
        {"name": f"{slot_id}_verdict.json", "content": json.dumps(report, indent=2) + "\n"},
    )
    if not artifact_res.get("ok"):
        report["ok"] = False
        report["artifact_error"] = str(artifact_res.get("error") or "write_artifact failed")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m prism.spl_agent", description="Zero-dep in-VM Prism SPL Agent Harness.")
    parser.add_argument("--provider", choices=("anthropic", "openai", "gemini"), required=True)
    parser.add_argument("--model", required=True, help="Target model identifier.")
    parser.add_argument("--slot-id", default="S0", help="Helix slot ID (e.g. A0, B0, A1, B1).")
    parser.add_argument("--repo", default="/workspace/repo", help="Confined read-only repo root.")
    parser.add_argument("--out", default="/workspace/out", help="Confined output directory.")
    parser.add_argument("--brief-file", required=True, help="Path to the agent task brief.")
    parser.add_argument("--proxy-dev", default=None, help="Guest virtio-serial device or Unix socket path (e.g. /dev/vport0p1).")
    parser.add_argument("--proxy-url", default=None, help="Direct host loopback spl_secret_proxy URL.")
    parser.add_argument("--dummy-key-env", default="SPL_UNIT_DUMMY_KEY", help="Env var holding the revocable SPL dummy token.")
    parser.add_argument("--max-turns", type=int, default=6)
    parser.add_argument("--max-tool-calls", type=int, default=24)
    parser.add_argument("--compact-json", action="store_true", help="Emit single-line JSON verdict marker for SPL stdout parsing.")
    args = parser.parse_args(argv)
    try:
        assert_zero_real_keys_in_env()
        dummy_key = os.environ.get(args.dummy_key_env, "").strip()
        if not dummy_key:
            raise SecurityError(f"Missing revocable dummy token in env var {args.dummy_key_env!r}.")
        brief_text, _, err = safe_read_regular_file(Path(args.brief_file), strict_utf8=True, follow_symlink=False)
        if brief_text is None:
            raise ValueError(err or f"Cannot read brief file: {args.brief_file}")
        if args.proxy_dev:
            transport: Any = StreamProxyTransport(args.proxy_dev)
        elif args.proxy_url:
            transport = HTTPProxyTransport(args.proxy_url)
        else:
            raise ValueError("Provide either --proxy-dev (virtio-serial/socket) or --proxy-url.")
        rep = run_spl_agent_loop(
            provider=args.provider,
            model=args.model,
            dummy_key=dummy_key,
            brief=brief_text,
            repo_root=args.repo,
            out_dir=args.out,
            transport=transport,
            max_turns=args.max_turns,
            max_tool_calls=args.max_tool_calls,
            slot_id=args.slot_id,
        )
        if args.compact_json:
            print("PRISM_SPL_VERDICT_JSON:" + json.dumps(rep, separators=(",", ":")))
        else:
            print(json.dumps(rep, indent=2))
        return 0 if rep["ok"] else 1
    except (SecurityError, ValueError, OSError, RuntimeError) as exc:
        sys.stderr.write(f"prism.spl_agent error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
