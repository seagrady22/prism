"""Prism Hub — Local Node Broker & Hyper/tmux CLI for Claude + Antigravity Workers.

Architecture (Zero-MCP, Harness-Agnostic, Rust-Portable JSON Protocol):
  - Local HTTP/JSON Node Broker (`127.0.0.1:<port>`, stdlib `ThreadingHTTPServer`,
    zero external deps) holds the Linked Node Graph, pre-compresses each node's files
    via `prism.skeleton` (Multiband + Sidechain Ducking), tracks per-node token
    lifetimes (<= 350k), and maintains ONE clean `user_input` Asks queue.
  - Ephemeral Worker Panes inside Hyper + tmux (`claude` CLI and Antigravity via
    `agy` CLI or `google-antigravity` Python SDK) receive ONLY the minimal
    multiband-compressed Token Skeleton + 1-hop neighbor `found` notes, never a
    bloated chat history.
  - When a worker needs a human decision, it posts an Ask to the broker (or pauses),
    surfacing in Pane 0 (Control Deck); answering injects the user's reply straight
    back into the node (optionally triggering sidechain ducking on stale turns).

Usage:
    python3 -m prism.hub serve --repo /path/to/repo --port 8765
    python3 -m prism.hub hyper --repo /path/to/repo --port 8765
    python3 -m prism.hub add N1 "Fix credit badge" --agent claude --files a.py b.py
    python3 -m prism.hub dispatch N1 [--dry-run]
    python3 -m prism.hub ask N1 "Should zero-net credits read neutral?"
    python3 -m prism.hub answer N1 "Yes, show neutral"
    python3 -m prism.hub status
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism.skeleton import (
    CompressedSkeleton,
    compress_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
    hydrate_spans,
    render_skeleton,
)

__all__ = [
    "NodeSpec",
    "AskItem",
    "AgentAdapter",
    "NodeBroker",
    "DEFAULT_ADAPTERS",
    "VALID_BACKENDS",
    "BACKEND_ENV_VAR",
    "find_rust_broker_binary",
    "resolve_hub_backend",
    "describe_backends",
    "start_broker_process",
    "detect_installed_adapters",
    "build_minimal_node_packet",
    "render_hyper_workspace_script",
    "main",
]

DEFAULT_PORT = 8765
DEFAULT_MAX_TOKENS = 350_000
DEFAULT_BACKEND = "auto"
VALID_BACKENDS = ("auto", "rust", "python")
BACKEND_ENV_VAR = "PRISM_BACKEND"
RUST_BIN_ENV_VAR = "PRISM_HUB_RS_BIN"


def find_rust_broker_binary(repo_root: Path | None = None) -> Path | None:
    """Locate the compiled `prism-hub-rs` binary (env override -> release -> debug -> PATH)."""
    env_bin = os.environ.get(RUST_BIN_ENV_VAR)
    if env_bin:
        cand = Path(env_bin).expanduser()
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()

    search_roots = [Path(__file__).resolve().parents[1]]
    if repo_root is not None:
        resolved_repo = repo_root.resolve()
        if resolved_repo not in search_roots:
            search_roots.append(resolved_repo)

    for root in search_roots:
        for profile in ("release", "debug"):
            cand = root / "hub-rs" / "target" / profile / "prism-hub-rs"
            if cand.is_file() and os.access(cand, os.X_OK):
                return cand.resolve()

    on_path = shutil.which("prism-hub-rs")
    return Path(on_path).resolve() if on_path else None


def resolve_hub_backend(
    backend: str | None = None,
    *,
    repo_root: Path | None = None,
) -> tuple[str, Path | None]:
    """Resolve the active Node Broker backend (`rust` or `python`) and optional Rust binary path.

    Precedence: explicit `backend` argument -> `PRISM_BACKEND` env var -> `"auto"`.
    `"auto"` (the default) prefers `prism-hub-rs` whenever compiled and falls back cleanly to Python.
    """
    choice = (backend or os.environ.get(BACKEND_ENV_VAR) or DEFAULT_BACKEND).strip().lower()
    if choice not in VALID_BACKENDS:
        raise ValueError(f"Unsupported backend {choice!r}; expected one of {', '.join(VALID_BACKENDS)}")
    if choice == "python":
        return "python", None
    rust_bin = find_rust_broker_binary(repo_root)
    if choice == "rust":
        if rust_bin is None:
            raise FileNotFoundError(
                "Rust backend requested (`--backend rust` / `PRISM_BACKEND=rust`) but `prism-hub-rs` "
                "was not found. Build it with:\n"
                "  cargo build --release --manifest-path hub-rs/Cargo.toml"
            )
        return "rust", rust_bin
    # "auto": Rust wins when built, Python acts as automatic fallback
    if rust_bin is not None:
        return "rust", rust_bin
    return "python", None


def describe_backends(repo_root: Path | None = None) -> dict[str, Any]:
    """Inspect both available broker backends, capabilities, and active selection."""
    rust_bin = find_rust_broker_binary(repo_root)
    env_choice = os.environ.get(BACKEND_ENV_VAR, DEFAULT_BACKEND)
    try:
        active_name, _ = resolve_hub_backend(None, repo_root=repo_root)
    except (FileNotFoundError, ValueError):
        active_name = f"unresolved ({env_choice})"
    return {
        "env_var": BACKEND_ENV_VAR,
        "env_value": env_choice,
        "default_policy": "auto (rust -> python fallback)",
        "active_default": active_name,
        "backends": {
            "rust": {
                "available": rust_bin is not None,
                "binary": str(rust_bin) if rust_bin else None,
                "capabilities": ["http", "subprocess", "tmux", "pty", "sse"],
                "build_cmd": "cargo build --release --manifest-path hub-rs/Cargo.toml",
                "notes": "Preferred default when built: single static tokio+Axum binary with native PTY & SSE.",
            },
            "python": {
                "available": True,
                "runtime": sys.executable,
                "capabilities": ["http", "subprocess", "tmux"],
                "notes": "Automatic fallback: zero-compile stdlib ThreadingHTTPServer + Python ast.parse.",
            },
        },
    }


def start_broker_process(
    repo_root: Path,
    *,
    backend: str = "auto",
    port: int = 0,
    host: str = "127.0.0.1",
    state_dir: Path | None = None,
    startup_timeout: float = 10.0,
) -> tuple[subprocess.Popen[str], int, str]:
    """Start either the Python or Rust Node Broker as a managed subprocess and wait until ready.

    Returns `(process, bound_port, resolved_backend)`.
    """
    resolved, rust_bin = resolve_hub_backend(backend, repo_root=repo_root)
    env = os.environ.copy()
    prism_root = str(Path(__file__).resolve().parents[1])
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{prism_root}:{existing_pp}" if existing_pp else prism_root
    env["PRISM_PYTHON_BIN"] = sys.executable

    if resolved == "rust":
        assert rust_bin is not None
        cmd = [
            str(rust_bin),
            "serve",
            "--repo",
            str(repo_root.resolve()),
            "--host",
            host,
            "--port",
            str(port),
        ]
        if state_dir is not None:
            cmd.extend(["--state-dir", str(state_dir.resolve())])
    else:
        cmd = [
            sys.executable,
            "-u",
            "-m",
            "prism.hub",
            "serve",
            "--backend",
            "python",
            "--repo",
            str(repo_root.resolve()),
            "--host",
            host,
            "--port",
            str(port),
        ]
        if state_dir is not None:
            cmd.extend(["--state-dir", str(state_dir.resolve())])

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(repo_root.resolve()),
    )

    deadline = time.monotonic() + startup_timeout
    bound_port: int | None = None
    assert proc.stdout is not None
    while time.monotonic() < deadline:
        line = proc.stdout.readline()
        if line:
            stripped = line.strip()
            if stripped.startswith("LISTENING "):
                addr = stripped.split(" ", 1)[1]
                bound_port = int(addr.rsplit(":", 1)[1])
                break
        elif proc.poll() is not None:
            err = proc.stderr.read() if proc.stderr else ""
            raise RuntimeError(f"{resolved} broker exited early ({proc.returncode}): {err}")
        else:
            time.sleep(0.02)

    if bound_port is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        raise TimeoutError(f"Timed out waiting for {resolved} broker to bind port")

    return proc, bound_port, resolved


@dataclass(frozen=True)
class AgentAdapter:
    """How to invoke a fresh ephemeral worker context for one harness (Claude or Antigravity)."""

    name: str                    # "claude" | "ag" | "ag-sdk"
    binary: str                  # executable checked via shutil.which
    headless_argv: tuple[str, ...]  # command accepting prompt on stdin
    interactive_cmd: str         # shell template for a live Hyper/tmux pane ({prompt_file})
    install_hint: str = ""


DEFAULT_ADAPTERS: dict[str, AgentAdapter] = {
    "claude": AgentAdapter(
        name="claude",
        binary="claude",
        headless_argv=("claude", "-p", "--output-format", "text"),
        interactive_cmd="claude -p < {prompt_file}",
        install_hint="Install Claude Code CLI (~/.local/bin/claude)",
    ),
    "ag": AgentAdapter(
        name="ag",
        binary="agy",
        headless_argv=("agy", "-p", "Execute the Prism node packet provided on stdin.", "--output-format", "text"),
        interactive_cmd="agy -p 'Execute the Prism node packet provided on stdin.' --output-format text < {prompt_file}",
        install_hint="Install Antigravity CLI (`curl -fsSL https://antigravity.google/cli/install.sh | bash`) or use `--agent ag-sdk`",
    ),
    "ag-sdk": AgentAdapter(
        name="ag-sdk",
        binary=sys.executable,
        headless_argv=(sys.executable, "-m", "prism.hub", "_run-ag-sdk"),
        interactive_cmd=f"{shlex.quote(sys.executable)} -m prism.hub _run-ag-sdk < {{prompt_file}}",
        install_hint="pip install google-antigravity",
    ),
}


def detect_installed_adapters() -> dict[str, dict[str, Any]]:
    """Probe which agent harnesses and terminal tools are available locally (read-only)."""
    out: dict[str, dict[str, Any]] = {}
    for key, ad in DEFAULT_ADAPTERS.items():
        if key == "ag-sdk":
            try:
                import importlib.util
                ok = importlib.util.find_spec("google.antigravity") is not None
                path = sys.executable if ok else None
            except Exception:
                ok, path = False, None
        else:
            path = shutil.which(ad.binary)
            ok = path is not None
        out[key] = {"available": ok, "path": path, "install_hint": ad.install_hint}
    out["tmux"] = {"available": shutil.which("tmux") is not None, "path": shutil.which("tmux")}
    out["hyper_app"] = {"available": Path("/Applications/Hyper.app").exists(), "path": "/Applications/Hyper.app"}
    return out


@dataclass
class AskItem:
    """A pending or answered user-input request raised by a node worker."""

    ask_id: str
    node_id: str
    question: str
    answer: str = ""
    status: str = "open"          # "open" | "answered"
    created_at: float = field(default_factory=time.time)
    answered_at: float | None = None


@dataclass
class NodeSpec:
    """One minimal-work node tracked by the local broker."""

    node_id: str
    title: str
    agent: str = "claude"         # "claude" | "ag" | "ag-sdk"
    files: list[str] = field(default_factory=list)
    links_to: list[str] = field(default_factory=list)
    focus_ids: list[str] = field(default_factory=list)
    sidechain_key_ids: list[str] = field(default_factory=list)
    done_when: str = ""
    max_tokens: int = DEFAULT_MAX_TOKENS
    status: str = "ready"         # "ready" | "running" | "waiting_input" | "done" | "error"
    raw_tokens: int = 0
    packet_tokens: int = 0
    compression_ratio: float = 1.0
    found: str = ""
    output_tail: str = ""
    packet_text: str = ""


def build_minimal_node_packet(
    node: NodeSpec,
    repo_root: Path,
    neighbor_found: Mapping[str, str] | None = None,
) -> tuple[str, int, int, float]:
    """Pre-compress `node.files` with Prism's Multiband + Sidechain Token Skeleton BEFORE LLM wakeup."""
    sources: dict[str, str] = {}
    events = []
    for rel in node.files:
        norm = rel.replace("\\", "/").lstrip("./")
        p = repo_root / norm
        if not p.is_file():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        sources[norm] = txt
        if p.suffix == ".py":
            events.extend(extract_python_skeleton(txt, norm))
        elif p.suffix == ".md":
            events.extend(extract_markdown_skeleton(txt, norm))

    if events:
        comp: CompressedSkeleton = compress_skeleton(
            events,
            sidechain_key_ids=node.sidechain_key_ids,
            focus_ids=node.focus_ids,
        )
        skel_body = render_skeleton(comp, sources)
        raw_tok = comp.raw_total_tokens
    else:
        raw_tok = sum(max(1, round(len(t.encode("utf-8")) / 4.0)) for t in sources.values())
        skel_body = "(No Python/Markdown skeleton files attached yet; operate on the stated intent.)\n"

    header_lines = [
        f"# NODE {node.node_id} [{node.agent}] — {node.title}",
        f"Outcome: {node.done_when or node.title}",
        f"Lifetime: fresh context, <= {node.max_tokens:,} tokens. Exit cleanly once complete.",
    ]
    if neighbor_found:
        header_lines.append("")
        header_lines.append("## 1-Hop Linked Neighbors (`found`)")
        for nid, note in neighbor_found.items():
            header_lines.append(f"- {nid}: {note}")
    header_lines.append("")
    header_lines.append(skel_body)
    header_lines.append(
        "If you need full raw lines for a stubbed symbol, request hydration by event_id. "
        "If blocked on a human decision, output `ASK: <one crisp question>` and stop."
    )
    packet = "\n".join(header_lines).strip() + "\n"
    pkt_tok = max(1, round(len(packet.encode("utf-8")) / 4.0))
    ratio = round(max(raw_tok, pkt_tok) / pkt_tok, 2) if raw_tok else 1.0
    return packet, raw_tok, pkt_tok, ratio


def _resolve_tmux_pane(session: str, agent: str) -> str:
    """Resolve the live tmux pane id by title (`prism-claude` / `prism-ag`), falling back to 0.2 / 0.3."""
    wanted = "prism-claude" if agent == "claude" else "prism-ag"
    fallback = f"{session}:0.2" if agent == "claude" else f"{session}:0.3"
    if not shutil.which("tmux"):
        return fallback
    proc = subprocess.run(
        ["tmux", "list-panes", "-t", session, "-F", "#{pane_id}\t#{pane_title}"],
        text=True,
        capture_output=True,
    )
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2 and parts[1].strip() == wanted:
                return parts[0].strip()
    return fallback


class NodeBroker:
    """Thread-safe in-memory + disk-persisted node graph & user-input queue."""

    def __init__(self, repo_root: Path, state_dir: Path | None = None):
        self.repo_root = repo_root.resolve()
        self.state_dir = (state_dir or (self.repo_root / ".prism_hub")).resolve()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / "packets").mkdir(exist_ok=True)
        (self.state_dir / "logs").mkdir(exist_ok=True)
        self._lock = threading.RLock()
        self.nodes: dict[str, NodeSpec] = {}
        self.asks: dict[str, AskItem] = {}
        self._ask_seq = 0

    def add_node(
        self,
        node_id: str,
        title: str,
        *,
        agent: str = "claude",
        files: Sequence[str] = (),
        links_to: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        sidechain_key_ids: Sequence[str] = (),
        done_when: str = "",
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> NodeSpec:
        with self._lock:
            neighbors = {
                nid: self.nodes[nid].found
                for nid in links_to
                if nid in self.nodes and self.nodes[nid].found
            }
            node = NodeSpec(
                node_id=node_id,
                title=title,
                agent=agent,
                files=list(files),
                links_to=list(links_to),
                focus_ids=list(focus_ids),
                sidechain_key_ids=list(sidechain_key_ids),
                done_when=done_when,
                max_tokens=max_tokens,
            )
            packet, raw_tok, pkt_tok, ratio = build_minimal_node_packet(node, self.repo_root, neighbors)
            node.packet_text = packet
            node.raw_tokens = raw_tok
            node.packet_tokens = pkt_tok
            node.compression_ratio = ratio
            self.nodes[node_id] = node
            (self.state_dir / "packets" / f"{node_id}.md").write_text(packet, encoding="utf-8")
            return copy.deepcopy(node)

    def sidechain_duck(self, node_id: str, key_ids: Sequence[str]) -> NodeSpec:
        """Fire sidechain ducking on a live node so key transients punch through cleanly."""
        with self._lock:
            node = self.nodes[node_id]
            node.sidechain_key_ids = list(key_ids)
            neighbors = {
                nid: self.nodes[nid].found
                for nid in node.links_to
                if nid in self.nodes and self.nodes[nid].found
            }
            packet, raw_tok, pkt_tok, ratio = build_minimal_node_packet(node, self.repo_root, neighbors)
            node.packet_text = packet
            node.raw_tokens = raw_tok
            node.packet_tokens = pkt_tok
            node.compression_ratio = ratio
            (self.state_dir / "packets" / f"{node_id}.md").write_text(packet, encoding="utf-8")
            return copy.deepcopy(node)

    def post_ask(self, node_id: str, question: str) -> AskItem:
        with self._lock:
            self._ask_seq += 1
            ask_id = f"ASK-{self._ask_seq:03d}"
            item = AskItem(ask_id=ask_id, node_id=node_id, question=question)
            self.asks[ask_id] = item
            if node_id in self.nodes:
                self.nodes[node_id].status = "waiting_input"
            return copy.deepcopy(item)

    def answer_ask(self, ask_id_or_node: str, answer: str) -> AskItem:
        with self._lock:
            target: AskItem | None = self.asks.get(ask_id_or_node)
            if target is None:
                # Allow answering by node_id (picks latest open ask for that node)
                open_for_node = [
                    a for a in self.asks.values()
                    if a.node_id == ask_id_or_node and a.status == "open"
                ]
                if not open_for_node:
                    raise KeyError(f"No open ask matching {ask_id_or_node!r}")
                target = open_for_node[-1]
            target.answer = answer
            target.status = "answered"
            target.answered_at = time.time()
            node = self.nodes.get(target.node_id)
            if node is not None:
                node.status = "ready"
                # Append answered decision as high-priority user correction (sidechain transient!)
                node.packet_text = (
                    node.packet_text.rstrip()
                    + f"\n\n## User Answer ({target.ask_id} — Sidechain Priority)\n"
                    + f"- Q: {target.question}\n- A: {answer}\n"
                )
                node.packet_tokens = max(1, round(len(node.packet_text.encode("utf-8")) / 4.0))
                (self.state_dir / "packets" / f"{node.node_id}.md").write_text(node.packet_text, encoding="utf-8")
            return copy.deepcopy(target)

    def complete_node(self, node_id: str, found: str, *, status: str = "done") -> NodeSpec:
        with self._lock:
            node = self.nodes[node_id]
            node.found = found
            node.status = status
            return copy.deepcopy(node)

    def hydrate_node_spans(self, node_id: str, event_ids: Sequence[str]) -> list[dict[str, Any]]:
        with self._lock:
            node = self.nodes[node_id]
            sources: dict[str, str] = {}
            events = []
            for rel in node.files:
                norm = rel.replace("\\", "/").lstrip("./")
                p = self.repo_root / norm
                if not p.is_file():
                    continue
                txt = p.read_text(encoding="utf-8", errors="replace")
                sources[norm] = txt
                if p.suffix == ".py":
                    events.extend(extract_python_skeleton(txt, norm))
                elif p.suffix == ".md":
                    events.extend(extract_markdown_skeleton(txt, norm))
            spans = hydrate_spans(events, sources, event_ids)
            return [asdict(s) for s in spans]

    def dispatch_node(
        self,
        node_id: str,
        *,
        dry_run: bool = False,
        cmd_override: Sequence[str] | None = None,
        tmux_session: str | None = None,
    ) -> dict[str, Any]:
        """Dispatch a node as a fresh ephemeral worker process, live tmux pane, or dry-run preview."""
        with self._lock:
            node = self.nodes[node_id]
            adapter = DEFAULT_ADAPTERS.get(node.agent, DEFAULT_ADAPTERS["claude"])
            argv = list(cmd_override) if cmd_override else list(adapter.headless_argv)
            packet = node.packet_text
            pkt_file = str(self.state_dir / "packets" / f"{node.node_id}.md")
            log_file = str(self.state_dir / "logs" / f"{node.node_id}.log")
            pane_target = (
                f"{tmux_session}:0.2" if node.agent == "claude" else f"{tmux_session}:0.3"
            )
            pane_cmd = (
                f"{adapter.interactive_cmd.format(prompt_file=shlex.quote(pkt_file))} "
                f"| tee {shlex.quote(log_file)}"
            )

        if dry_run:
            return {
                "node_id": node_id,
                "agent": node.agent,
                "dry_run": True,
                "argv": argv,
                "tmux_target": pane_target if tmux_session else None,
                "tmux_cmd": pane_cmd if tmux_session else None,
                "packet_file": pkt_file,
                "raw_tokens": node.raw_tokens,
                "packet_tokens": node.packet_tokens,
                "compression_ratio": node.compression_ratio,
            }

        if tmux_session:
            live_target = _resolve_tmux_pane(tmux_session, node.agent)
            with self._lock:
                node.status = "running"
            subprocess.run(
                ["tmux", "send-keys", "-t", live_target, pane_cmd, "C-m"],
                check=True,
                cwd=self.repo_root,
            )
            return {
                "node_id": node_id,
                "status": "running",
                "mode": "tmux_pane",
                "tmux_target": live_target,
                "packet_file": pkt_file,
                "log_file": log_file,
            }

        with self._lock:
            node.status = "running"

        proc = subprocess.run(
            argv,
            input=packet,
            text=True,
            capture_output=True,
            cwd=self.repo_root,
        )
        out_text = (proc.stdout or "").strip()
        ask_lines = [ln[4:].strip() for ln in out_text.splitlines() if ln.strip().startswith("ASK:")]
        with self._lock:
            node.output_tail = out_text[-1200:]
            if proc.returncode != 0:
                node.status = "error"
                node.found = (proc.stderr or out_text or f"exit {proc.returncode}")[:240]
            elif ask_lines:
                ask_item = self.post_ask(node_id, ask_lines[-1])
                return {
                    "node_id": node_id,
                    "status": "waiting_input",
                    "ask": asdict(ask_item),
                    "returncode": proc.returncode,
                }
            else:
                node.status = "done"
                node.found = out_text.splitlines()[-1][:240] if out_text else "completed"
        return {
            "node_id": node_id,
            "status": node.status,
            "returncode": proc.returncode,
            "found": node.found,
            "output_tail": node.output_tail,
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "backend": "python",
                "capabilities": ["http", "subprocess", "tmux"],
                "repo_root": str(self.repo_root),
                "adapters": detect_installed_adapters(),
                "nodes": [
                    {k: v for k, v in asdict(n).items() if k != "packet_text"}
                    for n in self.nodes.values()
                ],
                "open_asks": [asdict(a) for a in self.asks.values() if a.status == "open"],
            }


# --------------------------------------------------------- Local HTTP/JSON Server


def make_http_server(broker: NodeBroker, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Create the local JSON API server (same contract `prism-hub-rs` implements 1-to-1)."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return  # keep terminal panes clean

        def _send(self, code: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send(200, {
                    "ok": True,
                    "backend": "python",
                    "capabilities": ["http", "subprocess", "tmux"],
                })
            elif self.path == "/status":
                self._send(200, broker.snapshot())
            elif self.path.startswith("/packet/"):
                nid = self.path.split("/packet/", 1)[1]
                node = broker.nodes.get(nid)
                if node is None:
                    self._send(404, {"error": f"Unknown node {nid!r}"})
                else:
                    self._send(200, {"node_id": nid, "packet": node.packet_text, "tokens": node.packet_tokens})
            else:
                self._send(404, {"error": f"Unknown route {self.path}"})

        def do_POST(self) -> None:
            try:
                data = self._read_json()
                if self.path == "/nodes":
                    node = broker.add_node(
                        data["node_id"],
                        data["title"],
                        agent=data.get("agent", "claude"),
                        files=data.get("files", ()),
                        links_to=data.get("links_to", ()),
                        focus_ids=data.get("focus_ids", ()),
                        sidechain_key_ids=data.get("sidechain_key_ids", ()),
                        done_when=data.get("done_when", ""),
                        max_tokens=int(data.get("max_tokens", DEFAULT_MAX_TOKENS)),
                    )
                    self._send(201, {k: v for k, v in asdict(node).items() if k != "packet_text"})
                elif self.path == "/dispatch":
                    if data.get("pty"):
                        raise ValueError(
                            "Bidirectional PTY dispatch requires the Rust backend "
                            "(start with `--backend rust` or `PRISM_BACKEND=rust`)."
                        )
                    res = broker.dispatch_node(
                        data["node_id"],
                        dry_run=bool(data.get("dry_run", False)),
                        cmd_override=data.get("cmd_override"),
                        tmux_session=data.get("tmux_session"),
                    )
                    self._send(200, res)
                elif self.path == "/duck":
                    node = broker.sidechain_duck(data["node_id"], data.get("key_ids", ()))
                    self._send(200, {k: v for k, v in asdict(node).items() if k != "packet_text"})
                elif self.path == "/asks":
                    item = broker.post_ask(data["node_id"], data["question"])
                    self._send(201, asdict(item))
                elif self.path == "/answer":
                    item = broker.answer_ask(data["target"], data["answer"])
                    self._send(200, asdict(item))
                elif self.path == "/hydrate":
                    spans = broker.hydrate_node_spans(data["node_id"], data.get("event_ids", ()))
                    self._send(200, {"node_id": data["node_id"], "spans": spans})
                elif self.path == "/complete":
                    node = broker.complete_node(data["node_id"], data.get("found", ""), status=data.get("status", "done"))
                    self._send(200, {k: v for k, v in asdict(node).items() if k != "packet_text"})
                else:
                    self._send(404, {"error": f"Unknown route {self.path}"})
            except (KeyError, ValueError) as exc:
                self._send(400, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)


# --------------------------------------------------------- Hyper + tmux Workspace


def render_hyper_workspace_script(
    repo_root: str,
    *,
    port: int = DEFAULT_PORT,
    session: str = "prism-hub",
    python_bin: str = sys.executable,
    ag_cmd: str = "agy",
    backend: str = "auto",
) -> str:
    """Emit a ready-to-run Hyper + tmux launcher with 4 live panes:
      Pane 0: Prism Broker (Python or Rust via `--backend` / `PRISM_BACKEND`) + Control Deck
      Pane 1: Claude fresh-node worker slot
      Pane 2: Antigravity (`agy` / `ag-sdk`) fresh-node worker slot
      Pane 3: Live status & open-asks watch board
    """
    if backend not in VALID_BACKENDS:
        raise ValueError(f"Unsupported backend {backend!r}; expected one of {', '.join(VALID_BACKENDS)}")
    py = shlex.quote(python_bin)
    repo = shlex.quote(repo_root)
    sess = shlex.quote(session)
    prism_root = shlex.quote(str(Path(__file__).resolve().parents[1]))
    return "\n".join([
        "#!/usr/bin/env bash",
        "# Prism Hub — Live Hyper + tmux Control Deck for Claude & Antigravity Nodes",
        "# Switch broker backend anytime: PRISM_BACKEND=rust|python|auto ./launch_hyper.sh",
        "set -euo pipefail",
        f"REPO={repo}",
        f"PORT={int(port)}",
        f"SESSION={sess}",
        f"PY={py}",
        f"PRISM_PATH={prism_root}",
        f"BACKEND=\"${{PRISM_BACKEND:-{backend}}}\"",
        "export PYTHONPATH=\"${PRISM_PATH}${PYTHONPATH:+:$PYTHONPATH}\"",
        "",
        "if [ -n \"${TMUX:-}\" ] && [ \"$(tmux display-message -p '#S' 2>/dev/null || true)\" = \"$SESSION\" ]; then",
        "  echo \"Already inside tmux session '$SESSION'. Detach first (Ctrl+B then d) and re-run.\" >&2",
        "  exit 1",
        "fi",
        "",
        "tmux kill-session -t \"$SESSION\" 2>/dev/null || true",
        "",
        "# Pane 0 (top-left): Local Node Broker (background) + Interactive Control Deck",
        "# Dropping out of `prism>` (q / Ctrl+D) keeps the broker + pane alive and falls back to an interactive shell.",
        "DECK=\"PYTHONPATH=\\\"$PYTHONPATH\\\" \\\"$PY\\\" -m prism.hub serve --backend \\\"$BACKEND\\\" --repo \\\"$REPO\\\" --port $PORT & "
        "BROKER_PID=\\$!; trap 'kill \\$BROKER_PID 2>/dev/null || true' EXIT; sleep 0.4; "
        "PYTHONPATH=\\\"$PYTHONPATH\\\" \\\"$PY\\\" -m prism.hub deck --port $PORT --tmux \\\"$SESSION\\\" || true; "
        "printf '\\nControl Deck paused (broker still live on 127.0.0.1:%s, backend=%s).\\nRe-enter with: %s -m prism.hub deck --port %s --tmux %s\\n' "
        "$PORT \\\"$BACKEND\\\" \\\"$PY\\\" $PORT \\\"$SESSION\\\"; ${SHELL:-/bin/zsh}\"",
        "DECK_PANE=$(tmux new-session -d -P -F '#{pane_id}' -s \"$SESSION\" -n prism-hub -c \"$REPO\" \"$DECK\")",
        "tmux set-option -t \"$SESSION\" mouse on",
        "tmux set-environment -t \"$SESSION\" PYTHONPATH \"$PYTHONPATH\"",
        "tmux set-environment -t \"$SESSION\" PRISM_BACKEND \"$BACKEND\"",
        "tmux select-pane -t \"$DECK_PANE\" -T \"prism-deck\"",
        "",
        "# Right column top: Claude interactive/worker lane",
        "CLAUDE_PANE=$(tmux split-window -h -P -F '#{pane_id}' -t \"$DECK_PANE\" -c \"$REPO\" "
        "\"printf '=== CLAUDE NODE SLOT ===\\nAssign via Control Deck (`dispatch <ID> --pane`) or run: claude -p < .prism_hub/packets/<ID>.md\\n'; exec ${SHELL:-/bin/zsh}\")",
        "tmux select-pane -t \"$CLAUDE_PANE\" -T \"prism-claude\"",
        "",
        "# Left column bottom: Live status + open-asks watch",
        "STATUS_PANE=$(tmux split-window -v -P -F '#{pane_id}' -t \"$DECK_PANE\" -c \"$REPO\" "
        "\"while true; do clear; PYTHONPATH=\\\"$PYTHONPATH\\\" \\\"$PY\\\" -m prism.hub status --port $PORT 2>/dev/null || echo 'Starting broker...'; sleep 2; done\")",
        "tmux select-pane -t \"$STATUS_PANE\" -T \"prism-status\"",
        "",
        "# Right column bottom: Antigravity interactive/worker lane",
        f"AG_PANE=$(tmux split-window -v -P -F '#{{pane_id}}' -t \"$CLAUDE_PANE\" -c \"$REPO\" "
        f"\"printf '=== ANTIGRAVITY NODE SLOT ({ag_cmd}) ===\\nAssign via Control Deck (`dispatch <ID> --pane`) or run: {ag_cmd} < .prism_hub/packets/<ID>.md\\n'; exec ${{SHELL:-/bin/zsh}}\")",
        "tmux select-pane -t \"$AG_PANE\" -T \"prism-ag\"",
        "",
        "tmux select-pane -t \"$DECK_PANE\"",
        "tmux attach -t \"$SESSION\"",
        "",
    ])


# --------------------------------------------------------- HTTP Client & CLI


def _api(port: int, method: str, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}") from exc


def _print_status(snap: Mapping[str, Any]) -> None:
    backend = snap.get("backend", "python")
    caps = ",".join(snap.get("capabilities", ()))
    print(f"=== PRISM HUB [{backend}] ({snap['repo_root']}) ===")
    if caps:
        print(f"Capabilities: {caps}")
    ads = snap.get("adapters", {})
    ready_str = ", ".join(f"{k}:{'OK' if v.get('available') else 'missing'}" for k, v in ads.items())
    print(f"Harnesses: {ready_str}")
    nodes = snap.get("nodes", [])
    print(f"\nNodes ({len(nodes)}):")
    if not nodes:
        print("  (none yet — run: add N1 \"Title\" --agent claude --files a.py)")
    for n in nodes:
        print(
            f"  {n['node_id']:<8s} [{n['agent']:<6s}] {n['status']:<13s} | "
            f"{n['raw_tokens']:>6,d} -> {n['packet_tokens']:>5,d} tok ({n['compression_ratio']:.2f}x) | {n['title']}"
        )
    pty_sessions = snap.get("pty_sessions", [])
    if pty_sessions:
        print(f"\nLive PTY Sessions ({len(pty_sessions)}):")
        for s in pty_sessions:
            state = "running" if s.get("running") else f"exited({s.get('exit_code')})"
            print(f"  {s['node_id']:<8s} {state:<14s} | {s.get('bytes_captured', 0):,} bytes")
    asks = snap.get("open_asks", [])
    if asks:
        print(f"\nOPEN USER ASKS ({len(asks)}):")
        for a in asks:
            print(f"  {a['ask_id']} [{a['node_id']}]: {a['question']}")


def _interactive_deck(port: int, tmux_session: str | None = None) -> int:
    print(
        "Prism Hub Control Deck — commands: status | backend | add <ID> <title> --agent claude|ag|ag-sdk --files ... "
        "| dispatch <ID> [--pane] [--pty] [--dry-run] | send <ID> <text> | duck <ID> <key_id> | answer <ASK|ID> <text> | quit"
    )
    while True:
        try:
            raw = input("prism> ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if not raw:
            continue
        if raw in ("quit", "exit", "q"):
            return 0
        try:
            parts = shlex.split(raw)
            cmd = parts[0]
            if cmd == "status":
                _print_status(_api(port, "GET", "/status"))
            elif cmd == "backend":
                health = _api(port, "GET", "/health")
                info = describe_backends()
                print(json.dumps({"live_broker": health, "local_backends": info}, indent=2))
            elif cmd == "answer" and len(parts) >= 3:
                res = _api(port, "POST", "/answer", {"target": parts[1], "answer": " ".join(parts[2:])})
                print(f"Answered {res['ask_id']} -> node {res['node_id']} updated (sidechain priority).")
            elif cmd == "send" and len(parts) >= 3:
                res = _api(port, "POST", f"/pty/{parts[1]}/input", {"text": " ".join(parts[2:]), "newline": True})
                print(f"Sent {res['bytes_written']} bytes to live PTY {res['node_id']} (running={res['running']}).")
            elif cmd == "duck" and len(parts) >= 3:
                res = _api(port, "POST", "/duck", {"node_id": parts[1], "key_ids": parts[2:]})
                print(f"Sidechain ducked {res['node_id']}: {res['raw_tokens']} -> {res['packet_tokens']} tok ({res['compression_ratio']}x)")
            elif cmd == "dispatch" and len(parts) >= 2:
                dry = "--dry-run" in parts
                use_pane = "--pane" in parts
                use_pty = "--pty" in parts
                payload: dict[str, Any] = {"node_id": parts[1], "dry_run": dry, "pty": use_pty}
                if use_pane and tmux_session:
                    payload["tmux_session"] = tmux_session
                res = _api(port, "POST", "/dispatch", payload)
                print(json.dumps(res, indent=2))
            elif cmd == "add" and len(parts) >= 3:
                main(["add", "--port", str(port), *parts[1:]])
            else:
                print(
                    "Commands: status | backend | add <ID> <title> --agent claude|ag|ag-sdk --files ... "
                    "| dispatch <ID> [--pane] [--pty] [--dry-run] | send <ID> <text> | duck <ID> <key_id> | answer <ASK|ID> <text> | quit"
                )
        except Exception as exc:
            print(f"err: {exc}")


def _benchmark_backends(repo_root: Path, iterations: int = 20) -> dict[str, Any]:
    """Compare pure Python vs Rust skeleton extraction + multiband compression on `repo_root`."""
    repo = repo_root.resolve()
    skip = {".git", ".venv", "target", ".pytest_cache", "__pycache__", ".prism_hub", ".wn_data"}
    files = sorted(
        str(p.relative_to(repo)).replace("\\", "/")
        for p in repo.rglob("*")
        if p.is_file() and p.suffix in (".py", ".md") and not (set(p.parts) & skip)
    )
    sources = {rel: (repo / rel).read_text(encoding="utf-8", errors="replace") for rel in files}
    iters = max(1, iterations)

    t0 = time.perf_counter()
    last_evs: list[Any] = []
    last_comp: CompressedSkeleton | None = None
    for _ in range(iters):
        evs = []
        for rel in files:
            if rel.endswith(".py"):
                evs.extend(extract_python_skeleton(sources[rel], rel))
            else:
                evs.extend(extract_markdown_skeleton(sources[rel], rel))
        comp = compress_skeleton(evs)
        _ = render_skeleton(comp, sources)
        last_evs = evs
        last_comp = comp
    py_avg_ms = round((time.perf_counter() - t0) * 1000.0 / iters, 3)

    result: dict[str, Any] = {
        "repo": str(repo),
        "iterations": iters,
        "python": {
            "files": len(files),
            "events": len(last_evs),
            "raw_tokens": last_comp.raw_total_tokens if last_comp else 0,
            "compressed_tokens": last_comp.compressed_total_tokens if last_comp else 0,
            "compression_ratio": last_comp.compression_ratio if last_comp else 1.0,
            "avg_ms": py_avg_ms,
        },
    }

    rust_bin = find_rust_broker_binary(repo)
    if rust_bin is not None:
        proc = subprocess.run(
            [str(rust_bin), "bench", "--repo", str(repo), "--iterations", str(iters)],
            text=True,
            capture_output=True,
            check=True,
        )
        rust_data = json.loads(proc.stdout)
        result["rust"] = rust_data
        if rust_data.get("avg_ms", 0) > 0:
            result["speedup_x"] = round(py_avg_ms / rust_data["avg_ms"], 2)
    else:
        result["rust"] = {"available": False, "build_cmd": "cargo build --release --manifest-path hub-rs/Cargo.toml"}
    return result


def _run_ag_sdk_stdin() -> int:
    """Thin adapter bridging stdin minimal packet to `google-antigravity` Python SDK."""
    import asyncio
    try:
        from google.antigravity import Agent, CapabilitiesConfig, LocalAgentConfig  # type: ignore
    except ImportError:
        print("ASK: google-antigravity SDK is not installed yet (`pip install google-antigravity`), or switch node to `--agent claude` / install `agy` CLI.")
        return 0
    prompt = sys.stdin.read()

    async def _go() -> None:
        cfg = LocalAgentConfig(
            system_instructions="Work strictly on this minimal Prism node packet. If blocked on a human choice, reply with `ASK: <question>`.",
            capabilities=CapabilitiesConfig(),
        )
        async with Agent(cfg) as agent:
            resp = await agent.chat(prompt)
            async for tok in resp:
                sys.stdout.write(tok)
                sys.stdout.flush()
            print()

    asyncio.run(_go())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prism Hub — Local Node Broker & Hyper CLI for Claude + Antigravity.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve", help="Run the local HTTP/JSON Node Broker (Python or Rust).")
    p_srv.add_argument("--repo", type=Path, default=Path.cwd())
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_srv.add_argument("--state-dir", type=Path, default=None, help="Optional state directory override.")
    p_srv.add_argument(
        "--backend",
        choices=VALID_BACKENDS,
        default=None,
        help="Broker backend: auto | rust | python (defaults to PRISM_BACKEND env var or 'auto': Rust-first, Python fallback).",
    )

    p_hyp = sub.add_parser("hyper", help="Emit (or launch) the Hyper + tmux 4-pane Control Deck.")
    p_hyp.add_argument("--repo", type=Path, default=Path.cwd())
    p_hyp.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_hyp.add_argument(
        "--backend",
        choices=VALID_BACKENDS,
        default="auto",
        help="Default broker backend written into launcher (overridable via PRISM_BACKEND).",
    )
    p_hyp.add_argument("--out", type=Path, help="Write executable script to path instead of stdout.")

    p_be = sub.add_parser("backend", help="Inspect Python/Rust backends or benchmark them side-by-side.")
    p_be.add_argument("--repo", type=Path, default=Path.cwd())
    p_be.add_argument("--bench", action="store_true", help="Benchmark Python vs Rust skeleton compression.")
    p_be.add_argument("--iterations", type=int, default=20, help="Benchmark iterations (with --bench).")

    p_deck = sub.add_parser("deck", help="Attach interactive Control Deck prompt to a running broker.")
    p_deck.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_deck.add_argument("--tmux", default=None, help="Optional tmux session name for `--pane` live dispatch.")

    p_st = sub.add_parser("status", help="Show live broker nodes, harnesses, and open user asks.")
    p_st.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_add = sub.add_parser("add", help="Add a node with automatic Prism multiband skeleton compression.")
    p_add.add_argument("node_id")
    p_add.add_argument("title")
    p_add.add_argument("--agent", default="claude", choices=tuple(DEFAULT_ADAPTERS.keys()))
    p_add.add_argument("--files", nargs="*", default=[])
    p_add.add_argument("--links-to", nargs="*", default=[])
    p_add.add_argument("--focus", nargs="*", default=[])
    p_add.add_argument("--duck-key", nargs="*", default=[])
    p_add.add_argument("--done-when", default="")
    p_add.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_disp = sub.add_parser("dispatch", help="Run a node in a fresh ephemeral worker context.")
    p_disp.add_argument("node_id")
    p_disp.add_argument("--dry-run", action="store_true")
    p_disp.add_argument("--pty", action="store_true", help="Run inside a live bidirectional PTY (Rust backend).")
    p_disp.add_argument("--tmux", default=None, help="Send worker command live to tmux session pane.")
    p_disp.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_ask = sub.add_parser("ask", help="Post a human user-input ask from a node.")
    p_ask.add_argument("node_id")
    p_ask.add_argument("question")
    p_ask.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_ans = sub.add_parser("answer", help="Answer an open ask (by ASK-id or node_id) with sidechain priority.")
    p_ans.add_argument("target")
    p_ans.add_argument("answer")
    p_ans.add_argument("--port", type=int, default=DEFAULT_PORT)

    sub.add_parser("_run-ag-sdk", help=argparse.SUPPRESS)

    args = parser.parse_args(argv)
    if args.cmd == "_run-ag-sdk":
        return _run_ag_sdk_stdin()
    if args.cmd == "backend":
        if args.bench:
            print(json.dumps(_benchmark_backends(args.repo, iterations=args.iterations), indent=2))
        else:
            print(json.dumps(describe_backends(args.repo), indent=2))
        return 0
    if args.cmd == "serve":
        try:
            resolved, rust_bin = resolve_hub_backend(args.backend, repo_root=args.repo)
        except (FileNotFoundError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        if resolved == "rust":
            assert rust_bin is not None
            cmd = [
                str(rust_bin),
                "serve",
                "--repo",
                str(args.repo.resolve()),
                "--host",
                args.host,
                "--port",
                str(args.port),
            ]
            if args.state_dir is not None:
                cmd.extend(["--state-dir", str(args.state_dir.resolve())])
            env = os.environ.copy()
            env["PRISM_PYTHON_BIN"] = sys.executable
            try:
                return subprocess.run(cmd, env=env).returncode
            except KeyboardInterrupt:
                return 0
        broker = NodeBroker(args.repo, state_dir=args.state_dir)
        srv = make_http_server(broker, host=args.host, port=args.port)
        bind_host, bind_port = srv.server_address[:2]
        print(f"LISTENING {bind_host}:{bind_port}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.shutdown()
        finally:
            srv.server_close()
        return 0
    if args.cmd == "hyper":
        script = render_hyper_workspace_script(
            str(args.repo.resolve()),
            port=args.port,
            backend=args.backend,
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(script, encoding="utf-8")
            args.out.chmod(0o755)
            print(f"Wrote Hyper + tmux launcher to {args.out} (default backend: {args.backend})")
        else:
            print(script, end="")
        return 0
    if args.cmd == "deck":
        return _interactive_deck(args.port, tmux_session=args.tmux)
    if args.cmd == "status":
        _print_status(_api(args.port, "GET", "/status"))
        return 0
    if args.cmd == "add":
        res = _api(args.port, "POST", "/nodes", {
            "node_id": args.node_id,
            "title": args.title,
            "agent": args.agent,
            "files": args.files,
            "links_to": args.links_to,
            "focus_ids": args.focus,
            "sidechain_key_ids": args.duck_key,
            "done_when": args.done_when,
        })
        print(
            f"Added {res['node_id']} [{res['agent']}]: "
            f"{res['raw_tokens']:,} -> {res['packet_tokens']:,} tok ({res['compression_ratio']:.2f}x)"
        )
        return 0
    if args.cmd == "dispatch":
        res = _api(args.port, "POST", "/dispatch", {
            "node_id": args.node_id,
            "dry_run": args.dry_run,
            "pty": args.pty,
            "tmux_session": args.tmux,
        })
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "ask":
        res = _api(args.port, "POST", "/asks", {"node_id": args.node_id, "question": args.question})
        print(f"Opened {res['ask_id']} for {res['node_id']}: {res['question']}")
        return 0
    if args.cmd == "answer":
        res = _api(args.port, "POST", "/answer", {"target": args.target, "answer": args.answer})
        print(f"Answered {res['ask_id']} -> {res['node_id']} ready.")
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
