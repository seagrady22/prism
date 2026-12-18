"""Offline smoke test and repeatable size comparison for Prism MCP packing.

Run with python3 scripts/check_lossless.py. Only temporary synthetic files are read.
"""
from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prism.id_codec import pack_fallback, unpack_fallback
from prism.mcp_server import PrismMCPServer
from prism.skeleton import estimate_tokens


def verify() -> None:
    texts = ("", "π\r\n\r\n", "4\nword\x1e", *(
        f"record {i:05d}\tready\n" for i in range(4096)
    ))
    before = sum(estimate_tokens(piece) for piece in texts)
    packet = pack_fallback(texts, optimize=True)
    assert unpack_fallback(packet) == texts
    print(f"Fallback text    {len(texts):,} exact matches    {before:,} to {estimate_tokens(packet):,} estimated tokens")

    with TemporaryDirectory() as root:
        path = Path(root)
        tiny = "# Hello π\r\n\r\n"
        (path / "tiny.md").write_bytes(tiny.encode())
        code = "".join(f"def item_{i}(): return {i}\n" for i in range(200))
        (path / "items.py").write_bytes(code.encode())
        server = PrismMCPServer(allowed_roots=[root])
        result = server.tool_prism_skeleton({"pack": "lossless", "paths": ["tiny.md", "items.py"]})
        assert result["fallback_files"] == ["tiny.md"]
        server = PrismMCPServer(allowed_roots=[root])
        packed = {"packed_ids": result["packed_ids"]}
        reply = server.tool_prism_hydrate(dict(packed, path="tiny.md"))
        assert reply["spans"][0]["source"] == tiny
        names = server.tool_prism_hydrate(dict(packed, path="items.py"))["event_ids"]
        assert len(names) == 200
        for n, name in enumerate(names):
            span = server.tool_prism_hydrate(dict(packed, path="items.py", event_ids=[name]))["spans"][0]
            assert span["source"] == f"def item_{n}(): return {n}"
        print(f"Mixed MCP packet    {len(names)} names and exact CRLF text recovered after restart")
        (path / "tiny.md").write_text("changed", encoding="utf-8")
        try:
            server.tool_prism_hydrate(dict(packed, path="tiny.md"))
        except ValueError as exc:
            assert "digest" in str(exc)
            print("Changed source rejected")
        else:
            raise AssertionError("A stale packet returned text")


if __name__ == "__main__":
    verify()
