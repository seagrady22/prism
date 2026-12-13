"""Unit tests for Prism Digital Synthesis & FX (Granular, FM, 2-Hop Reverb, Phaser, Delay Tap)."""
from __future__ import annotations

from pathlib import Path

from prism.mcp_server import PrismMCPServer


def test_granular_cloud_slices_dedupes_and_packs_across_many_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    # Create 12 large files; only 3 contain real DST/timezone logic (2 with identical helper!)
    dup_block = (
        "def fold_dst_gap(ts: int, tz_offset: int) -> int:\n"
        "    if tz_offset == -25200:\n"
        "        return ts + 3600\n"
        "    return ts\n"
    )
    filler = "\n".join([f"def routine_calc_{k}(x: float) -> float:\n    return x * {k + 1}.25\n" for k in range(30)])
    for i in range(12):
        body = filler
        if i in (2, 7):
            body = filler[:400] + "\n\n" + dup_block + "\n\n" + filler[400:]
        elif i == 10:
            body = filler[:300] + "\n\ndef detect_spring_forward(tz_offset: int) -> bool:\n    return tz_offset == -25200\n\n" + filler[300:]
        (repo / "pkg" / f"mod_{i:02d}.py").write_text(body, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    paths = [f"pkg/mod_{i:02d}.py" for i in range(12)]
    res = srv.tool_prism_packet({"paths": paths, "task": "fold_dst_gap tz_offset spring_forward", "mode": "granular", "budget_tokens": 1200})
    assert res["ok"] is True
    assert res["mode"] == "granular"
    assert res["packet_tokens"] <= 1250
    assert res["compression_ratio"] >= 10.0
    assert res["deduped_grains"] >= 1
    assert "fold_dst_gap" in res["packet"]
    assert "detect_spring_forward" in res["packet"]
    assert "+1 dupes:" in res["packet"]
    assert len(res["files_hit"]) <= 3


def test_fm_traceback_modulator_reverb_halo_and_phaser_ordering(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    # 3-hop call chain: entry -> mid_calc -> leaf_fault (plus unrelated noise)
    noise = "\n\n".join([f"def noise_helper_{i}(v: int) -> int:\n    return v + {i}\n" for i in range(16)])
    (repo / "src" / "leaf.py").write_text(
        f"{noise}\n\n"
        "def leaf_fault(x: int) -> float:\n"
        "    if x == 0:\n"
        "        raise ZeroDivisionError('bad divisor')\n"
        "    return 100.0 / x\n",
        encoding="utf-8",
    )
    (repo / "src" / "mid.py").write_text(
        "from src.leaf import leaf_fault\n\n"
        "def mid_calc(x: int) -> float:\n"
        "    return leaf_fault(x) * 2.0\n\n"
        f"{noise}\n",
        encoding="utf-8",
    )
    (repo / "src" / "entry.py").write_text(
        "from src.mid import mid_calc\n\n"
        "def top_entry(x: int) -> float:\n"
        "    return mid_calc(x) + 1.0\n\n"
        f"{noise}\n",
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    tb_task = 'Traceback: File "src/leaf.py", line 51, in leaf_fault -> ZeroDivisionError'
    pkt = srv.tool_prism_packet({"paths": ["src/entry.py", "src/mid.py", "src/leaf.py"], "task": tb_task, "budget_tokens": 2500})
    assert pkt["ok"] is True
    fx = pkt.get("fx", {})
    assert any("leaf" in s for s in fx.get("fm_signals", []))
    assert fx.get("reverb_halo", {}).get("hop1", 0) >= 1
    assert fx.get("phaser_ordered") is True
    # Phaser places the FM-modulated faulting function BEFORE unrelated noise_helper addrs!
    pos_fault = pkt["packet"].find("src/leaf.py::leaf_fault")
    pos_noise = pkt["packet"].find("noise_helper_0")
    assert pos_fault != -1 and pos_noise != -1 and pos_fault < pos_noise


def test_session_delay_tap_line_fires_every_4_turns_without_busting_prefix(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "core.py").write_text(
        "\n\n".join([f"def worker_{i}(n: int) -> int:\n    return n * {i + 1}\n" for i in range(12)]),
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(repo)])
    s1 = srv.tool_prism_session({"op": "start", "session_id": "delay_demo", "paths": ["core.py"], "task": "enforce -ffp-contract=off"})
    prefix_sha = s1["prefix_sha256"]

    # Turns 2 & 3: no delay tap yet
    d2 = srv.tool_prism_session({"op": "delta", "session_id": "delay_demo", "note": "turn 2"})
    d3 = srv.tool_prism_session({"op": "delta", "session_id": "delay_demo", "note": "turn 3"})
    assert d2["delay_tap_fired"] is False and d3["delay_tap_fired"] is False

    # Turn 4 (D=4): Delay Tap fires automatically with <= 25-tok Turn-1 echo AND prefix stays 100% intact!
    d4 = srv.tool_prism_session({"op": "delta", "session_id": "delay_demo", "note": "turn 4"})
    assert d4["turn_index"] == 4
    assert d4["prefix_intact"] is True
    assert d4["prefix_sha256"] == prefix_sha
    assert d4["delay_tap_fired"] is True
    assert "@delay_tap[D=4, turn=4," in d4["delta_text"]
    assert "enforce -ffp-contract=off" in d4["delta_text"]
