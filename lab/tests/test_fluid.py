"""Unit tests for Prism Fluid — 2D Stable Fluids solver, repo telemetry, and ANSI ASCII renderers."""
from __future__ import annotations

import os
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from lab.fluid import (
    BAND_RESOLUTIONS,
    GLYPH_MODES,
    SCENES,
    FluidField,
    PrismFluidEngine,
    _enable_windows_ansi,
    _poll_key,
    render_fluid_frame,
    scan_repo_telemetry,
    strip_ansi,
)


def test_fluid_solver_is_stable_incompressible_and_respects_prism_obstacle():
    field = FluidField(width=64, height=24)
    field.add_prism_obstacle(cx_frac=0.35, cy_frac=0.50, size_frac=0.30)
    assert np.any(field.solid)

    for _ in range(40):
        field.splat(6.0, 12.0, radius=2.5, vx=4.0, vy=0.2, color=(255, 183, 3), strength=1.0)
        field.step(dt=0.45, vorticity=1.8)

    assert np.all(np.isfinite(field.u))
    assert np.all(np.isfinite(field.v))
    assert np.all(np.isfinite(field.rgb))
    # Inside solid glass prism must remain zero velocity & zero dye
    assert float(np.max(np.abs(field.u[field.solid]))) == 0.0
    assert float(np.max(np.abs(field.rgb[field.solid]))) == 0.0
    # Divergence stays tightly controlled by Jacobi projection
    assert field.mean_abs_divergence() < 0.25


def test_scan_repo_telemetry_reads_real_prism_layers_and_bins():
    repo_root = Path(__file__).resolve().parents[2]
    tel = scan_repo_telemetry(repo_root)

    assert tel.file_count >= 10
    assert tel.total_tokens > 5_000
    assert abs(sum(tel.optical_shares.values()) - 1.0) < 0.02
    assert tel.compression_ratio > 2.0
    assert tel.ducked_ratio > tel.compression_ratio
    assert len(tel.se_band_raw) == 12
    assert len(tel.crest_labels) >= 4
    assert tel.envelope_mass_compression > 1.3


def test_all_scenes_and_glyph_modes_render_exact_terminal_geometry():
    repo_root = Path(__file__).resolve().parents[2]
    tel = scan_repo_telemetry(repo_root)

    for scene in SCENES:
        for glyph in GLYPH_MODES:
            cols, rows = 84, 24
            eng = PrismFluidEngine(tel, width=cols, height=rows - 3, scene=scene, glyph_mode=glyph)
            for _ in range(8):
                eng.step()

            ansi_frame = render_fluid_frame(eng, cols=cols, rows=rows, color=True, fps=30.0)
            plain_lines = strip_ansi(ansi_frame).splitlines()
            assert len(plain_lines) == rows
            for ln in plain_lines:
                assert len(ln) == cols

            # Pure ASCII (--no-color) must emit zero escape codes
            ascii_frame = render_fluid_frame(eng, cols=cols, rows=rows, color=False, fps=30.0)
            assert "\x1b[" not in ascii_frame
            assert len(ascii_frame.splitlines()) == rows


def test_sidechain_kick_ducks_background_gain_and_boosts_key_energy():
    repo_root = Path(__file__).resolve().parents[2]
    tel = scan_repo_telemetry(repo_root)
    eng = PrismFluidEngine(tel, width=80, height=22, scene="sidechain", glyph_mode="flow")
    for _ in range(10):
        eng.step()

    assert eng.sidechain_gain_db == 0.0
    eng.trigger_sidechain_kick(strength=1.0)
    eng.step()

    assert eng.sidechain_env > 0.7
    assert eng.sidechain_gain_db < -8.0
    # After release ticks, background smoothly recovers
    for _ in range(28):
        eng.step()
    assert eng.sidechain_env < 0.1
    assert eng.sidechain_gain_db > -5.0


def test_prism_scene_renders_cleanly_at_4_7_and_12_band_resolutions():
    repo_root = Path(__file__).resolve().parents[2]
    tel = scan_repo_telemetry(repo_root)

    for res in BAND_RESOLUTIONS:
        cols, rows = 96, 28
        eng = PrismFluidEngine(tel, width=cols, height=rows - 2, scene="prism", band_resolution=res)
        for _ in range(25):
            eng.step()
        frame = render_fluid_frame(eng, cols=cols, rows=rows, color=True, fps=30.0)
        plain = strip_ansi(frame).splitlines()
        assert len(plain) == rows
        assert all(len(ln) == cols for ln in plain)
        joined = "\n".join(plain)
        assert f"PRISM-{res}" in joined
        if res == 12:
            assert "p2" in joined and "p37 ERR" in joined
        elif res == 7:
            assert "BLUE" in joined and "ORANGE" in joined and "GREEN" in joined


@pytest.mark.skipif(os.name != "nt", reason="the keys of a Windows console")
def test_the_live_demo_reads_keys_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """select takes only sockets there, so the demo ended at its first frame."""
    import msvcrt

    keys = list("m\xe0Kq\x00")  # arrow/function prefixes are never returned bare
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr(msvcrt, "kbhit", lambda: bool(keys))
    monkeypatch.setattr(msvcrt, "getwch", lambda: keys.pop(0))
    assert [_poll_key() for _ in range(5)] == ["m", None, "q", None, None]


def test_enable_windows_ansi_preserves_existing_mode_and_guards_invalid_handle(monkeypatch: pytest.MonkeyPatch) -> None:
    import ctypes

    calls: list[tuple[int, int]] = []

    def make_kernel32(handle_val: int | None, cur_mode: int, get_ok: int = 1):
        def get_std_handle(_which: int):
            return handle_val

        def get_console_mode(_h, ptr):
            if get_ok:
                ptr._obj.value = cur_mode
            return get_ok

        def set_console_mode(h, new_mode: int):
            calls.append((h, new_mode))
            return 1

        return SimpleNamespace(
            GetStdHandle=get_std_handle,
            GetConsoleMode=get_console_mode,
            SetConsoleMode=set_console_mode,
        )

    # Preserves existing bits (0x000B) while OR-ing ENABLE_VIRTUAL_TERMINAL_PROCESSING (0x0004)
    monkeypatch.setattr(ctypes, "WinDLL", lambda _name: make_kernel32(42, 0x000B), raising=False)
    assert _enable_windows_ansi() is True
    assert calls == [(42, 0x000F)]

    # Invalid handle (-1) or failed GetConsoleMode does not call SetConsoleMode
    calls.clear()
    monkeypatch.setattr(ctypes, "WinDLL", lambda _name: make_kernel32(ctypes.c_void_p(-1).value, 0x0003), raising=False)
    assert _enable_windows_ansi() is False
    assert calls == []

    monkeypatch.setattr(ctypes, "WinDLL", lambda _name: make_kernel32(42, 0x0003, get_ok=0), raising=False)
    assert _enable_windows_ansi() is False
    assert calls == []
