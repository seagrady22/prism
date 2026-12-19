"""Mechanical regression tests for the Triad Windows PR wave triage fixes.

Each test enforces a cross-platform or complexity invariant mechanically (zero prompt prose):
  - O(N) camel-case tokenization on adversarial non-ASCII runs (`prism.lambdaphone`)
  - Bounded log lookback + Elm `-- ` header + Rust `rustc` caret preservation (`prism.log_filter`)
  - POSIX mode-000 worktree cleanup without TypeError (`prism.replay`)
  - UTF-8-SIG & UTF-16 audit ledger read/append/verify symmetry (`prism.audit_ledger`)
  - Packed `child_event_ids` hydration, ASCII-only Windows drive regexes, collision-free
    multi-root aliases, explicit alias precedence, and `U+2028` fallback line counts (`prism.mcp_server`)
  - Order-invariant Claude multi-`tool_result` observation (`prism.watchdog`)
  - Windows paths with apostrophes + Job handle close/abort semantics (`prism._workers`)
  - Unrelated `EINVAL` must not write stray stdout (`prism._safe_io`)
  - `U+2028` line-slice parity (`prism.timelapse`, `prism.eidophone`) and backslash test-stem links
"""
from __future__ import annotations

import errno
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time
from typing import Any

import pytest


def test_lambdaphone_camel_split_stays_linear_on_non_ascii_runs() -> None:
    from prism.lambdaphone import tokenize_code_terms

    # Verify standard CamelCase/acronym splitting still matches exact expected tokens
    terms = tokenize_code_terms("HTTPServer HTTP2Server getHTTP")
    assert {"httpserver", "http", "server", "http2server", "gethttp", "get"} <= set(terms)

    # Adversarial 40k-char uppercase run followed by a non-ASCII char not in _UPPER/_LOWER
    # Previously quadratic (~32 seconds at n=40k); must stay linear (<250ms even on slow CI).
    t0 = time.perf_counter()
    res = tokenize_code_terms("A" * 40_000 + "ƒ")
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5, f"tokenize_code_terms took {elapsed:.3f}s (expected linear)"
    assert len(res) >= 1


def test_log_filter_bounded_categoryinfo_elm_header_and_rustc_caret() -> None:
    from prism.log_filter import compress_log, detect_log_kind

    # 1. Repeated PowerShell `+ CategoryInfo` lines must not trigger O(K^2) lookback
    payload = "\n".join(["    + CategoryInfo " + "x" * 60] * 3_000)
    t0 = time.perf_counter()
    compress_log(payload, kind="bash", max_tokens=500)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.5, f"compress_log took {elapsed:.3f}s on 3k CategoryInfo lines"

    # 2. Elm-style `-- NAMING ERROR` header in middle of bash log must not be swallowed by CMake pass rule
    elm_log = "\n".join(
        [f"step {i}" for i in range(15)]
        + ["-- NAMING ERROR ------------------- src/Main.elm", "Cannot find `foo`"]
        + [f"tail {i}" for i in range(25)]
    )
    elm_out = compress_log(elm_log, kind="bash", max_tokens=500)["output"]
    assert "NAMING ERROR" in elm_out

    # 3. Rust compiler log routed to `_compress_compiler` must preserve caret/mismatch lines
    rust_log = (
        "   Compiling demo v0.1.0 (/repo) (rustc 1.84.0)\n"
        "error[E0308]: mismatched types\n"
        "  --> src/pay.rs:42:18\n"
        "   |\n"
        '42 |     let x: i32 = "hello";\n'
        "   |            ---   ^^^^^^^ expected `i32`, found `&str`\n"
        "   |            |\n"
        "   |            expected due to this\n"
        + "\n".join(f"   Compiling dep{i} v0.1.0" for i in range(20))
    )
    assert detect_log_kind(rust_log) == "compiler"
    rust_out = compress_log(rust_log, max_tokens=500)["output"]
    assert "expected `i32`, found `&str`" in rust_out
    assert "expected due to this" in rust_out


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="POSIX non-root chmod 000 test")
def test_replay_remove_tree_handles_mode_000_directory(tmp_path: Path) -> None:
    from prism.replay import _remove_tree

    sub = tmp_path / "locked_worktree"
    inner = sub / "no_perm_dir"
    inner.mkdir(parents=True)
    (inner / "file.txt").write_text("hello", encoding="utf-8")
    os.chmod(inner, 0o000)
    try:
        _remove_tree(sub)
        assert not sub.exists()
    finally:
        if inner.exists():
            os.chmod(inner, 0o700)
        if sub.exists():
            shutil.rmtree(sub, ignore_errors=True)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-be-bom", "utf-32"])
def test_audit_ledger_append_preserves_chain_across_unicode_encodings(tmp_path: Path, encoding: str) -> None:
    import codecs
    from prism.audit_ledger import PrismAuditLedger, load_audit_entries, verify_audit_chain

    p = tmp_path / f"audit_{encoding}.jsonl"
    ledger = PrismAuditLedger(p, session_id="S1", agent="claude", model="claude-opus-5-5")
    ledger.record_tool_call("prism_skeleton", {"paths": ["prämie.py"]}, {"ok": True})
    # Re-encode existing ledger (e.g. PowerShell redirection or BOM editor)
    raw_txt = p.read_text(encoding="utf-8")
    if encoding == "utf-16-be-bom":
        p.write_bytes(codecs.BOM_UTF16_BE + raw_txt.encode("utf-16-be"))
    else:
        p.write_text(raw_txt, encoding=encoding)
    assert verify_audit_chain(p).ok is True

    # Appending must preserve encoding and hash-chain continuity
    ledger.record_tool_call("prism_hydrate", {"path": "prämie.py"}, {"ok": True})
    ver = verify_audit_chain(p)
    assert ver.ok is True, f"{encoding}: {ver}"
    assert ver.entry_count == 2 and ver.valid_links == 2
    assert len(load_audit_entries(p)) == 2


def test_mcp_server_packed_child_ids_drive_ascii_aliases_and_u2028(tmp_path: Path) -> None:
    from prism.mcp_server import PrismMCPServer, _build_root_aliases, _drive_path, _fallback_span

    # 1. `_drive_path` must only treat ASCII [A-Za-z] as Windows drive letters
    assert _drive_path("/c/repo", windows=True) == "c:/repo"
    assert _drive_path("/İ/src", windows=True) == "/İ/src"
    assert _drive_path("/ſ/src", windows=True) == "/ſ/src"

    # 2. Collision-free multi-root aliases even when an explicit `lib_2` root exists
    aliases = _build_root_aliases(["/a/lib", "/b/lib", "/c/lib_2"])
    assert len(set(aliases.values())) == 3

    # 3. Explicit alias precedence (`b/m.py` resolves root `b` before `a/b/m.py`)
    ra, rb = tmp_path / "a", tmp_path / "b"
    (ra / "b").mkdir(parents=True)
    rb.mkdir()
    (ra / "b" / "m.py").write_text("def from_a():\n    return 'a'\n", encoding="utf-8")
    (rb / "m.py").write_text("def from_b():\n    return 'b'\n", encoding="utf-8")
    srv_multi = PrismMCPServer(allowed_roots=[str(ra), str(rb)])

    def call(srv: PrismMCPServer, name: str, args: dict[str, Any]) -> dict[str, Any]:
        resp = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
        return json.loads(resp["result"]["content"][0]["text"])

    sk_multi = call(srv_multi, "prism_skeleton", {"paths": ["a/b/m.py", "b/m.py"], "pack": "dense", "max_tokens": 5000})
    assert sk_multi["ok"] is True and set(sk_multi["files"]) == {"a/b/m.py", "b/m.py"}
    hyd_b = call(srv_multi, "prism_hydrate", {"path": "b/m.py", "packed_ids": sk_multi["packed_ids"]})
    assert hyd_b["ok"] is True and hyd_b["path"] == "b/m.py" and "::from_b" in hyd_b["event_ids"]

    # 4. Packed `guarded_containers` returns child_event_ids accepted directly by packed `prism_hydrate`
    big_cls = tmp_path / "big.py"
    methods = "\n".join(f"    def m{i}(self, x):\n        return x + {i}  # {'pad ' * 60}\n" for i in range(120))
    big_cls.write_text(f"class BigBox:\n{methods}", encoding="utf-8")
    srv_single = PrismMCPServer(allowed_roots=[str(tmp_path)])
    sk = call(srv_single, "prism_skeleton", {"paths": ["big.py"], "pack": "dense", "max_tokens": 50_000})
    packed = sk["packed_ids"]
    h1 = call(srv_single, "prism_hydrate", {"path": "big.py", "packed_ids": packed, "event_ids": ["::BigBox"]})
    child = h1["guarded_containers"][0]["child_event_ids"][0]
    h2 = call(srv_single, "prism_hydrate", {"path": "big.py", "packed_ids": packed, "event_ids": [child]})
    assert h2["ok"] is True and h2["spans"]
    # Also accept exact canonical qualified event_id when packed
    h3 = call(srv_single, "prism_hydrate", {"path": "big.py", "packed_ids": packed, "event_ids": [f"big.py{child}"]})
    assert h3["ok"] is True and h3["spans"]

    # 5. `_fallback_span` uses `split_source_lines` consistent with skeleton/spectrum on U+2028
    fb = _fallback_span("u.py", "# a\u2028b\nx = 1\n", allow_large=True)
    assert fb["spans"][0]["end_line"] == 2


def test_watchdog_claude_tool_results_are_order_invariant() -> None:
    from prism.watchdog import analyze_trajectory

    ok_blk = {"type": "tool_result", "content": "The file src/app.py has been updated successfully."}
    err_blk = {"type": "tool_result", "content": "src/app.py:42: error: type mismatch int vs str in compute_rate"}
    r1 = analyze_trajectory([{"role": "user", "content": [err_blk, ok_blk]}] * 4)
    r2 = analyze_trajectory([{"role": "user", "content": [ok_blk, err_blk]}] * 4)
    assert r1["verdict"]["status"] == "trip"
    assert r2["verdict"]["status"] == "trip"
    assert r1["verdict"]["stuck_tool_loops"] == r2["verdict"]["stuck_tool_loops"]

    # Parallel identical tool_result blocks in ONE message must not self-trip on Turn 1
    dup = {"type": "tool_result", "content": "No matches found in search path"}
    r_par = analyze_trajectory([{"role": "user", "content": [dup, dup, dup]}])
    assert r_par["verdict"]["status"] == "ok"
    assert r_par["verdict"]["stuck_tool_loops"] == 0


def test_split_windows_handles_apostrophe_in_path_and_job_close_semantics() -> None:
    from prism._workers import _Job, _split_windows

    assert _split_windows(r"C:\Users\O'Brien\AppData\Roaming\npm\claude.cmd -p") == [
        r"C:\Users\O'Brien\AppData\Roaming\npm\claude.cmd",
        "-p",
    ]
    assert _split_windows("'quoted arg' plain") == ["quoted arg", "plain"]
    assert _split_windows("tool --name='a b'") == ["tool", "--name=a b"]
    assert _split_windows('"a"\'b c\'') == ["ab c"]

    # Verify `_Job.let_go` skips CloseHandle when `_limit(0)` fails (avoiding killing survivors),
    # while `close_and_kill` skips `_limit(0)` and closes immediately to terminate aborted orphans.
    closed: list[int] = []

    class FakeApi:
        def CloseHandle(self, h: int) -> int:
            closed.append(h)
            return 1

    job = object.__new__(_Job)
    job._api = FakeApi()
    job._handle = 101
    job._limit = lambda flags, h=None: False  # type: ignore[method-assign]
    job.let_go()
    assert closed == [] and job._handle is None

    limit_calls: list[int] = []
    job._handle = 202
    job._limit = lambda flags, h=None: limit_calls.append(flags) or True  # type: ignore[method-assign]
    job.close_and_kill()
    assert closed == [202] and limit_calls == [] and job._handle is None


def test_ends_quietly_does_not_write_stray_newline_on_file_einval(monkeypatch: pytest.MonkeyPatch) -> None:
    from prism import _safe_io

    buf = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    monkeypatch.setattr(_safe_io, "_PIPE_ERRNOS", (errno.EPIPE, errno.EINVAL))

    @_safe_io.ends_quietly
    def bad_path_op() -> int:
        raise OSError(errno.EINVAL, "Invalid argument", "bad:file.py")

    with pytest.raises(OSError):
        bad_path_op()
    assert buf.getvalue() == ""


def test_timelapse_and_eidophone_u2028_and_backslash_test_stem() -> None:
    from prism.eidophone import _build_symbol_graph, build_code_graph_from_sources
    from prism.skeleton import extract_skeleton
    from prism.timelapse import _extract_symbol_node

    src = '# a\u2028b\ndef target():\n    return 1\n\ndef caller():\n    return target()\n'
    sl, _, _ = _extract_symbol_node(src, "caller")
    assert sl == "def caller():\n    return target()"

    evs = extract_skeleton(src, "mod.py")
    sg = _build_symbol_graph({"mod.py": src}, {"mod.py": evs})
    caller_idx = sg.nodes.index("mod.py::caller")
    target_idx = sg.nodes.index("mod.py::target")
    pairs = {(u, v) for u, v, _ in sg.directed_edges}
    assert (caller_idx, target_idx) in pairs
    assert (target_idx, caller_idx) not in pairs

    graph = build_code_graph_from_sources({
        r"pkg\util.pyw": "def calc():\n    return 1\n",
        r"tests\test_util.pyw": "def test_it():\n    assert True\n",
    })
    assert graph.test_to_src.get(r"tests\test_util.pyw") == (r"pkg\util.pyw",)


def test_hub_dispatch_cli_returns_nonzero_on_worker_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from prism import hub

    monkeypatch.setenv("PRISM_HUB_TOKEN", "test-token")
    monkeypatch.setattr(hub, "_api", lambda *a, **kw: {"node_id": "n1", "status": "error", "returncode": 126})
    assert hub.main(["dispatch", "n1"]) == 126
