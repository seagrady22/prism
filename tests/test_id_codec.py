"""Reversible identifier blocks and their two MCP entry points."""
import base64
import hashlib
import random
import zlib
from pathlib import Path

import pytest

from prism.id_codec import (
    decode_records, encode_records, pack_ids, pack_text, unpack_ids, unpack_text,
)
from prism.mcp_server import PrismMCPServer


def test_previous_index_and_run_followed_by_prefix():
    legacy = "!src/a.py\n~4,2,::f10\n^4,oo\n\x1e*^4,b.py\n0\n"
    names = ("::f10", "::f12", "::f14", "::f16", "::f1oo")
    assert list(decode_records(legacy)) == [("src/a.py", names), ("src/b.py", names)]


@pytest.mark.parametrize("dense", [False, True])
def test_arbitrary_identifiers_numeric_runs_and_escapes(dense):
    rng = random.Random(171)
    alphabet = "α🪐é\r\t\x00=^@~!#*:\\,\x1b\x1e0123456789"
    ids = ("^", "=q", "~1", "#你好", "::a0", "::a01", "::a012") + tuple(
        "".join(rng.choices(alphabet, k=14)) for _ in range(100)
    )
    seq = tuple(f"::Class.function{i}" for i in range(500, 0, -2))
    rows = [("^directory/α.py", ids), ("^directory/b.py", ids), ("A\x1br\x1e", seq)]
    raw = encode_records(rows)
    assert "~250,-2," in raw and "\x1e*" in raw
    packet = pack_ids(rows, dense=dense)
    assert list(unpack_ids(packet)) == rows
    assert unpack_text(packet) == raw
    assert packet == pack_ids(rows, dense=dense)


@pytest.mark.parametrize("raw", [
    "!", "@f\na", "*a\n0\n", "!a\n^10,x\n", "!a\n~123456789,1,::b1\n",
    "!a\n~3,1,word\n", "@a\nx\n\x1e*^8,q\n0\n", "x\na\n",
])
def test_bad_records_rejected(raw):
    with pytest.raises(ValueError):
        list(decode_records(raw))


def test_limits_count_references_and_expansion():
    rows = [("file1", ("prefixA", "prefixB")), ("file2", ("prefixA", "prefixB"))]
    packet = pack_ids(rows)
    with pytest.raises(ValueError):
        list(unpack_ids(packet, max_ids=3))
    with pytest.raises(ValueError):
        list(unpack_ids(packet, max_bytes=30))
    for dense in (False, True):
        wire = pack_text("abc" * 8000, dense=dense)
        with pytest.raises(ValueError):
            unpack_text(wire, max_size=1024)
        with pytest.raises(ValueError):
            unpack_text(wire[:2] + ("00000000" if wire[2:10] != "00000000" else "aaaaaaaa") + wire[10:])
    raw = b"@f\n::x\n"
    bad = f"P1{zlib.crc32(raw):08x}z" + base64.b85encode(zlib.compress(raw) + b"junk").decode()
    with pytest.raises(ValueError):
        unpack_text(bad)


def invoke(server, name, **kwargs):
    return server.handle_message({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "prism_" + name, "arguments": kwargs},
    })["result"]


@pytest.mark.parametrize("mode", ["fast", "dense"])
def test_server_stateless_exact_lookups_and_staleness(tmp_path: Path, mode):
    import json
    for label in ("a.py", "b.py"):
        (tmp_path / label).write_text(f"def shared():\n    return {label!r}\n")
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    reply = invoke(server, "skeleton", paths=["a.py", "b.py"], pack=mode)
    data = json.loads(reply["content"][0]["text"])
    assert data["ok"] and data["counts"] == [1, 1]
    packet = data["packed_ids"]
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    args = {"path": "b.py", "packed_ids": packet}
    assert server.tool_prism_hydrate(args)["event_ids"] == ["::shared"]
    for key in ("::shared", "@1"):
        res = invoke(server, "hydrate", **args, event_ids=[key])
        value = json.loads(res["content"][0]["text"])
        assert value["spans"][0]["source"] == "def shared():\n    return 'b.py'"
    for key in ("::share", "@0", "@2", "shared"):
        with pytest.raises(ValueError):
            server.tool_prism_hydrate(dict(args, event_ids=[key]))
    with pytest.raises(ValueError):
        server.tool_prism_hydrate(dict(args, lines=["1"]))
    (tmp_path / "b.py").write_text("def shared():\n    return 'modified'\n")
    with pytest.raises(ValueError, match="digest"):
        server.tool_prism_hydrate(args)
    assert server.tool_prism_hydrate({"path": "b.py", "event_ids": ["shared"]})["ok"]


def test_bound_to_selected_path_and_current_names(tmp_path: Path):
    text = "def visible():\n    return 1\n"
    for n in ("a.py", "b.py"):
        (tmp_path / n).write_bytes(text.encode("utf-8"))
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    packet = srv.tool_prism_skeleton({"paths": ["a.py"], "pack": "dense"})["packed_ids"]
    with pytest.raises(ValueError, match="path"):
        srv.tool_prism_hydrate({"path": "b.py", "packed_ids": packet})
    bad = pack_ids([("a.py", (hashlib.sha256(text.encode()).hexdigest(), "::wrong"))])
    with pytest.raises(ValueError, match="list changed"):
        srv.tool_prism_hydrate({"path": "a.py", "packed_ids": bad})
    with pytest.raises(ValueError):
        srv.tool_prism_hydrate({"path": "../file.py", "packed_ids": packet})
    with pytest.raises(ValueError):
        srv.tool_prism_skeleton({"paths": ["a.py"], "pack": "unknown"})
    with pytest.raises(ValueError):
        srv.tool_prism_skeleton({"paths": ["a.py"], "pack": "fast", "task": "filter"})


def test_packet_never_truncated(tmp_path: Path):
    p = tmp_path / "many.py"
    p.write_text("".join(f"def f_{i*i:x}(): return {i}\n" for i in range(400)))
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    with pytest.raises(ValueError, match="max_tokens"):
        srv.tool_prism_skeleton({"paths": ["many.py"], "pack": "fast", "max_tokens": 64})
    assert "packed_ids" not in srv.tool_prism_skeleton({"paths": ["many.py"]})


def test_ambiguous_names_refuse_packing(tmp_path: Path):
    from dataclasses import replace
    from prism.mcp_server import _packed_names
    from prism.skeleton import extract_skeleton

    event = extract_skeleton("def f(): return 1\n", "a.py")[0]
    with pytest.raises(ValueError, match="ambiguous"):
        _packed_names([event, replace(event, start_line=9, end_line=9)])


def test_two_roots_with_the_same_relative_path(tmp_path: Path):
    roots = [tmp_path / "alpha", tmp_path / "beta"]
    for root in roots:
        root.mkdir()
        (root / "shared.py").write_text(f"def f(): return '{root.name}'\n")
    server = PrismMCPServer(allowed_roots=[str(root) for root in roots])
    paths = ["alpha/shared.py", "beta/shared.py"]
    packet = server.tool_prism_skeleton({"paths": paths, "pack": "dense"})["packed_ids"]
    for root, path in zip(roots, paths):
        result = server.tool_prism_hydrate({"path": path, "packed_ids": packet, "event_ids": ["::f"]})
        assert result["spans"][0]["source"] == f"def f(): return '{root.name}'"


def test_packing_never_overrides_blind(tmp_path: Path):
    (tmp_path / "a.py").write_text("def example(): return 1\n")
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    with pytest.raises(ValueError, match="blind"):
        server.tool_prism_skeleton({"paths": ["a.py"], "pack": "dense", "blind": True})


@pytest.mark.parametrize("optimize", [False, True])
def test_lossless_fallback_frames(optimize):
    from prism.id_codec import pack_fallback, unpack_fallback

    pieces = ("", "\n\r\n", "\r", "∞ 🪐\x00\x1b\x1e", "12\n!@^\n", "abc" * 2000, "")
    packet = pack_fallback(pieces, optimize=optimize)
    assert packet.startswith("PF")
    assert unpack_fallback(packet) == pieces
    with pytest.raises(ValueError):
        unpack_fallback(packet, max_pieces=len(pieces) - 1)
    with pytest.raises(ValueError):
        unpack_fallback(packet, max_size=1024)
    with pytest.raises(ValueError):
        unpack_fallback(packet[:-3])
    with pytest.raises(ValueError):
        pack_fallback([])


@pytest.mark.parametrize("malformed", ["4\nabc", "-1\nx", "00x\na", "1\nx2", "100000000000\n"])
def test_lossless_invalid_lengths(malformed):
    from prism.id_codec import unpack_fallback

    with pytest.raises(ValueError):
        unpack_fallback("PF" + pack_text(malformed)[2:])


def test_mixed_bundle_rejects_unlinked_fallbacks():
    from prism.id_codec import pack_files, pack_fallback, unpack_files

    h = "0" * 64
    records = [("a", h, ("::fn",)), ("b", h, ""), ("c", h, "a\r\nb")]
    assert unpack_files(pack_files(records)) == {p: (sha, value) for p, sha, value in records}
    with pytest.raises(ValueError):
        pack_files(records + records)
    with pytest.raises(ValueError):
        unpack_files(pack_files(records), max_files=2)
    for pieces in [[encode_records([("a", (h,))])],
                   [encode_records([("b", (h, "::x"))]), "orphan"]]:
        with pytest.raises(ValueError):
            unpack_files(pack_fallback(pieces))


def test_lossless_roundtrip_on_new_server_and_line_ranges(tmp_path: Path):
    import json

    src = "def example():\r\n    return 'π'\r\n\r\n"
    (tmp_path / "a.py").write_bytes(src.encode())
    (tmp_path / "empty.py").write_bytes(b"")
    (tmp_path / "b.py").write_text("def shared():\n    return 123\n" + "# abcdef\n" * 400)
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    paths = ["a.py", "empty.py", "b.py"]
    result = invoke(server, "skeleton", paths=paths, pack="lossless")
    packed = json.loads(result["content"][0]["text"])
    assert packed["fallback_files"] == paths[:2]
    assert packed["counts"] == [0, 0, 1]
    packet = packed["packed_ids"]
    assert packet.startswith("PF")
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    args = {"path": "a.py", "packed_ids": packet}
    span = server.tool_prism_hydrate(args)["spans"][0]
    assert (span["source"], span["end_line"]) == (src, 3)
    line = server.tool_prism_hydrate(dict(args, lines=["2"]))["spans"][0]
    assert line["source"] == "    return 'π'\r\n"
    empty_span = server.tool_prism_hydrate(dict(args, path="empty.py"))["spans"][0]
    assert (empty_span["source"], empty_span["start_line"], empty_span["end_line"]) == ("", 0, 0)
    assert server.tool_prism_hydrate(dict(args, event_ids=["::example"]))["spans"]
    other = dict(args, path="b.py")
    assert server.tool_prism_hydrate(other)["event_ids"] == ["::shared"]
    assert "return 123" in server.tool_prism_hydrate(dict(other, event_ids=["@1"]))["spans"][0]["source"]
    with pytest.raises(ValueError):
        server.tool_prism_hydrate(dict(other, lines=["2"]))
    with pytest.raises(ValueError):
        server.tool_prism_hydrate(dict(args, event_ids=["@1"], lines=["2"]))
    (tmp_path / "a.py").write_text(src.replace("π", "changed"))
    with pytest.raises(ValueError, match="digest"):
        server.tool_prism_hydrate(args)


def test_duplicate_id_falls_back_only_when_requested(tmp_path: Path, monkeypatch):
    src = "def f(): return 123\n"
    (tmp_path / "a.py").write_bytes(src.encode("utf-8"))
    server = PrismMCPServer(allowed_roots=[str(tmp_path)])
    event = server._extract_cached_events(src, "a.py")[0]
    monkeypatch.setattr(server, "_extract_cached_events", lambda *args: (event, event))
    opts = {"paths": ["a.py"], "passthrough_below_tokens": 0}
    with pytest.raises(ValueError, match="ambiguous"):
        server.tool_prism_skeleton(dict(opts, pack="dense"))
    bundle = server.tool_prism_skeleton(dict(opts, pack="lossless"))
    assert bundle["fallback_files"] == ["a.py"]
    args = {"path": "a.py", "packed_ids": bundle["packed_ids"]}
    assert server.tool_prism_hydrate(args)["spans"][0]["source"] == src
    with pytest.raises(ValueError, match="ambiguous"):
        server.tool_prism_hydrate(dict(args, event_ids=["::f"]))


def test_fallback_validates_against_source_and_keeps_guards(tmp_path: Path):
    from prism.id_codec import pack_files

    src = " " * 20000
    (tmp_path / "empty.py").write_text(src)
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    bundle = srv.tool_prism_skeleton({"paths": ["empty.py"], "pack": "lossless",
                                     "passthrough_below_tokens": 6000})
    args = {"path": "empty.py", "packed_ids": bundle["packed_ids"]}
    assert srv.tool_prism_hydrate(args)["guarded_containers"]
    assert srv.tool_prism_hydrate(dict(args, allow_large=True))["spans"][0]["source"] == src
    sha = hashlib.sha256(src.encode()).hexdigest()
    altered = pack_files([("empty.py", sha, "different")])
    with pytest.raises(ValueError, match="does not match"):
        srv.tool_prism_hydrate(dict(args, packed_ids=altered))
    with pytest.raises(ValueError):
        srv.tool_prism_hydrate(dict(args, path="../other.py"))
    with pytest.raises(ValueError):
        srv.tool_prism_skeleton({"paths": ["empty.py"], "pack": "lossless", "blind": True})


def test_codec_no_deprecation_warnings_and_streaming_limit():
    import tracemalloc
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        packet = pack_ids([("src/alpha.py", ("fn_alpha", "fn_alphanumeric"))])
        assert list(unpack_ids(packet)) == [("src/alpha.py", ("fn_alpha", "fn_alphanumeric"))]

    many_lines = "@a\n" + ("ab\n" * 200_000)
    many_records = "\x1e".join(["@a\nx\n"] * 200_000)
    for payload in (many_lines, many_records):
        tracemalloc.start()
        try:
            with pytest.raises(ValueError):
                list(decode_records(payload, max_ids=1))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 2 << 20
