#!/usr/bin/env python3
"""Generate Prism's dark & light Spectral Token Separation & Surgical Editing SVGs.

Pure Python standard library (zero external dependencies). Run from repo root:
    python3 assets/diagrams/build_spectral_diagram.py
"""
from __future__ import annotations

from html import escape
from pathlib import Path
from xml.etree import ElementTree

OUT_DIR = Path(__file__).resolve().parent

DARK = {
    "bg": "#070913",
    "panel": "#0D1224",
    "subpanel": "#111830",
    "code_bg": "#090D1C",
    "border": "#24314E",
    "border_strong": "#334770",
    "ink": "#F2F6FF",
    "muted": "#98A6C8",
    "dim": "#6E7EA6",
    "accent": "#00E5FF",
    "violet": "#BA72FF",
    "blue": "#5294FF",
    "cyan": "#00E5FF",
    "green": "#34D399",
    "amber": "#FACC15",
    "orange": "#FB923C",
    "red": "#FF5272",
    "slate": "#94A3B8",
    "lavender": "#D0B8FF",
    "mint": "#6EE7B7",
    "gold": "#FCD34D",
    "rose": "#F472B6",
    "diff_del_bg": "#3A1322",
    "diff_add_bg": "#0D2F26",
    "chip_alpha": "0.14",
    "chip_stroke_alpha": "0.58",
    "glow_bg": "#10213D",
}

LIGHT = {
    "bg": "#FAFBFF",
    "panel": "#FFFFFF",
    "subpanel": "#F3F6FD",
    "code_bg": "#F7F9FE",
    "border": "#D2DCF0",
    "border_strong": "#A9BBE0",
    "ink": "#0D1224",
    "muted": "#475575",
    "dim": "#647494",
    "accent": "#00749E",
    "violet": "#7C3AED",
    "blue": "#2563EB",
    "cyan": "#0284C7",
    "green": "#059669",
    "amber": "#B45309",
    "orange": "#D95D00",
    "red": "#DC2650",
    "slate": "#475569",
    "lavender": "#6D28D9",
    "mint": "#047857",
    "gold": "#B45309",
    "rose": "#BE185D",
    "diff_del_bg": "#FEE2E8",
    "diff_add_bg": "#DCFCE7",
    "chip_alpha": "0.12",
    "chip_stroke_alpha": "0.52",
    "glow_bg": "#E6F4FF",
}

FONT_SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'
FONT_MONO = 'ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace'


def _t(
    x: float,
    y: float,
    text: str,
    *,
    fill: str,
    size: float = 11,
    weight: str = "500",
    mono: bool = False,
    anchor: str = "start",
    spacing: str = "",
) -> str:
    ff = FONT_MONO if mono else FONT_SANS
    ls = f' letter-spacing="{spacing}"' if spacing else ""
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-family=\'{ff}\' '
        f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}"{ls}>'
        f"{escape(text)}</text>"
    )


def _chip(
    x: float,
    y: float,
    w: float,
    h: float,
    label: str,
    color: str,
    p: dict[str, str],
    *,
    highlight: bool = False,
    size: float = 9.5,
) -> str:
    fill_op = "0.24" if highlight else p["chip_alpha"]
    stroke_w = "1.8" if highlight else "1"
    stroke_op = "1" if highlight else p["chip_stroke_alpha"]
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
        f'fill="{color}" fill-opacity="{fill_op}" stroke="{color}" '
        f'stroke-opacity="{stroke_op}" stroke-width="{stroke_w}"/>'
        + _t(
            x + w / 2,
            y + h / 2 + 3.4,
            label,
            fill=p["ink"] if highlight else color,
            size=size,
            weight="700" if highlight else "600",
            mono=True,
            anchor="middle",
        )
    )


def build_svg(p: dict[str, str], theme_name: str) -> str:
    parts: list[str] = []
    parts.append(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 726" width="1200" height="726" '
        f'role="img" aria-labelledby="title desc">\n'
        f"<title id=\"title\">Prism Spectral Token Separation and Closed-Loop Surgical Model Editing ({theme_name})</title>\n"
        "<desc id=\"desc\">Diagram showing how Prism separates a raw token stream on local CPU into Hz frequency bands, "
        "7-band optical colors and 12 semantic primes, and 12 software engineering domains, enabling a coding model to "
        "hydrate and alter only the target band while locking types, ABI contracts, and 1-hop callers, then return an exact surgical diff.</desc>\n"
        "<defs>\n"
        '  <linearGradient id="rainbowV" x1="0" y1="0" x2="0" y2="1">\n'
        f'    <stop offset="0%" stop-color="{p["violet"]}"/>\n'
        f'    <stop offset="18%" stop-color="{p["blue"]}"/>\n'
        f'    <stop offset="36%" stop-color="{p["cyan"]}"/>\n'
        f'    <stop offset="52%" stop-color="{p["green"]}"/>\n'
        f'    <stop offset="68%" stop-color="{p["amber"]}"/>\n'
        f'    <stop offset="84%" stop-color="{p["orange"]}"/>\n'
        f'    <stop offset="100%" stop-color="{p["red"]}"/>\n'
        "  </linearGradient>\n"
        '  <linearGradient id="rainbowH" x1="0" y1="0" x2="1" y2="0">\n'
        f'    <stop offset="0%" stop-color="{p["violet"]}"/>\n'
        f'    <stop offset="25%" stop-color="{p["blue"]}"/>\n'
        f'    <stop offset="50%" stop-color="{p["cyan"]}"/>\n'
        f'    <stop offset="75%" stop-color="{p["green"]}"/>\n'
        f'    <stop offset="100%" stop-color="{p["orange"]}"/>\n'
        "  </linearGradient>\n"
        f'  <marker id="arrAccent" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">\n'
        f'    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{p["accent"]}"/>\n'
        "  </marker>\n"
        f'  <marker id="arrGreen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">\n'
        f'    <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{p["green"]}"/>\n'
        "  </marker>\n"
        "</defs>\n"
    )

    # Outer canvas
    parts.append(
        f'<rect x="1" y="1" width="1198" height="724" rx="18" fill="{p["bg"]}" '
        f'stroke="{p["border"]}" stroke-width="1.5"/>'
    )

    # Top spectral hairline accent
    parts.append('<rect x="24" y="12" width="1152" height="3" rx="1.5" fill="url(#rainbowH)" opacity="0.9"/>')

    # Header
    parts.append(f'<circle cx="34" cy="36" r="4" fill="{p["accent"]}"/>')
    parts.append(
        _t(
            46,
            40,
            "PRISM  ·  SPECTRAL TOKEN SEPARATION & CLOSED-LOOP SURGICAL EDITING",
            fill=p["accent"],
            size=11,
            weight="700",
            mono=True,
            spacing="1.4",
        )
    )
    parts.append(
        _t(
            28,
            64,
            "Receive a token stream  →  bin by Hz frequency, optical color & engineering domain  →  alter only the target band  →  return exact changes",
            fill=p["ink"],
            size=14.2,
            weight="600",
        )
    )
    parts.append(f'<line x1="24" y1="80" x2="1176" y2="80" stroke="{p["border"]}" stroke-width="1"/>')

    # =========================================================================
    # COLUMN 1: RAW TOKEN STREAM ("WHITE LIGHT")  x=24..210 (w=186)
    # =========================================================================
    parts.append(
        f'<rect x="24" y="96" width="186" height="486" rx="14" fill="{p["panel"]}" '
        f'stroke="{p["border"]}" stroke-width="1.2"/>'
    )
    parts.append(_t(38, 118, "01 · INPUT STREAM", fill=p["muted"], size=10, weight="700", mono=True, spacing="1.1"))
    parts.append(_t(38, 140, 'Raw "White Light"', fill=p["ink"], size=14.5, weight="700"))
    parts.append(_t(38, 156, "Unseparated token stream", fill=p["muted"], size=11, weight="400"))

    # Stream code box
    parts.append(
        f'<rect x="36" y="170" width="162" height="292" rx="10" fill="{p["code_bg"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    # Subtle rainbow bar hinting fused bands
    parts.append('<rect x="191" y="178" width="4" height="276" rx="2" fill="url(#rainbowV)" opacity="0.85"/>')

    raw_items = [
        ("abi.h", "C ABI / structs"),
        ("schema.hpp", "C++20 types"),
        ("router.py", "API routes"),
        ("engine.cpp", "hot compute"),
        ("billing.py", "domain math"),
        ("caller.cpp", "1-hop caller"),
        ("test_eng.cpp", "unit asserts"),
        ("deploy.yml", "CI pipeline"),
        ("runbook.md", "4k-tok docs"),
    ]
    for i, (fname, role) in enumerate(raw_items):
        ry = 194 + i * 30
        if i > 0:
            parts.append(
                f'<line x1="44" y1="{ry - 16}" x2="184" y2="{ry - 16}" '
                f'stroke="{p["border"]}" stroke-opacity="0.55" stroke-width="1"/>'
            )
        parts.append(_t(46, ry - 1, fname, fill=p["ink"], size=10.5, weight="600", mono=True))
        parts.append(_t(46, ry + 11, role, fill=p["dim"], size=9.2, weight="500", mono=True))

    # Bottom callout in Col 1
    parts.append(
        f'<rect x="36" y="474" width="162" height="94" rx="10" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(_t(46, 494, "WHY FLAT FAILS", fill=p["red"], size=9.5, weight="700", mono=True, spacing="0.8"))
    parts.append(_t(46, 513, "Flat context blends", fill=p["muted"], size=10.8))
    parts.append(_t(46, 528, "30-line ABI contracts", fill=p["muted"], size=10.8))
    parts.append(_t(46, 543, "with 4,000-line docs —", fill=p["muted"], size=10.8))
    parts.append(_t(46, 558, "truncation breaks seams.", fill=p["ink"], size=10.8, weight="600"))

    # Refraction arrows 1 -> 2
    for target_y, col in [(198, p["cyan"]), (340, p["violet"]), (494, p["blue"])]:
        parts.append(
            f'<path d="M 210 316 C 224 316, 222 {target_y}, 235 {target_y}" '
            f'fill="none" stroke="{col}" stroke-width="1.8" stroke-opacity="0.85" marker-end="url(#arrAccent)"/>'
        )

    # =========================================================================
    # COLUMN 2: PRISM CPU SPECTRAL DISPERSION  x=236..700 (w=464)
    # =========================================================================
    parts.append(
        f'<rect x="236" y="96" width="464" height="486" rx="14" fill="{p["panel"]}" '
        f'stroke="{p["border_strong"]}" stroke-width="1.4"/>'
    )
    parts.append(
        _t(
            252,
            118,
            "02 · PRISM LOCAL CPU DISPERSION (ZERO DEPS · ZERO LLM CALLS)",
            fill=p["accent"],
            size=9.8,
            weight="700",
            mono=True,
            spacing="0.6",
        )
    )

    # --- Card 2A: Frequency (Hz Bands & Platonic 4-Shell) ---
    parts.append(
        f'<rect x="248" y="130" width="440" height="142" rx="11" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(
        _t(262, 149, "A. FREQUENCY (Hz) — 1D Radix-2 FFT · 8 Octaves · Platonic 4-Shell", fill=p["ink"], size=11.3, weight="700")
    )

    # Frequency spectrum bar chart (12 bars spanning Low-Hz -> Mid-Hz -> High-Hz)
    bar_spec = [
        (0.76, p["violet"]), (0.64, p["violet"]), (0.82, p["blue"]), (0.58, p["blue"]),
        (0.92, p["cyan"]), (0.85, p["cyan"]), (0.72, p["green"]), (0.62, p["green"]),
        (0.46, p["amber"]), (0.52, p["orange"]), (0.38, p["red"]), (0.30, p["red"]),
    ]
    bx0, by_base, bw, bgap, max_h = 266, 218, 26, 8, 52
    for idx, (frac, col) in enumerate(bar_spec):
        bh = round(max_h * frac)
        bx = bx0 + idx * (bw + bgap)
        parts.append(
            f'<rect x="{bx}" y="{by_base - bh}" width="{bw}" height="{bh}" rx="4" '
            f'fill="{col}" fill-opacity="0.82"/>'
        )
    # Dashed zone dividers
    for div_x in (398, 534):
        parts.append(
            f'<line x1="{div_x}" y1="162" x2="{div_x}" y2="248" '
            f'stroke="{p["border_strong"]}" stroke-dasharray="3 3" stroke-width="1"/>'
        )
    parts.append(_t(330, 234, "LOW-Hz · DC/Dipole", fill=p["violet"], size=8.8, weight="700", mono=True, anchor="middle"))
    parts.append(_t(330, 246, "128–512+ tok (map)", fill=p["dim"], size=8.3, weight="600", mono=True, anchor="middle"))
    parts.append(_t(466, 234, "MID-Hz · Quadrupole", fill=p["cyan"], size=8.8, weight="700", mono=True, anchor="middle"))
    parts.append(_t(466, 246, "16–64 tok (functions)", fill=p["dim"], size=8.3, weight="600", mono=True, anchor="middle"))
    parts.append(_t(604, 234, "HIGH-Hz · Nyquist", fill=p["orange"], size=8.8, weight="700", mono=True, anchor="middle"))
    parts.append(_t(604, 246, "2–8 tok (exact lines)", fill=p["dim"], size=8.3, weight="600", mono=True, anchor="middle"))
    parts.append(
        _t(
            262,
            264,
            "Low-Hz architecture map stays frozen; pull exact High-Hz lines only where you edit.",
            fill=p["muted"],
            size=10.1,
        )
    )

    # --- Card 2B: Optical Color (7-Band ROYGBIV) & 12 Semantic Primes ---
    parts.append(
        f'<rect x="248" y="280" width="440" height="124" rx="11" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(
        _t(262, 299, "B. COLOR & SEMANTIC PRIMES — 7-Band ROYGBIV + 12 Prime Poles", fill=p["ink"], size=11.3, weight="700")
    )

    roygbiv = [
        ("Violet", "Concepts", p["violet"]),
        ("Blue", "Actions", p["blue"]),
        ("Cyan", "Types", p["cyan"]),
        ("Green", "Literals", p["green"]),
        ("Amber", "Keywords", p["amber"]),
        ("Orange", "Ops", p["orange"]),
        ("Red", "Syntax", p["red"]),
    ]
    px0, py0, pw, ph, pgap = 260, 310, 56, 44, 4
    for i, (cname, crole, col) in enumerate(roygbiv):
        px = px0 + i * (pw + pgap)
        parts.append(
            f'<rect x="{px}" y="{py0}" width="{pw}" height="{ph}" rx="7" '
            f'fill="{col}" fill-opacity="{p["chip_alpha"]}" stroke="{col}" '
            f'stroke-opacity="{p["chip_stroke_alpha"]}" stroke-width="1.2"/>'
        )
        parts.append(f'<rect x="{px + 6}" y="{py0 + 5}" width="{pw - 12}" height="3" rx="1.5" fill="{col}"/>')
        parts.append(_t(px + pw / 2, py0 + 23, cname, fill=col, size=9.6, weight="700", anchor="middle"))
        parts.append(_t(px + pw / 2, py0 + 36, crole, fill=p["muted"], size=8.6, weight="600", anchor="middle"))

    parts.append(
        _t(
            262,
            375,
            "12 Primes (ENT..ERR) → Rework Risk R = (SEP+ORD+END)/(BND+0.01)",
            fill=p["ink"],
            size=9.5,
            weight="600",
            mono=True,
        )
    )
    parts.append(
        _t(
            262,
            393,
            "High R auto-loosens to warm_contour / seam_shield to prevent fix → fix thrashing.",
            fill=p["muted"],
            size=10.1,
        )
    )

    # --- Card 2C: Engineering Domains (12 SE Bands · 6 Major <-> 6 Minor) ---
    parts.append(
        f'<rect x="248" y="412" width="440" height="158" rx="11" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(
        _t(262, 431, "C. DOMAIN MAPPING — 12 SE Bands (6 Major Logic ↔ 6 Minor Seams)", fill=p["ink"], size=11.3, weight="700")
    )

    # Row 1: Air / Seams (Keep Crisp)
    parts.append(_t(262, 459, "AIR · SEAMS (1.15–1.5:1)", fill=p["cyan"], size=8.6, weight="700", mono=True))
    parts.append(_chip(398, 444, 58, 22, "TYPES", p["cyan"], p))
    parts.append(_chip(462, 444, 74, 22, "CONTRACT", p["gold"], p))
    parts.append(_chip(542, 444, 52, 22, "UNIT", p["green"], p))
    parts.append(_t(602, 459, "locked crisp", fill=p["muted"], size=9.0, mono=True))

    # Row 2: Mid / Active Logic
    parts.append(_t(262, 493, "MID · LOGIC (3–4:1)", fill=p["blue"], size=8.6, weight="700", mono=True))
    parts.append(_chip(398, 478, 70, 22, "MODEL ★", p["blue"], p, highlight=True))
    parts.append(_chip(474, 478, 54, 22, "CTRL", p["orange"], p))
    parts.append(_chip(534, 478, 46, 22, "VIEW", p["rose"], p))
    parts.append(_chip(586, 478, 44, 22, "DOM", p["violet"], p))
    parts.append(_chip(636, 478, 42, 22, "ARCH", p["lavender"], p))

    # Row 3: Sub / Bulk (Hard Limiter)
    parts.append(_t(262, 527, "SUB · BULK (8–12:1)", fill=p["slate"], size=8.6, weight="700", mono=True))
    parts.append(_chip(398, 512, 56, 22, "UI/UX", p["rose"], p))
    parts.append(_chip(460, 512, 62, 22, "INTEG", p["mint"], p))
    parts.append(_chip(528, 512, 68, 22, "DEVOPS", p["red"], p))
    parts.append(_chip(602, 512, 76, 22, "PROCESS", p["slate"], p))

    parts.append(
        _t(
            262,
            556,
            "Form (Minor seams) stays pinned while Solo (Major target ★) hydrates on demand.",
            fill=p["muted"],
            size=10.1,
        )
    )

    # Arrow 2 -> 3
    parts.append(
        f'<line x1="700" y1="340" x2="725" y2="340" stroke="{p["accent"]}" '
        'stroke-width="2" marker-end="url(#arrAccent)"/>'
    )

    # =========================================================================
    # COLUMN 3: MODEL RECEIVES CHARACTERIZED STREAM  x=726..936 (w=210)
    # =========================================================================
    parts.append(
        f'<rect x="726" y="96" width="210" height="486" rx="14" fill="{p["panel"]}" '
        f'stroke="{p["border"]}" stroke-width="1.2"/>'
    )
    parts.append(_t(740, 118, "03 · MODEL RECEIVES", fill=p["muted"], size=10, weight="700", mono=True, spacing="1.1"))
    parts.append(_t(740, 140, "Characterized Stream", fill=p["ink"], size=14.5, weight="700"))
    parts.append(_t(740, 156, "Binned, addressed & guarded", fill=p["muted"], size=11))

    recv_cards = [
        ("[TYPES:full]", "abi.h · schema.hpp", "Seam locked (1.2:1)", p["cyan"], False),
        ("[MODEL:full] ★", "engine.cpp::solve", "Hydrated L42–L88 (High-Hz)", p["blue"], True),
        ("[MODEL:stub]", "caller.cpp::run", "1-hop call guard kept", p["lavender"], False),
        ("[UNIT:full]", "test_engine.cpp", "Invariants kept intact", p["green"], False),
        ("[DEVOPS:addr]", "deploy.yml · runbook", "Ducked to 1-line address", p["slate"], False),
    ]
    for i, (tag, fname, note, col, active) in enumerate(recv_cards):
        cy = 170 + i * 62
        bg_c = p["glow_bg"] if active else p["code_bg"]
        sw = "1.8" if active else "1"
        dash = ' stroke-dasharray="4 2"' if "stub" in tag else ""
        parts.append(
            f'<rect x="738" y="{cy}" width="186" height="54" rx="9" fill="{bg_c}" '
            f'stroke="{col}" stroke-opacity="{"0.95" if active else "0.55"}" stroke-width="{sw}"{dash}/>'
        )
        parts.append(_t(748, cy + 16, tag, fill=col, size=9.6, weight="700", mono=True))
        parts.append(_t(748, cy + 31, fname, fill=p["ink"], size=10.3, weight="700", mono=True))
        parts.append(_t(748, cy + 45, note, fill=p["muted"], size=9.4))

    # Session metadata box
    parts.append(
        f'<rect x="738" y="486" width="186" height="82" rx="10" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(_t(748, 505, "SESSION GUARANTEES", fill=p["accent"], size=9.3, weight="700", mono=True, spacing="0.8"))
    parts.append(_t(748, 523, "prefix_sha256 : FROZEN", fill=p["green"], size=9.8, weight="600", mono=True))
    parts.append(_t(748, 540, "R_rework      : 0.48 (low)", fill=p["ink"], size=9.8, weight="500", mono=True))
    parts.append(_t(748, 557, "1-hop guards  : ACTIVE", fill=p["ink"], size=9.8, weight="500", mono=True))

    # Arrow 3 -> 4
    parts.append(
        f'<line x1="936" y1="340" x2="961" y2="340" stroke="{p["accent"]}" '
        'stroke-width="2" marker-end="url(#arrAccent)"/>'
    )

    # =========================================================================
    # COLUMN 4: SURGICAL ALTERATION & EXACT RETURN  x=962..1176 (w=214)
    # =========================================================================
    parts.append(
        f'<rect x="962" y="96" width="214" height="486" rx="14" fill="{p["panel"]}" '
        f'stroke="{p["green"]}" stroke-opacity="0.7" stroke-width="1.4"/>'
    )
    parts.append(_t(976, 118, "04 · EXACT RETURN", fill=p["green"], size=10, weight="700", mono=True, spacing="1.1"))
    parts.append(_t(976, 140, "Band-Isolated Edit", fill=p["ink"], size=14.5, weight="700"))
    parts.append(_t(976, 156, "Alters only target span", fill=p["muted"], size=11))

    # Surgical diff box
    parts.append(
        f'<rect x="974" y="170" width="190" height="176" rx="10" fill="{p["code_bg"]}" '
        f'stroke="{p["border_strong"]}" stroke-width="1.1"/>'
    )
    parts.append(_t(984, 189, "engine.cpp::solve", fill=p["blue"], size=10.3, weight="700", mono=True))
    parts.append(_t(984, 203, "L42–L88 · [MODEL] only", fill=p["dim"], size=9.2, mono=True))

    # Red deleted lines
    parts.append(f'<rect x="980" y="213" width="178" height="34" rx="5" fill="{p["diff_del_bg"]}"/>')
    parts.append(_t(986, 227, "- for (auto x : v)", fill=p["red"], size=9.7, weight="600", mono=True))
    parts.append(_t(986, 241, "-   acc += scalar(x);", fill=p["red"], size=9.7, weight="600", mono=True))

    # Green added lines
    parts.append(f'<rect x="980" y="253" width="178" height="48" rx="5" fill="{p["diff_add_bg"]}"/>')
    parts.append(_t(986, 267, "+ // C++20 batch span", fill=p["green"], size=9.7, weight="600", mono=True))
    parts.append(_t(986, 281, "+ return batch_span(", fill=p["green"], size=9.7, weight="600", mono=True))
    parts.append(_t(986, 295, "+   std::span{v});", fill=p["green"], size=9.7, weight="600", mono=True))

    parts.append(_chip(984, 312, 170, 24, "ONLY [MODEL] ALTERED", p["green"], p, highlight=True, size=9.4))

    # Verification invariants box
    parts.append(
        f'<rect x="974" y="358" width="190" height="210" rx="10" fill="{p["subpanel"]}" '
        f'stroke="{p["border"]}" stroke-width="1"/>'
    )
    parts.append(_t(984, 378, "WHY THIS MATTERS", fill=p["green"], size=9.5, weight="700", mono=True, spacing="0.8"))
    checks = [
        ("✓", "Types & ABI untouched", p["cyan"]),
        ("✓", "1-hop callers preserved", p["lavender"]),
        ("✓", "0 drift in other bands", p["blue"]),
        ("✓", "Blast-cone tests pass", p["green"]),
        ("✓", "Phase-Delta Δφ aligned", p["amber"]),
        ("✓", "Binary X-Ray / ASan ok", p["orange"]),
    ]
    for i, (mark, txt, col) in enumerate(checks):
        yy = 403 + i * 27
        parts.append(_t(985, yy, mark, fill=col, size=11.5, weight="700", mono=True))
        parts.append(_t(1002, yy, txt, fill=p["ink"], size=10.8, weight="500"))

    # =========================================================================
    # BOTTOM CLOSED-LOOP FEEDBACK & CAPABILITY STRIP  y=598..704
    # =========================================================================
    # Closed-loop return line from Col 4 bottom back into Col 2 Domain target
    parts.append(
        f'<path d="M 1069 582 L 1069 596 L 470 596 L 470 584" '
        f'fill="none" stroke="{p["green"]}" stroke-width="1.8" stroke-dasharray="5 3" marker-end="url(#arrGreen)"/>'
    )

    parts.append(
        f'<rect x="24" y="610" width="1152" height="96" rx="14" fill="{p["panel"]}" '
        f'stroke="{p["border"]}" stroke-width="1.2"/>'
    )
    parts.append(
        _t(
            42,
            633,
            "CLOSED-LOOP ENGINEERING STACK  ·  ONE SPECTRAL ENGINE FOR REFACTORING, C++20 APPS & VERIFIED EDITS",
            fill=p["accent"],
            size=10,
            weight="700",
            mono=True,
            spacing="1.0",
        )
    )

    pillars = [
        ("REFACTORING", "Eidophone Nodal Cuts · Blast-Cone Waves", p["blue"]),
        ("C++20 & NATIVE", "#include Cones · Py→C++ Tagger · Binary X-Ray", p["cyan"]),
        ("AUDITS & CLONES", "1-WL Isomers · Chiral Guards · Phase-Delta Δφ", p["violet"]),
        ("VERIFICATION", ".ac Invariants · Prompt-Lint · SPL MicroVMs", p["green"]),
    ]
    pw_card, pgap_card = 270, 12
    for i, (title, sub, col) in enumerate(pillars):
        cx = 42 + i * (pw_card + pgap_card)
        parts.append(
            f'<rect x="{cx}" y="646" width="{pw_card}" height="46" rx="9" fill="{p["subpanel"]}" '
            f'stroke="{col}" stroke-opacity="0.52" stroke-width="1.1"/>'
        )
        parts.append(f'<rect x="{cx}" y="646" width="4" height="46" rx="2" fill="{col}"/>')
        parts.append(_t(cx + 14, 664, title, fill=col, size=9.6, weight="700", mono=True, spacing="0.7"))
        parts.append(_t(cx + 14, 681, sub, fill=p["muted"], size=10.1, weight="500"))

    parts.append("\n</svg>\n")
    return "\n".join(parts)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, palette in (("dark", DARK), ("light", LIGHT)):
        out = OUT_DIR / f"prism-spectral-editing-{name}.svg"
        svg = build_svg(palette, name)
        out.write_text(svg, encoding="utf-8")
        ElementTree.parse(out)
        print(f"wrote {out} ({out.stat().st_size:,} bytes, valid XML)")


if __name__ == "__main__":
    main()
