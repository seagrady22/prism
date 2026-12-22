"""Prism Fluid — Live Truecolor ASCII Fluid Lab for Token Spectroscopy (4 / 7 / 12 Bands),
12-Band Liquid Compression, Sidechain Ducking & Cross-Bin Enveloping (Pure NumPy + Stdlib).

Combines physical liquid conservation, Endoh-style melting source text, shallow-water
surface wave dynamics, and an optional 2D Stable Fluids Navier-Stokes solver (`FluidField`)
so every droplet, meniscus, piston, and water level maps 1-to-1 to Prism's math:

  1. `prism`     — Melting Code Prism at selectable spectral resolution (`--bands 4|7|12`
                   or live hotkey `b`):
                     *  4 bands: Classic Optical (Violet, Cyan, Amber, Red)
                     *  7 bands: ROYGBIV Optical (Violet, Blue, Cyan, Green, Amber, Orange, Red)
                     * 12 bands: 12-Pole Semantic Prime Basis (`ENT`..`ERR`, primes `2..37`,
                                 rendered as a 4-Triad x 3-Pole chamber matrix!)
                   Real tokenized code from your repo (or JSON logs with an error burst,
                   or shuffled white gas) liquefies at the glass wedge and splashes into
                   live shallow-water basins with floating condensed tokens.
  2. `mixer`     — 12-Band Liquid Vessels + LLM Context Tank (6 Major <-> 6 Minor pairs,
                   physical multiband limiter pistons `====`, ADSR pumping, hydration).
  3. `sidechain` — Sidechain Ducking Chamber: key transient surges to full lossless height
                   while all 11 competing cylinders physically drain to stub/addr puddles.
  4. `envelope`  — Wave-Tank Cross-Bin Enveloping: overflowing Flat Sum (`A + B`, 2.00x)
                   vs low-pass sculpted `Env(DOMAIN) * VIEW` (1.69x less mass + cyan sidebands).

Usage:
    python3 -m lab.fluid --repo . --scene prism --bands 4
    python3 -m lab.fluid --repo . --scene prism --bands 7
    python3 -m lab.fluid --repo . --scene prism --bands 12
    python3 -m lab.fluid --repo . --scene mixer
    python3 -m lab.fluid --repo . --scene envelope
"""
from __future__ import annotations

import argparse
import math
import os
import re
import select
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np

from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    multiband_compress_bands,
)
from lab.envelope import (
    PRESET_ENVELOPES,
    cross_envelop_signal,
    sample_adsr,
    sidechain_duck_bands,
)
from lab.rationals import BASE_PRIMES
from prism.skeleton import (
    CompressedSkeleton,
    SkeletonEvent,
    compress_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
)
from lab.spectrum import (
    BAND_SCHEMES,
    ReworkRiskReport,
    assess_slice_rework_risk,
    classify_bands,
    extract_phase_chords,
    octave_spectrum,
    tokenize,
)

__all__ = [
    "OPTICAL_BAND_RGB",
    "SE_BAND_RGB",
    "SE_BAND_SHORT",
    "POLE_BAND_RGB",
    "SCENES",
    "GLYPH_MODES",
    "MATTER_PHASES",
    "BAND_RESOLUTIONS",
    "RepoTelemetry",
    "TokenTracer",
    "FluidField",
    "PrismFluidEngine",
    "scan_repo_telemetry",
    "render_fluid_frame",
    "strip_ansi",
    "main",
]

SCENES: tuple[str, ...] = ("prism", "mixer", "sidechain", "envelope")
GLYPH_MODES: tuple[str, ...] = ("chamber", "flow", "halfblock")
MATTER_PHASES: tuple[str, ...] = ("cloud", "crystal", "gas")
BAND_RESOLUTIONS: tuple[int, ...] = (4, 7, 12)

#: Display order (high energy top -> low energy bottom) for 4-band and 7-band optical prisms.
OPTICAL_DISPLAY_ORDER: dict[int, tuple[str, ...]] = {
    4:  ("violet", "cyan", "amber", "red"),
    7:  ("violet", "blue", "cyan", "green", "amber", "orange", "red"),
    12: BAND_SCHEMES[12],  # 4 triads x 3 poles: Being / Change / Relation / Quality
}

OPTICAL_BAND_RGB: dict[str, tuple[int, int, int]] = {
    "white":  (242, 246, 255),
    "violet": (186, 114, 255),
    "blue":   (82, 148, 255),
    "cyan":   (0, 229, 255),
    "green":  (52, 211, 153),
    "amber":  (250, 204, 21),
    "orange": (251, 146, 60),
    "red":    (255, 82, 114),
}

OPTICAL_LABELS: dict[str, str] = {
    "violet": "VIOLET Concepts",
    "blue":   "BLUE   Actions ",
    "cyan":   "CYAN   Types   ",
    "green":  "GREEN  Literals",
    "amber":  "AMBER  Keywords",
    "orange": "ORANGE Ops     ",
    "red":    "RED    Layout  ",
}

OPTICAL_LABELS_4: dict[str, str] = {
    "violet": "VIOLET Concepts",
    "cyan":   "CYAN   Literals",
    "amber":  "AMBER  Keywords",
    "red":    "RED    Syntax  ",
}

#: 12-Pole Semantic Prime palette (4 Triads x 3 Poles: Being / Change / Relation / Quality).
POLE_BAND_RGB: dict[str, tuple[int, int, int]] = {
    "ENT": (100, 181, 246),
    "SET": (79, 134, 247),
    "BND": (129, 140, 248),
    "GEN": (52, 211, 153),
    "TRN": (34, 211, 238),
    "END": (251, 113, 133),
    "LNK": (192, 132, 252),
    "SEP": (251, 146, 60),
    "ORD": (250, 204, 21),
    "MAG": (163, 230, 53),
    "TRU": (74, 222, 128),
    "ERR": (244, 63, 94),
}

SE_BAND_RGB: dict[str, tuple[int, int, int]] = {
    "MODEL":       (76, 154, 255),
    "TYPES":       (148, 226, 250),
    "CONTROLLER":  (247, 134, 24),
    "CONTRACT":    (253, 198, 86),
    "VIEW":        (242, 76, 120),
    "INTERACTION": (255, 162, 188),
    "INTEGRATION": (12, 214, 162),
    "UNIT":        (145, 250, 206),
    "DOMAIN":      (164, 92, 232),
    "ARCH":        (208, 184, 255),
    "PROCESS":     (148, 162, 184),
    "DEVOPS":      (236, 66, 80),
}

SE_BAND_SHORT: dict[str, str] = {
    "MODEL": "MODL",
    "TYPES": "TYPE",
    "CONTROLLER": "CTRL",
    "CONTRACT": "CNTR",
    "VIEW": "VIEW",
    "INTERACTION": "UI/X",
    "INTEGRATION": "INTG",
    "UNIT": "UNIT",
    "DOMAIN": "DOMN",
    "ARCH": "ARCH",
    "PROCESS": "PROC",
    "DEVOPS": "DOPS",
}

_FALLBACK_SE_RAW: dict[str, int] = {
    "MODEL": 14_000,
    "TYPES": 2_600,
    "CONTROLLER": 9_500,
    "CONTRACT": 2_800,
    "VIEW": 7_200,
    "INTERACTION": 18_000,
    "INTEGRATION": 12_000,
    "UNIT": 4_200,
    "DOMAIN": 8_000,
    "ARCH": 15_000,
    "PROCESS": 16_000,
    "DEVOPS": 24_000,
}

_LOG_NORMAL_RAW: tuple[str, ...] = (
    '{"ts":1041,"lvl":"INFO","ms":12,"ok":true}',
    '{"ts":1042,"lvl":"INFO","ms":11,"ok":true}',
    '{"ts":1043,"lvl":"INFO","ms":13,"ok":true}',
)

_LOG_ERROR_RAW: tuple[str, ...] = (
    '{"ts":1045,"FATAL":"OOM_DEADLOCK","wal":"corrupt"}',
    '{"ts":1046,"PANIC":"lease_expired","retry":99}',
    '{"ts":1047,"ERROR":"checksum_fail","shard":7}',
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes for deterministic width/content assertions."""
    return _ANSI_RE.sub("", text)


def _band_rgb(band: str) -> tuple[int, int, int]:
    return OPTICAL_BAND_RGB.get(band) or POLE_BAND_RGB.get(band) or SE_BAND_RGB.get(band) or (220, 230, 245)


# --------------------------------------------------------- Real Repo Telemetry


@dataclass(frozen=True)
class RepoTelemetry:
    """Real Prism measurements extracted locally from a repository on CPU."""

    repo_name: str
    file_count: int
    total_tokens: int
    optical_shares: Mapping[str, float]
    band_shares_by_res: Mapping[int, Mapping[str, float]]
    violet_low_coherence: float
    red_bragg_coherence: float
    raw_total_tokens: int
    compressed_total_tokens: int
    compression_ratio: float
    ducked_total_tokens: int
    ducked_ratio: float
    se_band_raw: Mapping[str, int]
    se_band_compressed: Mapping[str, int]
    se_band_gain: Mapping[str, float]
    sidechain_key_id: str
    sidechain_key_band: str
    crest_labels: tuple[tuple[str, str], ...]
    chord_tokens: tuple[str, ...]
    sample_code_by_res: Mapping[int, tuple[tuple[tuple[str, str], ...], ...]]
    log_normal_by_res: Mapping[int, tuple[tuple[tuple[str, str], ...], ...]]
    log_error_by_res: Mapping[int, tuple[tuple[tuple[str, str], ...], ...]]
    envelope_contour: tuple[float, ...]
    envelope_mass_compression: float
    envelope_sideband_novelty: float
    rework_ratio: float = 0.0
    rework_tier: str = "low"
    rework_prob: float = 0.20
    recommended_preset: str = "lean_pocket"


def _classify_raw_lines(raw_lines: Sequence[str], resolution: int) -> tuple[tuple[tuple[str, str], ...], ...]:
    """Tokenize and classify raw source/log lines via `prism.spectrum.classify_bands(resolution=...)`."""
    snippet = "\n".join(raw_lines)
    toks = tokenize(snippet)
    bands, _ = classify_bands(toks, resolution=resolution)
    grouped: list[list[tuple[str, str]]] = []
    cur: list[tuple[str, str]] = []
    for tok, b in zip(toks, bands):
        if tok.startswith("\n"):
            if cur:
                grouped.append(cur)
                cur = []
        else:
            cur.append((tok, b))
    if cur:
        grouped.append(cur)
    return tuple(tuple(ln[:16]) for ln in grouped if ln)


def _extract_code_lines(source: str, max_lines: int = 22) -> list[str]:
    raw_lines = [ln for ln in source.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    start = 0
    for idx, ln in enumerate(raw_lines):
        if ln.startswith("def sidechain") or ln.startswith("def "):
            start = idx
            if "sidechain" in ln:
                break
    chosen = raw_lines[start : start + max_lines]
    return chosen if chosen else raw_lines[:max_lines]


def scan_repo_telemetry(repo_root: Path | None = None, *, max_files: int = 40) -> RepoTelemetry:
    """Run Prism's real tokenizer, 4/7/12-band spectroscopy, AST/heading skeleton, multiband
    compressor, and cross-bin envelope analyzer on `repo_root` (zero LLM, millisecond CPU)."""
    root = (repo_root or Path.cwd()).resolve()
    candidates: list[Path] = []
    if root.is_dir():
        for pattern in ("prism/*.py", "src/**/*.py", "*.py", "docs/*.md", "notes/*.md", "tests/*.py", "README.md"):
            for p in sorted(root.glob(pattern)):
                if p.is_file() and p not in candidates and ".venv" not in p.parts:
                    candidates.append(p)
                if len(candidates) >= max_files:
                    break
            if len(candidates) >= max_files:
                break

    all_tokens: list[str] = []
    events: list[SkeletonEvent] = []
    sources_map: dict[str, str] = {}
    sample_py_source = ""
    for p in candidates:
        try:
            rel = str(p.relative_to(root)).replace("\\", "/")
        except ValueError:
            rel = p.name
        txt = p.read_text(encoding="utf-8", errors="replace")
        sources_map[rel] = txt
        all_tokens.extend(tokenize(txt))
        if p.suffix == ".py":
            events.extend(extract_python_skeleton(txt, rel))
            if not sample_py_source or p.name == "envelope.py":
                sample_py_source = txt
        elif p.suffix == ".md":
            events.extend(extract_markdown_skeleton(txt, rel))

    if len(all_tokens) < 64:
        sample_py_source = (
            "def sidechain_compress(key, target, threshold=0.25, ratio=6.0):\n"
            "    over = max(0.0, key - threshold)\n"
            "    gain = 1.0 / (1.0 + ratio * over)\n"
            "    return target * gain\n"
        ) * 8
        all_tokens = tokenize(sample_py_source)
        events = list(extract_python_skeleton(sample_py_source, "sample.py"))

    tot = max(1, len(all_tokens))
    band_shares_by_res: dict[int, dict[str, float]] = {}
    for res in BAND_RESOLUTIONS:
        bs, _ = classify_bands(all_tokens, resolution=res)
        bc = Counter(bs)
        band_shares_by_res[res] = {b: round(bc.get(b, 0) / tot, 4) for b in BAND_SCHEMES[res]}

    optical_shares = band_shares_by_res[4]

    sample_toks = all_tokens[:12_000]
    spec = octave_spectrum(sample_toks)
    v_spec = spec.get("violet", {})
    r_spec = spec.get("red", {})
    v_vals = [float(x) for x in (v_spec.get("128-512"), v_spec.get("512+")) if isinstance(x, (int, float))]
    r_vals = [float(x) for x in (r_spec.get("128-512"), r_spec.get("512+")) if isinstance(x, (int, float))]
    violet_coh = round(sum(v_vals) / max(1, len(v_vals)), 2) if v_vals else 1.8
    red_coh = round(sum(r_vals) / max(1, len(r_vals)), 2) if r_vals else 3.2

    chords = extract_phase_chords(sample_toks, min_count=4, min_low_ratio=2.0)
    chord_toks: list[str] = []
    for ch in chords:
        for m in ch.get("members", [])[:3]:
            tok = str(m["token"])
            if 3 <= len(tok) <= 14 and tok not in chord_toks:
                chord_toks.append(tok)
    if not chord_toks:
        chord_toks = ["prism", "spectrum", "envelope", "sidechain", "hydrate", "skeleton", "multiband"]

    key_ev: SkeletonEvent | None = None
    for ev in events:
        if "sidechain" in ev.event_id:
            key_ev = ev
            break
    if key_ev is None and events:
        key_ev = max(events, key=lambda e: e.novelty_crest)
    key_id = key_ev.event_id if key_ev else "prism/envelope.py::sidechain_compress_signal"
    key_band = key_ev.band if key_ev else "MODEL"

    comp: CompressedSkeleton = compress_skeleton(events)
    ducked: CompressedSkeleton = compress_skeleton(events, sidechain_key_ids=(key_id,)) if events else comp

    se_raw: dict[str, int] = {}
    for b in SE_BIN_KEYS:
        measured = int(comp.per_band_raw.get(b, 0))
        se_raw[b] = measured if measured > 0 else _FALLBACK_SE_RAW[b]
    mb_all = multiband_compress_bands(se_raw, rack=DEFAULT_MULTIBAND_RACK)

    top_events = sorted(
        events,
        key=lambda e: (0 if e.kind != "heading" else 1, -e.novelty_crest, -e.raw_tokens),
    )[:24]
    crest_labels: list[tuple[str, str]] = []
    seen_lbls: set[str] = set()
    for ev in top_events:
        raw_name = ev.event_id.split("::")[-1].split("#")[-1].lstrip("0123456789-_")
        parts = [p for p in re.split(r"[_-]+", raw_name) if len(p) >= 3]
        short = "_".join(parts[:2])[:12] if parts else raw_name[:12]
        if len(short) >= 3 and short not in seen_lbls:
            seen_lbls.add(short)
            crest_labels.append((short, ev.band))
    for tok in chord_toks[:10]:
        if tok[:12] not in seen_lbls:
            seen_lbls.add(tok[:12])
            crest_labels.append((tok[:12], "violet"))

    raw_code_lines = _extract_code_lines(sample_py_source, max_lines=22)
    sample_code_by_res = {res: _classify_raw_lines(raw_code_lines, res) for res in BAND_RESOLUTIONS}
    # Classify repeated normal logs + rare error burst together so frequency-rank IDF mirrors a real server log
    log_normal_by_res: dict[int, tuple[tuple[tuple[str, str], ...], ...]] = {}
    log_error_by_res: dict[int, tuple[tuple[tuple[str, str], ...], ...]] = {}
    combined_logs = list(_LOG_NORMAL_RAW) * 10 + list(_LOG_ERROR_RAW)
    for res in BAND_RESOLUTIONS:
        classified_logs = _classify_raw_lines(combined_logs, res)
        log_normal_by_res[res] = classified_logs[: len(_LOG_NORMAL_RAW)]
        log_error_by_res[res] = classified_logs[-len(_LOG_ERROR_RAW) :]

    t_sig = np.linspace(0.0, 1.0, 64, endpoint=False)
    mod_sig = 0.65 * np.cos(2.0 * np.pi * 2.0 * t_sig) + 0.35 * np.sin(2.0 * np.pi * 17.0 * t_sig)
    car_sig = np.sin(2.0 * np.pi * 10.0 * t_sig)
    env_res = cross_envelop_signal(mod_sig, car_sig, modulator_band="DOMAIN", carrier_band="VIEW", depth=0.88)
    risk_rep: ReworkRiskReport = assess_slice_rework_risk(sources_map)

    return RepoTelemetry(
        repo_name=root.name,
        file_count=len(candidates),
        total_tokens=len(all_tokens),
        optical_shares=optical_shares,
        band_shares_by_res=band_shares_by_res,
        violet_low_coherence=violet_coh,
        red_bragg_coherence=red_coh,
        raw_total_tokens=comp.raw_total_tokens,
        compressed_total_tokens=comp.compressed_total_tokens,
        compression_ratio=comp.compression_ratio,
        ducked_total_tokens=ducked.compressed_total_tokens,
        ducked_ratio=ducked.compression_ratio,
        se_band_raw=dict(mb_all.per_band_raw),
        se_band_compressed=dict(mb_all.per_band_compressed),
        se_band_gain=dict(mb_all.per_band_gain),
        sidechain_key_id=key_id,
        sidechain_key_band=key_band,
        crest_labels=tuple(crest_labels) or (("prism", "violet"),),
        chord_tokens=tuple(chord_toks[:12]),
        sample_code_by_res=sample_code_by_res,
        log_normal_by_res=log_normal_by_res,
        log_error_by_res=log_error_by_res,
        envelope_contour=env_res.shaped_signal,
        envelope_mass_compression=env_res.mass_compression,
        envelope_sideband_novelty=env_res.sideband_novelty,
        rework_ratio=risk_rep.rework_ratio,
        rework_tier=risk_rep.risk_tier,
        rework_prob=risk_rep.est_rework_prob,
        recommended_preset=risk_rep.recommended_preset,
    )


# --------------------------------------------------------- 2D Stable Fluids Solver (Core Physics)


class FluidField:
    """Fast vectorized 2D Eulerian Stable Fluids solver (Jos Stam Navier-Stokes) in pure NumPy."""

    def __init__(self, width: int, height: int, *, viscosity: float = 0.002, dissipation: float = 0.965):
        self.width = max(16, int(width))
        self.height = max(8, int(height))
        self.viscosity = float(viscosity)
        self.dissipation = float(dissipation)

        self.u = np.zeros((self.height, self.width), dtype=np.float32)
        self.v = np.zeros((self.height, self.width), dtype=np.float32)
        self.rgb = np.zeros((self.height, self.width, 3), dtype=np.float32)
        self.solid = np.zeros((self.height, self.width), dtype=bool)
        self.solid_glyph = np.full((self.height, self.width), "", dtype="<U1")

        yy, xx = np.mgrid[0 : self.height, 0 : self.width].astype(np.float32)
        self._grid_x = xx
        self._grid_y = yy
        self._p = np.zeros((self.height, self.width), dtype=np.float32)

    def clear(self) -> None:
        self.u.fill(0.0)
        self.v.fill(0.0)
        self.rgb.fill(0.0)
        self._p.fill(0.0)

    def clear_obstacles(self) -> None:
        self.solid.fill(False)
        self.solid_glyph.fill("")

    def add_prism_obstacle(self, cx_frac: float = 0.34, cy_frac: float = 0.50, size_frac: float = 0.28) -> None:
        self.clear_obstacles()
        h, w = self.height, self.width
        cx, cy = cx_frac * w, cy_frac * h
        half_h = max(3.0, size_frac * h)
        half_w = max(3.0, size_frac * h * 1.15)
        top_y, bot_y = cy - half_h, cy + half_h
        for y in range(h):
            if y < top_y or y > bot_y:
                continue
            frac = (y - top_y) / max(1e-5, bot_y - top_y)
            span = max(0.6, frac * half_w)
            x0, x1 = int(round(cx - span)), int(round(cx + span))
            for x in range(max(1, x0), min(w - 1, x1 + 1)):
                self.solid[y, x] = True
                if y == int(round(top_y)):
                    self.solid_glyph[y, x] = "▲"
                elif y == int(round(bot_y)):
                    self.solid_glyph[y, x] = "_"
                elif x == x0:
                    self.solid_glyph[y, x] = "/"
                elif x == x1:
                    self.solid_glyph[y, x] = "\\"
                else:
                    self.solid_glyph[y, x] = "·"

    def splat(
        self,
        cx: float,
        cy: float,
        radius: float,
        *,
        vx: float = 0.0,
        vy: float = 0.0,
        color: tuple[int, int, int] = (255, 255, 255),
        strength: float = 1.0,
    ) -> None:
        r = max(1.0, float(radius))
        x0 = max(1, int(math.floor(cx - 2.2 * r)))
        x1 = min(self.width - 1, int(math.ceil(cx + 2.2 * r)) + 1)
        y0 = max(1, int(math.floor(cy - 2.2 * r)))
        y1 = min(self.height - 1, int(math.ceil(cy + 2.2 * r)) + 1)
        if x0 >= x1 or y0 >= y1:
            return
        dx = self._grid_x[y0:y1, x0:x1] - cx
        dy = self._grid_y[y0:y1, x0:x1] - cy
        w = np.exp(-((dx * dx + dy * dy) / (2.0 * r * r))).astype(np.float32)
        w[self.solid[y0:y1, x0:x1]] = 0.0
        self.u[y0:y1, x0:x1] += w * float(vx)
        self.v[y0:y1, x0:x1] += w * float(vy)
        c = np.array([color[0] / 255.0, color[1] / 255.0, color[2] / 255.0], dtype=np.float32)
        self.rgb[y0:y1, x0:x1, :] += (w[:, :, None] * float(strength)) * c[None, None, :]

    def _advect_scalar(self, field_arr: np.ndarray, dt: float) -> np.ndarray:
        h, w = self.height, self.width
        x = np.clip(self._grid_x - dt * self.u, 0.5, w - 1.5)
        y = np.clip(self._grid_y - dt * self.v, 0.5, h - 1.5)
        x0, y0 = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
        x1, y1 = x0 + 1, y0 + 1
        sx, sy = x - x0, y - y0
        if field_arr.ndim == 3:
            sx, sy = sx[:, :, None], sy[:, :, None]
        top = (1.0 - sx) * field_arr[y0, x0] + sx * field_arr[y0, x1]
        bot = (1.0 - sx) * field_arr[y1, x0] + sx * field_arr[y1, x1]
        return ((1.0 - sy) * top + sy * bot).astype(np.float32)

    def _apply_boundaries(self) -> None:
        self.u[0, :] = 0.0
        self.u[-1, :] = 0.0
        self.v[0, :] = 0.0
        self.v[-1, :] = 0.0
        self.u[:, 0] = np.maximum(0.0, self.u[:, 1] * 0.5)
        self.v[:, 0] = 0.0
        self.u[:, -1] = self.u[:, -2] * 0.92
        self.v[:, -1] = self.v[:, -2] * 0.92
        if np.any(self.solid):
            self.u[self.solid] = 0.0
            self.v[self.solid] = 0.0
            self.rgb[self.solid] = 0.0

    def _project(self, iterations: int = 10) -> None:
        div = np.zeros_like(self.u)
        div[1:-1, 1:-1] = -0.5 * (
            (self.u[1:-1, 2:] - self.u[1:-1, :-2]) + (self.v[2:, 1:-1] - self.v[:-2, 1:-1])
        )
        p = self._p
        p.fill(0.0)
        for _ in range(iterations):
            p[1:-1, 1:-1] = 0.25 * (
                div[1:-1, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] + p[:-2, 1:-1] + p[2:, 1:-1]
            )
            if np.any(self.solid):
                p[self.solid] = 0.0
            p[0, :], p[-1, :], p[:, 0], p[:, -1] = p[1, :], p[-2, :], p[:, 1], 0.0
        self.u[1:-1, 1:-1] -= 0.5 * (p[1:-1, 2:] - p[1:-1, :-2])
        self.v[1:-1, 1:-1] -= 0.5 * (p[2:, 1:-1] - p[:-2, 1:-1])
        self._apply_boundaries()

    def step(self, dt: float = 0.45, *, vorticity: float = 1.6, dissipation: float | None = None, project_iters: int = 10) -> None:
        if vorticity > 0.0:
            curl = np.zeros_like(self.u)
            curl[1:-1, 1:-1] = 0.5 * (
                (self.v[1:-1, 2:] - self.v[1:-1, :-2]) - (self.u[2:, 1:-1] - self.u[:-2, 1:-1])
            )
            abs_c = np.abs(curl)
            gx, gy = np.zeros_like(self.u), np.zeros_like(self.u)
            gx[1:-1, 1:-1] = 0.5 * (abs_c[1:-1, 2:] - abs_c[1:-1, :-2])
            gy[1:-1, 1:-1] = 0.5 * (abs_c[2:, 1:-1] - abs_c[:-2, 1:-1])
            mag = np.sqrt(gx * gx + gy * gy) + 1e-5
            self.u += (gy / mag * curl) * float(vorticity * dt)
            self.v -= (gx / mag * curl) * float(vorticity * dt)
        self._project(iterations=project_iters)
        self.u = np.clip(self._advect_scalar(self.u, dt) * 0.985, -12.0, 12.0)
        self.v = np.clip(self._advect_scalar(self.v, dt) * 0.985, -12.0, 12.0)
        self._project(iterations=max(4, project_iters // 2))
        diss = self.dissipation if dissipation is None else float(dissipation)
        self.rgb = np.clip(self._advect_scalar(self.rgb, dt) * diss, 0.0, 2.2)
        self._apply_boundaries()

    def mean_abs_divergence(self) -> float:
        div = 0.5 * ((self.u[1:-1, 2:] - self.u[1:-1, :-2]) + (self.v[2:, 1:-1] - self.v[:-2, 1:-1]))
        mask = ~self.solid[1:-1, 1:-1]
        return float(np.mean(np.abs(div[mask]))) if np.any(mask) else 0.0


# --------------------------------------------------------- Shallow-Water Liquid Chamber Engine


@dataclass
class TokenTracer:
    """A readable token or liquefied Endoh droplet traveling between chambers."""

    label: str
    band: str
    color: tuple[int, int, int]
    x: float
    y: float
    vx: float = 0.5
    vy: float = 0.0
    ay: float = 0.0
    glyph: str = "·"
    life: float = 1.0
    is_primary: bool = True
    is_burst: bool = False


@dataclass
class _BasinState:
    band: str
    level: float = 0.08
    count: int = 0
    wave: np.ndarray = field(default_factory=lambda: np.zeros(32, dtype=np.float32))
    vel: np.ndarray = field(default_factory=lambda: np.zeros(32, dtype=np.float32))
    chips: list[tuple[str, float, int]] = field(default_factory=list)


def _step_wave_1d(wave: np.ndarray, vel: np.ndarray, damping: float = 0.89, tension: float = 0.16) -> None:
    left = np.empty_like(wave)
    right = np.empty_like(wave)
    left[0] = wave[0]
    left[1:] = wave[:-1]
    right[-1] = wave[-1]
    right[:-1] = wave[1:]
    force = tension * (left + right - 2.0 * wave) - 0.05 * wave
    vel[:] = (vel + force) * damping
    wave[:] = np.clip(wave + vel, -1.5, 1.5)


def _basin_rect(idx: int, resolution: int, cols: int, rows: int) -> tuple[int, int, int, int]:
    """Compute `(x0, y0, w, h)` for basin `idx` at 4, 7, or 12-band resolution."""
    if resolution == 12:
        # 4 Triad rows (Being / Change / Relation / Quality) x 3 Pole columns
        basin_x = int(cols * 0.44)
        total_w = max(36, cols - basin_x - 1)
        col_w = max(12, total_w // 3)
        row_h = max(4, rows // 4)
        r_idx = idx // 3
        c_idx = idx % 3
        return basin_x + c_idx * col_w, r_idx * row_h, col_w, row_h

    basin_x = int(cols * 0.54)
    basin_w = max(22, cols - basin_x - 1)
    if resolution == 7:
        # Distribute available rows cleanly across 7 rainbow troughs using shared borders
        step_h = max(3, (rows - 1) // 7)
        y0 = idx * step_h
        h = step_h + 1 if (y0 + step_h < rows) else max(3, rows - y0)
        return basin_x, y0, basin_w, h
    row_h = max(4, rows // 4)
    return basin_x, idx * row_h, basin_w, row_h


class PrismFluidEngine:
    """Legible live ASCII fluid engine with selectable 4 / 7 / 12-band Melting Code Prism,
    12-band liquid compression vessels, sidechain ducking, and wave-tank enveloping."""

    def __init__(
        self,
        telemetry: RepoTelemetry,
        *,
        width: int = 96,
        height: int = 28,
        scene: str = "prism",
        glyph_mode: str = "chamber",
        matter_phase: str = "cloud",
        band_resolution: int = 4,
        auto_adsr: bool = False,
        seed: int = 42,
    ):
        self.telemetry = telemetry
        self.scene = scene if scene in SCENES else "prism"
        self.glyph_mode = glyph_mode if glyph_mode in GLYPH_MODES else "chamber"
        self.matter_phase = matter_phase if matter_phase in MATTER_PHASES else "cloud"
        self.band_resolution = band_resolution if band_resolution in BAND_RESOLUTIONS else 4
        self.auto_adsr = auto_adsr
        self.rng = np.random.default_rng(seed)

        self.width = max(60, int(width))
        self.height = max(18, int(height))
        self.field = FluidField(self.width, self.height)

        self.tick = 0
        self.sim_time = 0.0
        self.adsr_t = 0.18
        self.tank_mode = "seam_shield"  # "raw" | "lean_pocket" | "seam_shield" | "decompressed_focus" | "surgical_duck" | "adsr"
        self.sidechain_env = 0.0
        self.sidechain_gain_db = 0.0
        self.key_band_idx = SE_BIN_KEYS.index(telemetry.sidechain_key_band) if telemetry.sidechain_key_band in SE_BIN_KEYS else 0
        self.hydrated_extra = 0

        self.incoming: list[TokenTracer] = []
        self.droplets: list[TokenTracer] = []
        self.basins: list[_BasinState] = []
        self.line_cursor = 0
        self.burst_remaining = 0
        self.defect_flash = 0.0
        self._init_basins()

        self.tank_levels = np.array(
            [min(1.0, max(0.05, telemetry.se_band_compressed.get(k, 2000) / 26_000.0)) for k in SE_BIN_KEYS],
            dtype=np.float32,
        )
        self.tank_pistons = np.clip(self.tank_levels + 0.02, 0.06, 1.0)
        self.tank_waves = [np.zeros(4, dtype=np.float32) for _ in SE_BIN_KEYS]
        self.tank_vels = [np.zeros(4, dtype=np.float32) for _ in SE_BIN_KEYS]
        self.ctx_wave = np.zeros(18, dtype=np.float32)
        self.ctx_vel = np.zeros(18, dtype=np.float32)
        self.ctx_level = 0.24

        self.env_depth = 0.88
        self.top_wave = np.zeros(80, dtype=np.float32)
        self.bot_wave = np.zeros(80, dtype=np.float32)

    def _init_basins(self) -> None:
        order = OPTICAL_DISPLAY_ORDER[self.band_resolution]
        self.basins = [_BasinState(b) for b in order]

    def set_band_resolution(self, resolution: int) -> None:
        if resolution not in BAND_RESOLUTIONS or resolution == self.band_resolution:
            return
        self.band_resolution = resolution
        self.reset_prism()

    def resize(self, width: int, height: int) -> None:
        w = max(60, int(width))
        h = max(18, int(height))
        if w == self.width and h == self.height:
            return
        self.width = w
        self.height = h
        self.field = FluidField(w, h)

    def set_scene(self, scene: str) -> None:
        if scene not in SCENES:
            return
        self.scene = scene
        if scene == "sidechain":
            self.tank_mode = "multiband"
        elif scene == "mixer" and self.auto_adsr:
            self.tank_mode = "adsr"

    def reset_prism(self) -> None:
        self.incoming.clear()
        self.droplets.clear()
        self.line_cursor = 0
        self.defect_flash = 0.0
        self._init_basins()

    def trigger_sidechain_kick(self, strength: float = 1.0) -> None:
        self.sidechain_env = min(1.0, max(self.sidechain_env, float(strength)))
        self.tank_vels[self.key_band_idx][:] = -0.85
        for i in range(len(SE_BIN_KEYS)):
            if i != self.key_band_idx:
                self.tank_vels[i][:] = 0.72

    def trigger_hydrate(self) -> None:
        self.hydrated_extra = min(4_200, self.hydrated_extra + 420)
        self.ctx_vel[:] = -0.55

    def trigger_error_burst(self) -> None:
        self.matter_phase = "crystal"
        self.burst_remaining = 3

    def current_adsr_gains(self) -> dict[str, float]:
        curves = PRESET_ENVELOPES["two_stroke_feature"]
        return {k: sample_adsr(curves[k], self.adsr_t) for k in SE_BIN_KEYS}

    def current_adsr_phase(self) -> str:
        if self.adsr_t < 0.25:
            return "ATTACK"
        if self.adsr_t < 0.78:
            return "SUSTAIN"
        return "RELEASE"

    def compute_band_tokens(self) -> list[int]:
        adsr = self.current_adsr_gains()
        key_band = SE_BIN_KEYS[self.key_band_idx]
        if self.sidechain_env > 0.02:
            ducked_map = sidechain_duck_bands(
                {k: 1.0 for k in SE_BIN_KEYS},
                key_bands=(key_band,),
                transient_strength=self.sidechain_env,
                duck_floor=0.14,
                ratio=6.5,
            )
            bg_mult = min((v for k, v in ducked_map.items() if k != key_band), default=1.0)
            self.sidechain_gain_db = round(20.0 * math.log10(max(0.05, bg_mult)), 1)
        else:
            ducked_map = {k: 1.0 for k in SE_BIN_KEYS}
            self.sidechain_gain_db = 0.0

        out: list[int] = []
        # Preset multipliers matching REWORK_KNOB_PRESETS so all 4 rework strategies show physically in the 12 tanks!
        preset_mults: dict[str, dict[str, float]] = {
            "lean_pocket": {
                "MODEL": 0.75, "TYPES": 0.80, "CONTROLLER": 0.75, "CONTRACT": 0.80,
                "VIEW": 0.65, "INTERACTION": 0.25, "INTEGRATION": 0.25, "UNIT": 0.80,
                "DOMAIN": 0.45, "ARCH": 0.20, "PROCESS": 0.12, "DEVOPS": 0.15,
            },
            "seam_shield": {
                "MODEL": 1.05, "TYPES": 1.75, "CONTROLLER": 1.05, "CONTRACT": 1.75,
                "VIEW": 0.90, "INTERACTION": 0.25, "INTEGRATION": 0.55, "UNIT": 1.65,
                "DOMAIN": 0.85, "ARCH": 0.22, "PROCESS": 0.10, "DEVOPS": 0.18,
            },
            "decompressed_focus": {
                "MODEL": 1.65, "TYPES": 1.80, "CONTROLLER": 1.55, "CONTRACT": 1.80,
                "VIEW": 1.35, "INTERACTION": 0.45, "INTEGRATION": 0.95, "UNIT": 1.70,
                "DOMAIN": 1.35, "ARCH": 0.60, "PROCESS": 0.20, "DEVOPS": 0.30,
            },
            "surgical_duck": {
                "MODEL": 0.22, "TYPES": 1.45, "CONTROLLER": 0.20, "CONTRACT": 1.45,
                "VIEW": 0.18, "INTERACTION": 0.12, "INTEGRATION": 0.22, "UNIT": 1.50,
                "DOMAIN": 0.18, "ARCH": 0.12, "PROCESS": 0.10, "DEVOPS": 0.12,
            },
        }
        pmap = preset_mults.get(self.tank_mode)
        for i, band in enumerate(SE_BIN_KEYS):
            raw_v = self.telemetry.se_band_raw.get(band, 4000)
            comp_v = self.telemetry.se_band_compressed.get(band, 2000)
            if self.tank_mode == "raw":
                tok = raw_v
            elif self.tank_mode == "adsr":
                tok = round(comp_v * (0.12 + 1.05 * adsr[band]))
            elif pmap is not None:
                tok = min(raw_v, round(comp_v * pmap[band]))
                if self.tank_mode == "surgical_duck" and i == self.key_band_idx:
                    tok = max(tok, min(raw_v, 11_000))
            else:
                tok = comp_v
            if self.sidechain_env > 0.02:
                if i == self.key_band_idx:
                    tok = max(tok, min(raw_v, 9_500))
                else:
                    tok = round(tok * ducked_map[band])
            out.append(max(80, int(tok)))
        return out

    # --------------------------------------------------------- Step Sub-Engines

    def _anomaly_band_key(self) -> str:
        return "ERR" if self.band_resolution == 12 else "violet"

    def _spawn_prism_line(self) -> None:
        res = self.band_resolution
        order = OPTICAL_DISPLAY_ORDER[res]
        is_burst = False
        if self.matter_phase == "crystal":
            if self.burst_remaining > 0 or (self.line_cursor % 10 >= 8):
                lines = self.telemetry.log_error_by_res[res]
                line = lines[self.line_cursor % len(lines)]
                is_burst = True
                if self.burst_remaining > 0:
                    self.burst_remaining -= 1
            else:
                lines = self.telemetry.log_normal_by_res[res]
                line = lines[self.line_cursor % len(lines)]
        elif self.matter_phase == "gas":
            src_lines = self.telemetry.sample_code_by_res[res]
            flat = [tok for ln in src_lines for tok in ln]
            picks = [flat[int(self.rng.integers(0, len(flat)))] for _ in range(7)]
            line = tuple((t, order[int(self.rng.integers(0, len(order)))]) for t, _ in picks)
        else:
            src_lines = self.telemetry.sample_code_by_res[res]
            line = src_lines[self.line_cursor % len(src_lines)]

        self.line_cursor += 1
        mid_y = self.height // 2
        lane_y = max(3, min(self.height - 4, mid_y - 3 + (self.line_cursor % 6)))
        cx = -14.0
        for text, band in line:
            clean = text.strip()
            if not clean:
                cx += 1.0
                continue
            self.incoming.append(
                TokenTracer(
                    label=clean[:13],
                    band=band if band in order else order[-1],
                    color=OPTICAL_BAND_RGB["white"],
                    x=cx,
                    y=float(lane_y),
                    vx=0.78,
                    is_burst=is_burst,
                )
            )
            cx += len(clean[:13]) + 1.0

    def _step_prism(self) -> None:
        res = self.band_resolution
        order = OPTICAL_DISPLAY_ORDER[res]
        anomaly_key = self._anomaly_band_key()

        if self.tick % 8 == 1:
            self._spawn_prism_line()
        self.defect_flash = max(0.0, self.defect_flash - 0.04)

        prism_x = int(self.width * (0.31 if res == 12 else 0.39))

        alive_in: list[TokenTracer] = []
        for tok in self.incoming:
            tok.x += tok.vx
            edge = prism_x - abs(tok.y - self.height * 0.5) * 0.35
            if tok.x + len(tok.label) * 0.45 >= edge:
                b_idx = order.index(tok.band) if tok.band in order else len(order) - 1
                bx, by, bw, bh = _basin_rect(b_idx, res, self.width, self.height)
                target_x = bx + 2 + float(self.rng.uniform(0, max(2, bw - 5)))
                target_y = by + bh * 0.55
                col = _band_rgb(order[b_idx])
                if tok.is_burst and tok.band == anomaly_key:
                    self.defect_flash = 1.0
                n_drops = min(3, max(1, (len(tok.label) + 3) // 4))
                for d in range(n_drops):
                    dx = target_x - (edge + 2.0)
                    dy = target_y - tok.y
                    flight = 12.0 + float(self.rng.uniform(0, 7))
                    ch = tok.label[min(len(tok.label) - 1, d * 2)] if d == 0 else ("·", ":", "~")[d % 3]
                    self.droplets.append(
                        TokenTracer(
                            label=tok.label if d == 0 else "",
                            band=order[b_idx],
                            color=col,
                            x=edge + 2.0 + d * 0.4,
                            y=tok.y,
                            vx=dx / flight,
                            vy=dy / flight - 0.14,
                            ay=0.022,
                            glyph=ch,
                            life=32.0,
                            is_primary=(d == 0),
                        )
                    )
            else:
                alive_in.append(tok)
        self.incoming = alive_in

        alive_dr: list[TokenTracer] = []
        for dr in self.droplets:
            dr.x += dr.vx
            dr.y += dr.vy
            dr.vy += dr.ay
            dr.life -= 1.0
            b_idx = order.index(dr.band) if dr.band in order else len(order) - 1
            bx, by, bw, bh = _basin_rect(b_idx, res, self.width, self.height)
            b = self.basins[b_idx]
            surf_y = by + bh - 1 - b.level * max(1.0, bh - 2.2)
            if bx + 1 <= dr.x <= bx + bw - 2 and by <= dr.y <= by + bh:
                wi = int(np.clip(((dr.x - (bx + 1)) / max(1, bw - 2)) * len(b.wave), 0, len(b.wave) - 1))
                b.vel[wi] += 0.9 if (dr.band == anomaly_key and self.defect_flash > 0.2) else 0.42
                if dr.is_primary:
                    b.count += 1
                b.level = min(0.92, b.level + 0.025)
                if dr.label and len(dr.label) >= 3:
                    clean = dr.label.strip("\"'")[: max(4, bw - 4)]
                    if clean and not any(c[0] == clean for c in b.chips):
                        cx = float(np.clip(dr.x - bx, 1, max(1, bw - len(clean) - 2)))
                        # Avoid overlapping existing floating chips in the same basin
                        if all(abs(cx - ox) >= max(len(clean), len(ot)) + 2 for ot, ox, _ in b.chips):
                            b.chips.append((clean, cx, 110))
                            if len(b.chips) > (1 if res == 12 else 2):
                                b.chips.pop(0)
            elif dr.life > 0 and 0 <= dr.x < self.width and 0 <= dr.y < self.height:
                alive_dr.append(dr)
        self.droplets = alive_dr

        tot = max(1, sum(b.count for b in self.basins))
        scale = 1.15 if res == 4 else (1.85 if res == 7 else 2.8)
        for b in self.basins:
            _step_wave_1d(b.wave, b.vel)
            eq = min(0.90, 0.08 + (b.count / tot) * scale)
            b.level += (eq - b.level) * 0.025
            if self.matter_phase == "crystal" and b.band == anomaly_key and self.defect_flash < 0.05:
                b.level *= 0.98
            b.chips = [(txt, cx, ttl - 1) for txt, cx, ttl in b.chips if ttl > 1]

    def _step_tanks(self) -> None:
        if self.scene == "sidechain" and self.tick > 0 and self.tick % 64 == 18:
            self.trigger_sidechain_kick(1.0)
        if self.auto_adsr or self.tank_mode == "adsr":
            self.adsr_t = (self.adsr_t + 0.006) % 1.0

        toks = self.compute_band_tokens()
        max_scale = 26_000.0
        raw_sum = sum(self.telemetry.se_band_raw.get(k, 4000) for k in SE_BIN_KEYS)
        total_tok = sum(toks) + self.hydrated_extra

        for i in range(len(SE_BIN_KEYS)):
            tgt = min(1.0, max(0.05, toks[i] / max_scale))
            prev = float(self.tank_levels[i])
            self.tank_levels[i] = prev + (tgt - prev) * 0.18
            p_tgt = 1.0 if (self.tank_mode == "raw" and self.sidechain_env < 0.02) else min(1.0, tgt + 0.02)
            self.tank_pistons[i] += (p_tgt - float(self.tank_pistons[i])) * 0.22
            delta = float(self.tank_levels[i]) - prev
            if abs(delta) > 0.004:
                self.tank_vels[i][(self.tick + i) % len(self.tank_vels[i])] += delta * 12.0
            _step_wave_1d(self.tank_waves[i], self.tank_vels[i], damping=0.87, tension=0.18)

        tgt_ctx = min(1.0, total_tok / max(1, raw_sum))
        prev_ctx = self.ctx_level
        self.ctx_level += (tgt_ctx - prev_ctx) * 0.16
        if abs(self.ctx_level - prev_ctx) > 0.003:
            self.ctx_vel[self.tick % len(self.ctx_vel)] += (self.ctx_level - prev_ctx) * 15.0
        _step_wave_1d(self.ctx_wave, self.ctx_vel)

    def _step_envelope(self) -> None:
        t = self.sim_time
        n = len(self.top_wave)
        u = np.linspace(0.0, 1.0, n, endpoint=False)
        slow_env = 0.5 + 0.5 * np.cos(2.0 * np.pi * (2.0 * u - t * 0.35))
        clutter = 0.38 * np.sin(2.0 * np.pi * (15.0 * u + t * 1.4)) + 0.28 * np.cos(2.0 * np.pi * (23.0 * u - t * 1.9))
        carrier = np.sin(2.0 * np.pi * (9.0 * u - t * 0.65))
        self.top_wave[:] = (0.68 + 0.16 * (slow_env + clutter + carrier)).astype(np.float32)
        env = (1.0 - self.env_depth) + self.env_depth * slow_env
        self.bot_wave[:] = (0.42 + 0.32 * env * carrier).astype(np.float32)

    def step(self, dt: float = 0.45) -> None:
        self.tick += 1
        self.sim_time += dt * 0.22
        self.sidechain_env *= 0.88
        if self.sidechain_env < 0.01:
            self.sidechain_env = 0.0

        if self.scene == "prism":
            self._step_prism()
        elif self.scene in ("mixer", "sidechain"):
            self._step_tanks()
        else:
            self._step_envelope()


# --------------------------------------------------------- Structured ASCII Cell Grid + ANSI Renderer


class _CellCanvas:
    def __init__(self, cols: int, rows: int):
        self.cols = cols
        self.rows = rows
        self.chars: list[list[str]] = [[" "] * cols for _ in range(rows)]
        self.colors: list[list[tuple[int, int, int] | None]] = [[None] * cols for _ in range(rows)]

    def put(self, x: int, y: int, ch: str, rgb: tuple[int, int, int] | None = None) -> None:
        if 0 <= x < self.cols and 0 <= y < self.rows:
            self.chars[y][x] = ch
            self.colors[y][x] = rgb

    def put_str(self, x: int, y: int, text: str, rgb: tuple[int, int, int] | None = None) -> None:
        if not (0 <= y < self.rows):
            return
        for k, ch in enumerate(text):
            cx = x + k
            if 0 <= cx < self.cols:
                self.chars[y][cx] = ch
                self.colors[y][cx] = rgb

    def box(
        self,
        x0: int,
        y0: int,
        w: int,
        h: int,
        title: str = "",
        border_rgb: tuple[int, int, int] = (92, 108, 134),
        title_rgb: tuple[int, int, int] = (232, 240, 255),
    ) -> None:
        if w < 2 or h < 2:
            return
        x1, y1 = x0 + w - 1, y0 + h - 1
        self.put(x0, y0, "┌", border_rgb)
        self.put(x1, y0, "┐", border_rgb)
        self.put(x0, y1, "└", border_rgb)
        self.put(x1, y1, "┘", border_rgb)
        for x in range(x0 + 1, x1):
            self.put(x, y0, "─", border_rgb)
            self.put(x, y1, "─", border_rgb)
        for y in range(y0 + 1, y1):
            self.put(x0, y, "│", border_rgb)
            self.put(x1, y, "│", border_rgb)
        if title and w > 4:
            lbl = f"{title[: max(1, w - 3)]}"
            self.put_str(x0 + 1, y0, lbl, title_rgb)

    def to_lines(self, *, color: bool = True) -> list[str]:
        out: list[str] = []
        for y in range(self.rows):
            if not color:
                out.append("".join(self.chars[y]))
                continue
            chunks: list[str] = []
            last_rgb: tuple[int, int, int] | None = None
            for x in range(self.cols):
                ch = self.chars[y][x]
                rgb = self.colors[y][x]
                if ch == " ":
                    if last_rgb is not None:
                        chunks.append("\x1b[0m")
                        last_rgb = None
                    chunks.append(" ")
                else:
                    if rgb != last_rgb:
                        if rgb is None:
                            chunks.append("\x1b[0m")
                        else:
                            chunks.append(f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m")
                        last_rgb = rgb
                    chunks.append(ch)
            if last_rgb is not None:
                chunks.append("\x1b[0m")
            out.append("".join(chunks))
        return out


def _dim_rgb(rgb: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(rgb[0] * factor))),
        max(0, min(255, int(rgb[1] * factor))),
        max(0, min(255, int(rgb[2] * factor))),
    )


def _draw_prism_scene(cv: _CellCanvas, engine: PrismFluidEngine) -> None:
    cols, rows = cv.cols, cv.rows
    res = engine.band_resolution
    prism_x = int(cols * (0.31 if res == 12 else 0.39))
    in_w = max(16, prism_x - 6)
    anomaly_key = engine._anomaly_band_key()

    # 1. Input readable white-light feed box
    in_y0 = max(1, rows // 2 - 5)
    in_h = min(10, rows - in_y0 - 1)
    feed_lbl = (
        " WHITE LIGHT: CODE " if engine.matter_phase == "cloud"
        else " WHITE LIGHT: LOGS " if engine.matter_phase == "crystal"
        else " WHITE LIGHT: GAS "
    )
    cv.box(0, in_y0, in_w, in_h, feed_lbl, (88, 104, 130), OPTICAL_BAND_RGB["white"])
    for tok in engine.incoming:
        iy = int(round(tok.y))
        if in_y0 < iy < in_y0 + in_h - 1:
            col = (245, 200, 255) if tok.is_burst else OPTICAL_BAND_RGB["white"]
            for k, ch in enumerate(tok.label):
                cx = int(round(tok.x)) + k
                if 1 <= cx < in_w - 1:
                    cv.put(cx, iy, ch, col)

    mid_y = rows // 2
    for x in range(in_w, max(in_w, prism_x - 2)):
        cv.put(x, mid_y, "═" if (x + engine.tick) % 2 == 0 else "─", OPTICAL_BAND_RGB["white"])

    # 2. Glass triangular prism wedge
    p_top = max(2, mid_y - 5)
    p_bot = min(rows - 3, mid_y + 5)
    for y in range(p_top, p_bot + 1):
        frac = (y - p_top) / max(1, p_bot - p_top)
        half = int(round(frac * 4))
        xl, xr = prism_x - half, prism_x + half
        if y == p_top:
            cv.put(prism_x, y, "▲", OPTICAL_BAND_RGB["white"])
        elif y == p_bot:
            for x in range(xl, xr + 1):
                cv.put(x, y, "═", (150, 168, 196))
        else:
            cv.put(xl, y, "╱", OPTICAL_BAND_RGB["white"])
            cv.put(xr, y, "╲", OPTICAL_BAND_RGB["white"])
            for x in range(xl + 1, xr):
                if (x + y) % 3 == 0:
                    cv.put(x, y, "·", (72, 86, 110))
    cv.put_str(prism_x - 3, min(rows - 1, p_bot + 1), f"PRISM-{res}", (148, 163, 184))

    # 3. Liquefied flying droplets
    for dr in engine.droplets:
        cv.put(int(round(dr.x)), int(round(dr.y)), dr.glyph, dr.color)

    # 4. Optical (4 or 7) or 12-Pole Semantic Prime liquid basins
    tot = max(1, sum(b.count for b in engine.basins))
    for idx, b in enumerate(engine.basins):
        bx, by, bw, bh = _basin_rect(idx, res, cols, rows)
        if by + bh > rows or bx + bw > cols:
            continue
        rgb = _band_rgb(b.band)
        pct = round(100 * b.count / tot)
        alert = "!" if (b.band == anomaly_key and engine.defect_flash > 0.15) else ""
        if res == 12:
            prime = BASE_PRIMES.get(b.band, 2)
            title = f"p{prime:<2d} {b.band} {pct:2d}%{alert}"
        elif res == 7:
            title = f" {OPTICAL_LABELS[b.band]} {pct:2d}%{alert} "
        else:
            title = f" {OPTICAL_LABELS_4[b.band]} {pct:2d}%{alert} "

        b_col = (240, 171, 252) if alert else _dim_rgb(rgb, 0.58)
        cv.box(bx, by, bw, bh, title, b_col, rgb)

        inner_w = max(1, bw - 2)
        inner_h = max(1, bh - 2)
        for lx in range(inner_w):
            wi = min(len(b.wave) - 1, int((lx / inner_w) * len(b.wave)))
            h_f = b.level * inner_h + float(b.wave[wi]) * 0.55
            surf_y = int(math.floor(by + bh - 1 - max(0.2, min(inner_h - 0.1, h_f))))
            for y in range(by + 1, by + bh - 1):
                gx = bx + 1 + lx
                if y == surf_y:
                    ch = "≈" if abs(float(b.vel[wi])) > 0.22 else "~"
                    cv.put(gx, y, ch, rgb)
                elif y > surf_y:
                    ch = "█" if engine.glyph_mode == "halfblock" else "▓"
                    cv.put(gx, y, ch, _dim_rgb(rgb, 0.80))

        # Float condensed token chip cleanly on the top interior row
        if inner_h >= 1:
            for txt, cx, _ttl in b.chips:
                cv.put_str(bx + 1 + int(cx), by + 1, txt[: max(1, bw - 3)], (255, 255, 255))


def _draw_tanks_scene(cv: _CellCanvas, engine: PrismFluidEngine) -> None:
    cols, rows = cv.cols, cv.rows
    toks = engine.compute_band_tokens()
    ctx_w = max(20, min(28, cols - 62))
    pipe_w = 3
    avail_w = max(48, cols - ctx_w - pipe_w - 2)
    tank_w = max(4, min(6, avail_w // 12))
    tank_x0 = 1
    tank_top = 1
    tank_h = max(8, rows - 4)
    inner_h = max(2, tank_h - 2)
    ctx_x0 = tank_x0 + 12 * tank_w + pipe_w

    for i, band in enumerate(SE_BIN_KEYS):
        x0 = tank_x0 + i * tank_w
        rgb = SE_BAND_RGB[band]
        is_key = engine.sidechain_env > 0.04 and i == engine.key_band_idx
        is_duck = engine.sidechain_env > 0.04 and i != engine.key_band_idx
        wall = (255, 255, 255) if is_key else (64, 78, 98) if is_duck else _dim_rgb(rgb, 0.55)
        cv.box(x0, tank_top, tank_w, tank_h, "", wall, rgb)

        lvl = float(engine.tank_levels[i])
        dim = 0.40 if is_duck else 1.0
        for lx in range(max(1, tank_w - 2)):
            wi = lx % len(engine.tank_waves[i])
            w_off = float(engine.tank_waves[i][wi]) * 0.55
            surf_y = int(math.floor(tank_top + tank_h - 1 - max(0.2, min(inner_h - 0.1, lvl * inner_h + w_off))))
            for y in range(tank_top + 1, tank_top + tank_h - 1):
                gx = x0 + 1 + lx
                if y == surf_y:
                    cv.put(gx, y, "≈" if abs(float(engine.tank_vels[i][wi])) > 0.2 else "~", _dim_rgb(rgb, min(1.0, dim + 0.15)))
                elif y > surf_y:
                    ch = "█" if is_key else ("▓" if y > surf_y + 1 else "▒")
                    cv.put(gx, y, ch, _dim_rgb(rgb, dim * 0.85))

        if engine.tank_mode != "raw" or is_duck:
            py = int(round(tank_top + tank_h - 2 - float(engine.tank_pistons[i]) * (inner_h - 1)))
            py = max(tank_top + 1, min(tank_top + tank_h - 2, py))
            p_rgb = (244, 63, 94) if is_duck else (226, 232, 240)
            cv.put_str(x0 + 1, py, "═" * max(1, tank_w - 2), p_rgb)

        lbl = SE_BAND_SHORT[band][: max(2, tank_w - 1)]
        cv.put_str(x0 + 1, tank_top + tank_h, lbl, (255, 255, 255) if is_key else _dim_rgb(rgb, dim))
        raw_v = engine.telemetry.se_band_raw.get(band, 4000)
        tag = "KEY!" if is_key else ("duck" if is_duck else ("FULL" if toks[i] >= raw_v * 0.85 else "stub" if toks[i] >= raw_v * 0.3 else "addr"))
        t_col = (56, 189, 248) if is_key else (74, 222, 128) if tag == "FULL" else (251, 191, 36) if tag == "stub" else (148, 163, 184)
        cv.put_str(x0 + 1, tank_top + tank_h + 1, tag[: max(2, tank_w - 1)], t_col)

    mid_p = tank_top + tank_h // 2
    for x in range(tank_x0 + 12 * tank_w, ctx_x0):
        cv.put(x, mid_p, "►" if x == ctx_x0 - 1 else "═", (56, 189, 248))

    if ctx_x0 + 8 < cols:
        actual_ctx_w = min(ctx_w, cols - ctx_x0)
        pct = round(engine.ctx_level * 100)
        danger = engine.ctx_level > 0.72
        c_border = (244, 63, 94) if danger else (56, 189, 248)
        cv.box(ctx_x0, tank_top, actual_ctx_w, tank_h, f" CONTEXT {pct}% ", c_border, (224, 242, 254))

        total_tok = max(1, sum(toks) + engine.hydrated_extra)
        strata: list[tuple[float, float, tuple[int, int, int]]] = []
        cum = 0.0
        for i, band in enumerate(SE_BIN_KEYS):
            sh = toks[i] / total_tok
            strata.append((cum, cum + sh, SE_BAND_RGB[band]))
            cum += sh
        if engine.hydrated_extra > 0:
            strata.append((cum, 1.0, (255, 255, 255)))

        cw = actual_ctx_w - 2
        for lx in range(cw):
            wi = min(len(engine.ctx_wave) - 1, int((lx / max(1, cw)) * len(engine.ctx_wave)))
            fill_r = max(0.5, min(inner_h - 0.1, engine.ctx_level * inner_h + float(engine.ctx_wave[wi]) * 0.55))
            surf_y = int(math.floor(tank_top + tank_h - 1 - fill_r))
            for y in range(tank_top + 1, tank_top + tank_h - 1):
                gx = ctx_x0 + 1 + lx
                if y == surf_y:
                    cv.put(gx, y, "~", (253, 164, 175) if danger else (125, 211, 252))
                elif y > surf_y:
                    pos = (tank_top + tank_h - 2 - y) / max(1.0, fill_r)
                    col = strata[-1][2]
                    for s0, s1, srgb in strata:
                        if s0 <= pos <= s1:
                            col = srgb
                            break
                    cv.put(gx, y, "▓", col)

        raw_sum = max(1, sum(engine.telemetry.se_band_raw.get(k, 4000) for k in SE_BIN_KEYS))
        ratio = raw_sum / total_tok
        scaled_tok = round((total_tok / raw_sum) * engine.telemetry.raw_total_tokens)
        cv.put_str(ctx_x0, tank_top + tank_h, f"Sent:{scaled_tok:,} ({ratio:.2f}x)", (226, 232, 240))
        cv.put_str(ctx_x0, tank_top + tank_h + 1, f"Duck:{engine.sidechain_gain_db:+.1f}dB +{engine.hydrated_extra}", (148, 163, 184))


def _draw_envelope_scene(cv: _CellCanvas, engine: PrismFluidEngine) -> None:
    cols, rows = cv.cols, cv.rows
    tank_w = cols - 2
    tank_h = max(6, (rows - 2) // 2)
    inner_h = max(2, tank_h - 2)
    wave_w = max(8, tank_w - 4)

    cv.box(1, 0, tank_w, tank_h, " FLAT SUM: DOMAIN + VIEW (2.00x mass · noisy clutter collision) ", (120, 134, 156), (253, 164, 175))
    for lx in range(wave_w):
        wi = min(len(engine.top_wave) - 1, int((lx / max(1, wave_w)) * len(engine.top_wave)))
        fill = max(0.8, min(inner_h - 0.1, float(engine.top_wave[wi]) * inner_h))
        surf_y = int(math.floor(tank_h - 1 - fill))
        gx = 3 + lx
        for y in range(1, tank_h - 1):
            if y == surf_y:
                cv.put(gx, y, "^" if (lx + engine.tick) % 2 == 0 else "~", (244, 114, 182))
            elif y > surf_y:
                mix = (lx * 7 + y * 13 + engine.tick) % 3
                col = SE_BAND_RGB["DOMAIN"] if mix == 0 else SE_BAND_RGB["VIEW"] if mix == 1 else SE_BAND_RGB["PROCESS"]
                cv.put(gx, y, "▒" if y == surf_y + 1 else "▓", _dim_rgb(col, 0.78))

    y_bot = tank_h + 1
    if y_bot + tank_h <= rows:
        cv.box(
            1,
            y_bot,
            tank_w,
            tank_h,
            f" CROSS-BIN ENVELOPE: Env(DOMAIN)*VIEW ({engine.telemetry.envelope_mass_compression:.2f}x less mass · {engine.telemetry.envelope_sideband_novelty*100:.1f}% sidebands) ",
            (56, 189, 248),
            (125, 211, 252),
        )
        for y in range(y_bot + 1, y_bot + tank_h - 1):
            cv.put(2, y, "░", (167, 139, 250))

        t = engine.sim_time
        for lx in range(wave_w):
            wi = min(len(engine.bot_wave) - 1, int((lx / max(1, wave_w)) * len(engine.bot_wave)))
            u = lx / max(1, wave_w)
            slow_env = 0.5 + 0.5 * math.cos(2.0 * math.pi * (2.0 * u - t * 0.35))
            env_y = y_bot + 1 + int(round((1.0 - slow_env) * max(1.0, inner_h * 0.32)))
            gx = 3 + lx
            cv.put(gx, env_y, "─", SE_BAND_RGB["ARCH"])

            val = float(engine.bot_wave[wi])
            fill = max(0.6, min(inner_h - 1.0, val * inner_h))
            surf_y = int(math.floor(y_bot + tank_h - 1 - fill))
            is_crest = val > 0.60
            for y in range(y_bot + 1, y_bot + tank_h - 1):
                if y == surf_y:
                    cv.put(gx, y, "≈" if is_crest else "~", OPTICAL_BAND_RGB["cyan"] if is_crest else SE_BAND_RGB["VIEW"])
                elif y > surf_y:
                    col = OPTICAL_BAND_RGB["cyan"] if (is_crest and y <= surf_y + 1) else _dim_rgb(SE_BAND_RGB["VIEW"], 0.82)
                    cv.put(gx, y, "▓", col)


def _render_hud_top(engine: PrismFluidEngine, cols: int, fps: float, color: bool) -> str:
    t = engine.telemetry
    if engine.scene == "prism":
        res_name = {4: "4-CLASSIC", 7: "7-ROYGBIV", 12: "12-POLES"}[engine.band_resolution]
        detail = f"BANDS:{res_name}  PHASE:{engine.matter_phase.upper()}  R_rew:{t.rework_ratio:.2f}({t.rework_tier.upper()})"
    elif engine.scene in ("mixer", "sidechain"):
        detail = f"PRESET:{engine.tank_mode.upper()}  R_rew:{t.rework_ratio:.2f}  DUCK:{engine.sidechain_gain_db:+.1f}dB"
    else:
        detail = f"MASS:{t.envelope_mass_compression:.2f}x  SIDEBANDS:{t.envelope_sideband_novelty*100:.1f}%"

    raw = f" PRISM FLUID  [{engine.scene.upper()}]  {detail}  REPO:{t.repo_name} ({t.raw_total_tokens:,}->{t.compressed_total_tokens:,})  {fps:4.1f}fps"
    line = raw[:cols].ljust(cols)
    if not color:
        return line
    return f"\x1b[1;38;2;242;246;255;48;2;18;24;38m{line}\x1b[0m"


def _render_hud_bottom(cols: int, color: bool) -> str:
    txt = " [1]Prism [2]Tanks [3]Sidechain [4]Env(A)*B  [b]4/7/12-Bands  [w]Preset(Raw/Lean/Seam/Decomp/Duck/ADSR)  [Space]Kick  [+]Hydrate  [q]Quit"
    line = txt[:cols].ljust(cols)
    if not color:
        return line
    return f"\x1b[38;2;165;177;205;48;2;18;24;38m{line}\x1b[0m"


def render_fluid_frame(
    engine: PrismFluidEngine,
    *,
    cols: int | None = None,
    rows: int | None = None,
    color: bool = True,
    fps: float = 30.0,
) -> str:
    """Render one complete, cleanly aligned ASCII/ANSI terminal frame."""
    term_cols = max(60, cols if cols is not None else engine.width)
    term_rows = max(18, rows if rows is not None else engine.height + 2)
    grid_rows = max(14, term_rows - 2)
    if engine.width != term_cols or engine.height != grid_rows:
        engine.resize(term_cols, grid_rows)

    cv = _CellCanvas(term_cols, grid_rows)
    if engine.scene == "prism":
        _draw_prism_scene(cv, engine)
    elif engine.scene in ("mixer", "sidechain"):
        _draw_tanks_scene(cv, engine)
    else:
        _draw_envelope_scene(cv, engine)

    lines = [_render_hud_top(engine, term_cols, fps, color)]
    lines.extend(cv.to_lines(color=color))
    lines.append(_render_hud_bottom(term_cols, color))
    return "\n".join(lines)


# --------------------------------------------------------- Interactive Terminal Loop


def _enable_windows_ansi() -> bool:
    """Enable ANSI virtual-terminal processing on Windows without clobbering existing console flags."""
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetStdHandle.argtypes = (ctypes.c_int32,)
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        kernel32.GetConsoleMode.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
        kernel32.GetConsoleMode.restype = ctypes.c_int
        kernel32.SetConsoleMode.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        kernel32.SetConsoleMode.restype = ctypes.c_int
        handle = kernel32.GetStdHandle(-11)
        invalid = ctypes.c_void_p(-1).value
        if not handle or handle == invalid:
            return False
        mode = ctypes.c_uint32(0)
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except (ImportError, AttributeError, OSError):
        return False


def _poll_key() -> str | None:
    if not sys.stdin.isatty():
        return None
    if os.name == "nt":  # select takes only sockets there
        import msvcrt
        if not msvcrt.kbhit():
            return None
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):  # an arrow or function key: two characters
            if msvcrt.kbhit():
                msvcrt.getwch()
            return None
        return key
    ready, _, _ = select.select([sys.stdin], [], [], 0.0)
    return sys.stdin.read(1) if ready else None


def run_interactive(
    engine: PrismFluidEngine,
    *,
    fps: float = 24.0,
    color: bool = True,
    max_frames: int | None = None,
    width: int | None = None,
    height: int | None = None,
) -> int:
    is_tty = sys.stdout.isatty() and sys.stdin.isatty() and max_frames is None
    frame_interval = 1.0 / max(1.0, float(fps))
    paused = False
    rendered = 0
    smooth_fps = fps

    old_term = None
    if is_tty:
        try:
            import termios
            import tty
            old_term = termios.tcgetattr(sys.stdin.fileno())
            tty.setcbreak(sys.stdin.fileno())
        except Exception:
            old_term = None
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J")
        sys.stdout.flush()

    try:
        while True:
            t0 = time.perf_counter()
            if is_tty:
                key = _poll_key()
                if key:
                    if key in ("q", "Q", "\x03"):
                        break
                    if key == "1":
                        engine.set_scene("prism")
                    elif key == "2":
                        engine.set_scene("mixer")
                    elif key == "3":
                        engine.set_scene("sidechain")
                    elif key == "4":
                        engine.set_scene("envelope")
                    elif key in ("b", "B"):
                        nxt = BAND_RESOLUTIONS[(BAND_RESOLUTIONS.index(engine.band_resolution) + 1) % len(BAND_RESOLUTIONS)]
                        engine.set_band_resolution(nxt)
                    elif key in ("k", "K", " "):
                        if engine.scene == "prism":
                            engine.trigger_error_burst()
                        else:
                            engine.trigger_sidechain_kick(1.0)
                    elif key in ("w", "W"):
                        modes = ("raw", "lean_pocket", "seam_shield", "decompressed_focus", "surgical_duck", "adsr")
                        cur_idx = modes.index(engine.tank_mode) if engine.tank_mode in modes else 0
                        engine.tank_mode = modes[(cur_idx + 1) % len(modes)]
                    elif key == "+":
                        engine.trigger_hydrate()
                    elif key in ("m", "M"):
                        idx = (MATTER_PHASES.index(engine.matter_phase) + 1) % len(MATTER_PHASES)
                        engine.matter_phase = MATTER_PHASES[idx]
                        engine.reset_prism()
                    elif key in ("p", "P"):
                        paused = not paused
                    elif key in ("r", "R"):
                        engine.reset_prism()
                        engine.hydrated_extra = 0
                        engine.sidechain_env = 0.0

            if not paused:
                engine.step()

            ts = shutil.get_terminal_size((104, 30))
            c = width if width is not None else ts.columns
            r = height if height is not None else ts.lines
            frame = render_fluid_frame(engine, cols=c, rows=r, color=color, fps=smooth_fps)
            rendered += 1

            if is_tty:
                sys.stdout.write("\x1b[H" + frame)
                sys.stdout.flush()
            else:
                sys.stdout.write((frame if max_frames == 1 else "\x1b[H" + frame) + "\n")
                sys.stdout.flush()
                if max_frames is not None and rendered >= max_frames:
                    break

            elapsed = time.perf_counter() - t0
            if elapsed > 0:
                smooth_fps = 0.85 * smooth_fps + 0.15 * min(120.0, 1.0 / max(elapsed, frame_interval))
            sleep_for = frame_interval - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)
    except KeyboardInterrupt:
        pass
    finally:
        if is_tty:
            sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
        if old_term is not None:
            try:
                import termios
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_term)
            except Exception:
                pass
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prism Fluid — Live Truecolor ASCII Fluid Lab for Token Spectroscopy & Compression."
    )
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Repository path to scan for real Prism telemetry.")
    parser.add_argument("--scene", choices=SCENES, default="prism", help="Scene to render.")
    parser.add_argument("--bands", type=int, choices=BAND_RESOLUTIONS, default=4, help="Prism band resolution: 4 (classic), 7 (ROYGBIV), or 12 (semantic prime poles).")
    parser.add_argument("--glyph", choices=GLYPH_MODES, default="chamber", help="Surface/fill style.")
    parser.add_argument("--phase", choices=MATTER_PHASES, default="cloud", help="Matter phase for prism scene.")
    parser.add_argument("--fps", type=float, default=24.0, help="Target frames per second.")
    parser.add_argument("--width", type=int, default=None, help="Override terminal width (columns).")
    parser.add_argument("--height", type=int, default=None, help="Override terminal height (rows).")
    parser.add_argument("--warmup", type=int, default=55, help="Warmup steps before rendering --once.")
    parser.add_argument("--once", action="store_true", help="Render one deterministic frame and exit.")
    parser.add_argument("--frames", type=int, default=None, help="Render N frames then exit.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI truecolor escapes (pure ASCII).")
    args = parser.parse_args(argv)

    if os.name == "nt":  # the classic console shows color codes as text until a program switches them on
        _enable_windows_ansi()

    telemetry = scan_repo_telemetry(args.repo)
    ts = shutil.get_terminal_size((104, 30))
    cols = args.width if args.width is not None else ts.columns
    rows = args.height if args.height is not None else ts.lines

    engine = PrismFluidEngine(
        telemetry,
        width=cols,
        height=max(14, rows - 2),
        scene=args.scene,
        glyph_mode=args.glyph,
        matter_phase=args.phase,
        band_resolution=args.bands,
    )

    if args.once:
        for _ in range(max(1, args.warmup)):
            engine.step()
        if args.scene == "sidechain":
            engine.trigger_sidechain_kick(1.0)
            engine.step()
        print(render_fluid_frame(engine, cols=cols, rows=rows, color=not args.no_color, fps=args.fps))
        return 0

    return run_interactive(
        engine,
        fps=args.fps,
        color=not args.no_color,
        max_frames=args.frames,
        width=args.width,
        height=args.height,
    )


if __name__ == "__main__":
    raise SystemExit(main())
