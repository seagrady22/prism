"""Pure-stdlib 2D Rainbow Dispersion Mesh Logo Generator for Prism.

The mark is a crystal seen down its axis: nested hexagonal rings, each twisted
against the next and triangulated into a closed mesh. White light sits in the
central core and takes on colour as it travels outward along the twisted struts,
so one turn around the rim reads as the full seven-band Prism spectrum.

The aperture variant opens that core: a white double-ring hexagon frames empty
space, and six overlapping translucent blades spiral from it out to the rim.

See `assets/logo/DESIGN_BRIEF.md` for full palette, anti-Pink-Floyd invariants,
and Done-When oracle requirements.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

OPTICAL_PALETTE: dict[str, str] = {
    "white":  "#F2F6FF",
    "violet": "#BA72FF",
    "blue":   "#5294FF",
    "cyan":   "#00E5FF",
    "green":  "#34D399",
    "amber":  "#FACC15",
    "orange": "#FB923C",
    "red":    "#FF5272",
}
SPECTRUM = [v for k, v in OPTICAL_PALETTE.items() if k != "white"]
WHITE = OPTICAL_PALETTE["white"]
OBSIDIAN = "#0D1224"   # wordmark ink on light backdrops
PAPER = "#FAFBFF"

OUT_DIR = Path(__file__).resolve().parent / "out_2d"
SVG_NS = "http://www.w3.org/2000/svg"

RGB = tuple[float, float, float]
Vec3 = tuple[float, float, float]

# Screen angle (deg) at which violet sits. Puts amber under the key light and the
# naturally deep violet/blue in shade; the reverse turns shaded yellows to mud.
SPECTRUM_START = 35.0
LIGHT_DIR: Vec3 = (-0.42, -0.62, 0.66)  # key light: upper left, toward viewer


# ---------------------------------------------------------------- colour

def _rgb(h: str) -> RGB:
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _hex(c: RGB) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, v)) * 255):02X}" for v in c)


def _to_oklab(c: RGB) -> Vec3:
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _from_oklab(c: Vec3) -> RGB:
    L, a, b = c
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    lin = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    return tuple(12.92 * max(v, 0.0) if v <= 0.0031308  # type: ignore[return-value]
                 else 1.055 * v ** (1 / 2.4) - 0.055 for v in lin)


def mix(a: RGB, b: RGB, t: float) -> RGB:
    """Perceptual (OKLab) blend, so in-between hues stay clean instead of muddy."""
    t = max(0.0, min(1.0, t))
    la, lb = _to_oklab(a), _to_oklab(b)
    return _from_oklab(tuple(x + (y - x) * t for x, y in zip(la, lb)))  # type: ignore[arg-type]


def shade(c: RGB, t: float) -> RGB:
    """Darken by lowering OKLab lightness while lifting chroma, so shadows stay jewel-toned."""
    L, a, b = _to_oklab(c)
    return _from_oklab((L * (1 - t), a * (1 + 0.35 * t), b * (1 + 0.35 * t)))


def spectral(turn: float) -> RGB:
    """Cyclic seven-stop spectrum; `turn` in [0, 1) is one lap of the rim."""
    x = (turn % 1.0) * len(SPECTRUM)
    i = int(x) % len(SPECTRUM)
    return mix(_rgb(SPECTRUM[i]), _rgb(SPECTRUM[(i + 1) % len(SPECTRUM)]), x - int(x))


# ---------------------------------------------------------------- mesh

@dataclass(frozen=True)
class Ring:
    radius: float    # fraction of the outer radius
    twist: float     # degrees clockwise relative to the outer hexagon
    height: float    # relief toward the viewer; only used for shading
    chroma: float    # 0 = white light, 1 = fully dispersed


@dataclass(frozen=True)
class Vertex:
    x: float
    y: float
    z: float
    turn: float      # unwrapped spectral position
    chroma: float

    @property
    def r(self) -> float:
        return math.hypot(self.x, self.y)

    @property
    def colour(self) -> RGB:
        return mix(_rgb(WHITE), spectral(self.turn), self.chroma)


Tri = tuple[Vertex, Vertex, Vertex]

HERO_RINGS = [Ring(1.00, 0, 0.00, 1.00), Ring(0.71, 22, 0.30, 0.97),
              Ring(0.445, 44, 0.47, 0.72), Ring(0.215, 66, 0.56, 0.08)]
MARK_RINGS = [Ring(1.00, 0, 0.00, 1.00), Ring(0.62, 26, 0.34, 0.92),
              Ring(0.29, 52, 0.50, 0.06)]


def _ring_vertex(ring: Ring, i: int) -> Vertex:
    # Colour follows the strut index, not the screen angle, which is what makes
    # each hue spiral out of the core along the twist.
    a = math.radians(-90 + 60 * i + ring.twist)
    turn = (-90 + 60 * i - SPECTRUM_START) / 360
    return Vertex(ring.radius * math.cos(a), ring.radius * math.sin(a),
                  ring.height, turn, ring.chroma)


def _mid(a: Vertex, b: Vertex) -> Vertex:
    # Creasing edge midpoints inward turns a flat split into a cut-gem relief.
    return Vertex((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2 - 0.035,
                  (a.turn + b.turn) / 2, (a.chroma + b.chroma) / 2)


def _split(t: Tri) -> list[Tri]:
    a, b, c = t
    ab, bc, ca = _mid(a, b), _mid(b, c), _mid(c, a)
    return [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]


@dataclass(frozen=True)
class Mesh:
    facets: list[Tri]
    core: list[Tri]
    struts: list[tuple[Vertex, Vertex]]      # primary edges
    hairlines: list[tuple[Vertex, Vertex]]   # geodesic subdivision edges
    nodes: list[list[Vertex]]                # vertices per ring, outer first


def build_mesh(rings: list[Ring], split_bands: int) -> Mesh:
    """Triangulate twisted rings; the outermost `split_bands` bands are subdivided."""
    facets: list[Tri] = []
    struts: list[tuple[Vertex, Vertex]] = []
    hairlines: list[tuple[Vertex, Vertex]] = []
    for band, (outer, inner) in enumerate(zip(rings, rings[1:])):
        for i in range(6):
            o0, o1 = _ring_vertex(outer, i), _ring_vertex(outer, i + 1)
            n0, n1 = _ring_vertex(inner, i), _ring_vertex(inner, i + 1)
            struts += [(n0, o0), (n0, o1), (n0, n1)]
            for tri in ((o0, o1, n0), (n0, o1, n1)):
                if band < split_bands:
                    parts = _split(tri)
                    facets += parts
                    a, b, c = parts[3]
                    hairlines += [(a, b), (b, c), (c, a)]
                else:
                    facets.append(tri)
    last = rings[-1]
    centre = Vertex(0, 0, last.height + 0.07, 0, 0)
    core = [(_ring_vertex(last, i), _ring_vertex(last, i + 1), centre) for i in range(6)]
    return Mesh(facets, core, struts, hairlines,
                [[_ring_vertex(r, i) for i in range(6)] for r in rings])


def _lambert(t: Tri) -> float:
    a, b, c = t
    u = (b.x - a.x, b.y - a.y, b.z - a.z)
    v = (c.x - a.x, c.y - a.y, c.z - a.z)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    if n[2] < 0:
        n = (-n[0], -n[1], -n[2])
    scale = math.hypot(*n) * math.hypot(*LIGHT_DIR)
    return sum(p * q for p, q in zip(n, LIGHT_DIR)) / scale


# ---------------------------------------------------------------- SVG

def _f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


@dataclass(frozen=True)
class Theme:
    shadow: float           # lightness lost by facets facing fully away
    highlight: float        # strength on facets facing the light
    facet_opacity: float
    edge_white: float       # how far primary edges are pushed to white
    edge_opacity: float
    hair_opacity: float
    glow: float             # 0 disables every blur filter
    bloom: float            # core bloom opacity


DARK = Theme(0.36, 0.24, 0.93, 0.62, 0.85, 0.30, 0.55, 0.85)
LIGHT = Theme(0.22, 0.24, 0.97, 0.88, 0.90, 0.42, 0.22, 0.60)
FLAT = Theme(0.24, 0.18, 1.00, 0.90, 0.95, 0.00, 0.00, 0.00)


class Canvas:
    """Collects defs and body markup; ids are prefixed so files can be inlined together."""

    def __init__(self, width: int, height: int, prefix: str, title: str, desc: str):
        self.width, self.height, self.prefix = width, height, prefix
        self.title, self.desc = title, desc
        self.defs: list[str] = []
        self.body: list[str] = []
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"{self.prefix}{self._n}"

    def linear(self, p: tuple[float, float], q: tuple[float, float],
               stops: list[tuple[float, str]]) -> str:
        i = self._id()
        body = "".join(f'<stop offset="{_f(o)}" stop-color="{c}"/>' for o, c in stops)
        self.defs.append(f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{_f(p[0])}" '
                         f'y1="{_f(p[1])}" x2="{_f(q[0])}" y2="{_f(q[1])}">{body}</linearGradient>')
        return f"url(#{i})"

    def radial(self, c: tuple[float, float], r: float,
               stops: list[tuple[float, str, float]]) -> str:
        i = self._id()
        body = "".join(f'<stop offset="{_f(o)}" stop-color="{col}" stop-opacity="{_f(a)}"/>'
                       for o, col, a in stops)
        self.defs.append(f'<radialGradient id="{i}" gradientUnits="userSpaceOnUse" cx="{_f(c[0])}" '
                         f'cy="{_f(c[1])}" r="{_f(r)}">{body}</radialGradient>')
        return f"url(#{i})"

    def blur(self, sigma: float) -> str:
        i = self._id()
        self.defs.append(f'<filter id="{i}" x="-60%" y="-60%" width="220%" height="220%" '
                         f'color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="{_f(sigma)}"/></filter>')
        return f"url(#{i})"

    def add(self, *markup: str) -> None:
        self.body.extend(markup)

    def render(self) -> str:
        return "\n".join([
            f'<svg xmlns="{SVG_NS}" width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}" role="img" '
            f'aria-labelledby="{self.prefix}t {self.prefix}d">',
            f'<title id="{self.prefix}t">{self.title}</title>',
            f'<desc id="{self.prefix}d">{self.desc}</desc>',
            "<defs>", *self.defs, "</defs>", *self.body, "</svg>", ""])


def _lit(c: RGB, lam: float, theme: Theme) -> str:
    d = lam - 0.66   # brightness of a facet lying flat to the viewer
    if d >= 0:
        return _hex(mix(c, (1.0, 1.0, 1.0), min(1.0, d / 0.34) * theme.highlight))
    return _hex(shade(c, min(1.0, -d / 0.50) * theme.shadow))


def _facet_paint(cv: Canvas, tri: Tri, pt, theme: Theme) -> str:
    """Gradient for one facet, from its inner end (nearer white) to its outer end."""
    inner = sorted(tri, key=lambda v: v.r)
    if inner[1].r - inner[0].r > inner[2].r - inner[1].r:
        lo, hi = inner[:1], inner[1:]
    else:
        lo, hi = inner[:2], inner[2:]
    lam = _lambert(tri)

    def end(vs: list[Vertex]) -> tuple[tuple[float, float], RGB]:
        # Average the spectral position, not the colours: blending two distant
        # hues directly would cut across the colour wheel through grey.
        n = len(vs)
        mean = Vertex(*(sum(getattr(v, k) for v in vs) / n for k in ("x", "y", "z", "turn", "chroma")))
        return pt(mean), mean.colour
    (p, c0), (q, c1) = end(lo), end(hi)
    return cv.linear(p, q, [(0, _lit(c0, lam + 0.05, theme)), (1, _lit(c1, lam - 0.05, theme))])


def _rim_paths(cv: Canvas, corners: list[tuple[float, float]],
               breaks: list[float]) -> list[tuple[str, str]]:
    """Cut the hexagonal rim at the seven exact palette stops, not at its corners.

    `breaks` are the eight band limits measured in hexagon sides from corner 0.
    """
    def at(s: float) -> tuple[float, float]:
        i = math.floor(s)
        a, b = corners[i % 6], corners[(i + 1) % 6]
        return a[0] + (b[0] - a[0]) * (s - i), a[1] + (b[1] - a[1]) * (s - i)

    n = len(SPECTRUM)
    paths = []
    for k, (s0, s1) in enumerate(zip(breaks, breaks[1:])):
        between = [float(c) for c in range(math.ceil(s0), math.ceil(s1)) if s0 + 1e-9 < c < s1 - 1e-9]
        line = [at(s) for s in (s0, *between, s1)]
        d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in line)
        paths.append((d, cv.linear(line[0], line[-1], [(0, SPECTRUM[k]), (1, SPECTRUM[(k + 1) % n])])))
    return paths


def draw_mesh(cv: Canvas, mesh: Mesh, theme: Theme, cx: float, cy: float, radius: float,
              stroke: float, node_scale: float) -> None:
    """Paint the crystal: glow, facets, wireframe, rim, nodes, then the white core."""
    def pt(v: Vertex) -> tuple[float, float]:
        return cx + v.x * radius, cy + v.y * radius

    def pts(vs) -> str:
        return " ".join(f"{_f(x)},{_f(y)}" for x, y in map(pt, vs))

    white = _rgb(WHITE)
    n = len(SPECTRUM)
    rim_paths = _rim_paths(cv, [pt(v) for v in mesh.nodes[0]],
                           [(k / n * 360 + SPECTRUM_START + 90) / 60 for k in range(n + 1)])

    if theme.glow:
        soft = cv.blur(radius * 0.085)
        cv.add(f'<g filter="{soft}" opacity="{_f(theme.glow)}" fill="none" '
               f'stroke-width="{_f(radius * 0.075)}" stroke-linecap="round">',
               *[f'<path d="{d}" stroke="{g}"/>' for d, g in rim_paths], "</g>")

    cv.add(f'<g class="lattice" stroke-width="{_f(stroke * 0.45)}" stroke-linejoin="round" '
           f'opacity="{_f(theme.facet_opacity)}">')
    for tri in mesh.facets:
        g = _facet_paint(cv, tri, pt, theme)
        cv.add(f'<polygon class="facet" points="{pts(tri)}" fill="{g}" stroke="{g}"/>')
    cv.add("</g>")

    def line(a: Vertex, b: Vertex, paint: str) -> str:
        (x1, y1), (x2, y2) = pt(a), pt(b)
        return f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}" stroke="{paint}"/>'

    if mesh.hairlines and theme.hair_opacity:
        cv.add(f'<g class="hairlines" stroke-width="{_f(stroke * 0.5)}" stroke-linecap="round" '
               f'opacity="{_f(theme.hair_opacity)}">',
               *[line(a, b, _hex(mix(mix(a.colour, b.colour, 0.5), white, 0.6)))
                 for a, b in mesh.hairlines], "</g>")

    filaments = []
    for a, b in mesh.struts:
        g = cv.linear(pt(a), pt(b), [(0, _hex(mix(a.colour, white, theme.edge_white))),
                                     (1, _hex(mix(b.colour, white, theme.edge_white * 0.8)))])
        filaments.append(line(a, b, g))
    if theme.glow:
        halo = cv.blur(stroke * 2.2)
        cv.add(f'<g filter="{halo}" opacity="{_f(theme.glow * 0.7)}" '
               f'stroke-width="{_f(stroke * 2)}">', *filaments, "</g>")
    cv.add(f'<g class="filaments" stroke-width="{_f(stroke)}" stroke-linecap="round" '
           f'opacity="{_f(theme.edge_opacity)}">', *filaments, "</g>")
    cv.add(f'<g class="rim" fill="none" stroke-width="{_f(stroke * 1.9)}" '
           f'stroke-linecap="round" stroke-linejoin="round">',
           *[f'<path d="{d}" stroke="{g}"/>' for d, g in rim_paths], "</g>")

    core_r = mesh.nodes[-1][0].r * radius
    if theme.bloom:
        g = cv.radial((cx, cy), core_r * 2.5,
                      [(0, "#FFFFFF", 1), (0.36, WHITE, 0.8), (0.62, WHITE, 0.24), (1, WHITE, 0)])
        cv.add(f'<circle class="bloom" cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(core_r * 2.5)}" '
               f'fill="{g}" opacity="{_f(theme.bloom)}"/>')

    if node_scale:
        for depth, ring in enumerate(mesh.nodes[:-1]):
            size = radius * node_scale * (1 - 0.2 * depth)
            for v in ring:
                x, y = pt(v)
                if theme.glow:
                    g = cv.radial((x, y), size * 3.4, [(0, _hex(v.colour), 0.8), (1, _hex(v.colour), 0)])
                    cv.add(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(size * 3.4)}" fill="{g}"/>')
                cv.add(f'<circle class="node" cx="{_f(x)}" cy="{_f(y)}" r="{_f(size)}" fill="#FFFFFF" '
                       f'stroke="{_hex(v.colour)}" stroke-width="{_f(size * 0.55)}"/>')

    # Core facets stay within a whisper of white so the hexagon still reads as cut.
    cv.add('<g class="core" stroke-linejoin="round">')
    for tri in mesh.core:
        tint = mix(white, _rgb("#C3D0F5"), max(0.0, 0.80 - _lambert(tri)) * 1.9)
        a, b, c = tri
        edge = ((pt(a)[0] + pt(b)[0]) / 2, (pt(a)[1] + pt(b)[1]) / 2)
        g = cv.linear(pt(c), edge, [(0, "#FFFFFF"), (0.45, WHITE), (1, _hex(tint))])
        cv.add(f'<polygon class="facet core-facet" points="{pts(tri)}" fill="{g}" '
               f'stroke="{g}" stroke-width="{_f(stroke * 0.45)}"/>')
    cv.add(f'<polygon points="{pts(mesh.nodes[-1])}" fill="none" stroke="#FFFFFF" '
           f'stroke-width="{_f(stroke * 1.3)}"/>', "</g>")


# ---------------------------------------------------------------- aperture

# Radii of the white double ring; the hexagon inside the second stays empty.
RING_OUTER, RING_INNER = 0.42, 0.285
# Blade edge, as (degrees past the blade's rim corner, radius, height). Each edge
# runs from a rim midpoint to an aperture corner; its neighbour is 60 deg on.
SPIRAL = [(-30, math.sqrt(3) / 2, 0.00), (0, 0.735, 0.17), (30, 0.575, 0.25), (60, RING_OUTER, 0.28)]
# Free edge of the sail that each blade lays over the next one.
SAIL = [(60, 1.0, 0.04), (83, 0.765, 0.27), (109, 0.585, 0.34), (120, RING_OUTER, 0.28)]
BLADE_CHROMA = [1.0, 1.0, 0.96, 0.74]


def _blade_hue(s: float) -> float:
    """Unwrapped spectral position `s` hexagon sides clockwise from the top corner.

    Six blades share seven hues: violet to amber get one each and the last blade
    runs from orange to red. Violet sits lower right, as in the closed mesh.
    """
    lap, u = divmod(s - 2, 6)
    x = u if u <= 4 else 4 + (u - 4) * 1.5
    return lap + x / len(SPECTRUM)


# The inverse of `_blade_hue` at the seven palette stops, plus the closing one.
BLADE_BREAKS = [2 + u for u in (0, 1, 2, 3, 4, 4 + 2 / 3, 4 + 4 / 3, 6)]


@dataclass(frozen=True)
class Blade:
    facets: list[Tri]     # this blade's share of the gap-free base
    sail: list[Tri]       # translucent overlap onto the next blade
    edge: list[Vertex]    # free edge of the sail, rim first
    struts: list[tuple[Vertex, Vertex]]
    hairlines: list[tuple[Vertex, Vertex]]


def _polar(deg: float, radius: float, height: float, turn: float, chroma: float) -> Vertex:
    a = math.radians(deg - 90)
    return Vertex(radius * math.cos(a), radius * math.sin(a), height, turn, chroma)


def build_blades() -> list[Blade]:
    """Six congruent blades. Bases tile the annulus and sails all lie above them,
    so every blade overlaps the next, including the last over the first."""
    blades = []
    for i in range(6):
        def edge(points, hues) -> list[Vertex]:
            return [_polar(60 * i + d, r, z, _blade_hue(i + h), c)
                    for (d, r, z), h, c in zip(points, hues, BLADE_CHROMA)]
        tail = edge(SPIRAL, (-0.5, -0.2, -0.12, 0))
        lead = edge([(d + 60, r, z) for d, r, z in SPIRAL], (0.5, 0.2, 0.12, 0))
        free = edge(SAIL, (0.5, 0.25, 0.1, 0))
        tip = _polar(60 * i, 1.0, 0.0, _blade_hue(i), 1.0)
        facets = [(tail[0], tip, tail[1]), (tip, lead[0], tail[1]), (lead[0], lead[1], tail[1]),
                  (tail[1], lead[1], tail[2]), (lead[1], lead[2], tail[2]),
                  (tail[2], lead[2], tail[3]), (lead[2], lead[3], tail[3])]
        sail = [(lead[0], free[0], lead[1]), (free[0], free[1], lead[1]),
                (lead[1], free[1], lead[2]), (free[1], free[2], lead[2]),
                (lead[2], free[2], lead[3])]
        blades.append(Blade(facets, sail, free,
                            [*zip(tail, tail[1:]), (tip, tail[1])],
                            [(tip, lead[1]), (tail[1], lead[1]), (tail[2], lead[1]), (tail[2], lead[2]),
                             (tail[3], lead[2]), (free[0], lead[1]), (free[1], lead[1]),
                             (free[1], lead[2]), (free[2], lead[2])]))
    return blades


@dataclass(frozen=True)
class ApertureTheme:
    facet: Theme            # facet shading and glow strength
    rim_alpha: float        # base opacity at the rim ...
    core_alpha: float       # ... and beside the aperture
    sail_alpha: float
    shadow: str             # cast by each sail onto the blade below
    shadow_alpha: float
    strut_white: float      # how far struts are pushed to white
    hair_alpha: float
    collar: str             # tint between the two white rings
    collar_alpha: float
    casing: str             # line under the rings so white reads on white
    casing_alpha: float
    halo: str
    halo_alpha: float


APERTURE_DARK = ApertureTheme(DARK, 0.58, 0.88, 0.72, "#04060E", 0.55, 0.30, 0.38,
                              WHITE, 0.14, "#8CA4E8", 0.35, WHITE, 0.28)
APERTURE_LIGHT = ApertureTheme(LIGHT, 0.66, 0.92, 0.70, "#1B2550", 0.30, 0.55, 0.60,
                               "#C9D5F7", 0.60, "#7C8FC9", 0.90, "#A9BCF2", 0.55)


def draw_aperture(cv: Canvas, theme: ApertureTheme, cx: float, cy: float, radius: float,
                  stroke: float, node_scale: float) -> None:
    """Paint the blades and rim, then the white double ring around an open centre."""
    def pt(v: Vertex) -> tuple[float, float]:
        return cx + v.x * radius, cy + v.y * radius

    def pts(vs) -> str:
        return " ".join(f"{_f(x)},{_f(y)}" for x, y in map(pt, vs))

    def line(a: Vertex, b: Vertex, paint: str) -> str:
        (x1, y1), (x2, y2) = pt(a), pt(b)
        return f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}" stroke="{paint}"/>'

    white = _rgb(WHITE)
    blades = build_blades()
    corners = [_polar(60 * i, 1.0, 0, _blade_hue(i), 1) for i in range(6)]
    rim_paths = _rim_paths(cv, [pt(v) for v in corners], BLADE_BREAKS)
    cv.add(f'<g filter="{cv.blur(radius * 0.085)}" opacity="{_f(theme.facet.glow)}" fill="none" '
           f'stroke-width="{_f(radius * 0.06)}" stroke-linecap="round">',
           *[f'<path d="{d}" stroke="{g}"/>' for d, g in rim_paths], "</g>")

    for i, blade in enumerate(blades):
        cv.add(f'<g class="blade" data-blade="{i}">')
        for tri in blade.facets:
            # Blades thin out toward the rim and gather density at the aperture.
            depth = (1 - sum(v.r for v in tri) / 3) / (1 - RING_OUTER)
            alpha = theme.rim_alpha + (theme.core_alpha - theme.rim_alpha) * min(1.0, depth * 1.6)
            cv.add(f'<polygon class="facet" points="{pts(tri)}" '
                   f'fill="{_facet_paint(cv, tri, pt, theme.facet)}" fill-opacity="{_f(alpha)}"/>')
        cv.add("</g>")

    cv.add(f'<g class="sail-shadows" filter="{cv.blur(radius * 0.022)}" fill="none" stroke="{theme.shadow}" '
           f'stroke-width="{_f(radius * 0.035)}" stroke-linejoin="round" opacity="{_f(theme.shadow_alpha)}">',
           *[f'<polyline points="{pts(b.edge[1:])}"/>' for b in blades], "</g>")
    for i, blade in enumerate(blades):
        cv.add(f'<g class="sail" data-blade="{i}" fill-opacity="{_f(theme.sail_alpha)}">',
               *[f'<polygon class="sail-facet" points="{pts(tri)}" '
                 f'fill="{_facet_paint(cv, tri, pt, theme.facet)}"/>' for tri in blade.sail], "</g>")

    def tint(a: Vertex, b: Vertex, t: float) -> str:
        return _hex(mix(spectral((a.turn + b.turn) / 2), white, t))

    cv.add(f'<g class="hairlines" stroke-width="{_f(stroke * 0.5)}" stroke-linecap="round" '
           f'opacity="{_f(theme.hair_alpha)}">',
           *[line(a, b, tint(a, b, 0.6)) for blade in blades for a, b in blade.hairlines], "</g>")
    filaments = [line(a, b, tint(a, b, theme.strut_white)) for blade in blades
                 for a, b in (*blade.struts, *zip(blade.edge, blade.edge[1:]))]
    cv.add(f'<g filter="{cv.blur(stroke * 2.2)}" opacity="{_f(theme.facet.glow * 0.8)}" '
           f'stroke-width="{_f(stroke * 2)}">', *filaments, "</g>")
    cv.add(f'<g class="filaments" stroke-width="{_f(stroke)}" stroke-linecap="round">', *filaments, "</g>")
    cv.add(f'<g class="rim" fill="none" stroke-width="{_f(stroke * 1.7)}" '
           f'stroke-linecap="round" stroke-linejoin="round">',
           *[f'<path d="{d}" stroke="{g}"/>' for d, g in rim_paths], "</g>")

    outer = [_polar(60 * i, RING_OUTER, 0.28, 0, 0) for i in range(6)]
    inner = [_polar(60 * i, RING_INNER, 0.40, 0, 0) for i in range(6)]
    rings = (outer, inner)
    cv.add(f'<g class="halo" filter="{cv.blur(radius * 0.03)}" fill="none" stroke="{theme.halo}" '
           f'stroke-linejoin="round" stroke-width="{_f(radius * 0.024)}" opacity="{_f(theme.halo_alpha)}">',
           *[f'<polygon points="{pts(r)}"/>' for r in rings], "</g>")
    cv.add(f'<g class="collar" fill="{theme.collar}">')
    spokes = []
    for i in range(6):
        o0, o1, n0, n1 = outer[i], outer[(i + 1) % 6], inner[i], inner[(i + 1) % 6]
        spokes += [(o0, n0), (o0, n1), (o1, n0)]
        for tri, gain in (((o0, o1, n0), 1.0), ((n0, o1, n1), 0.6)):
            alpha = theme.collar_alpha * gain * (0.7 + 0.5 * _lambert(tri))
            cv.add(f'<polygon class="facet collar-facet" points="{pts(tri)}" fill-opacity="{_f(alpha)}"/>')
    cv.add("</g>")
    if theme.casing_alpha:
        cv.add(f'<g class="casing" fill="none" stroke="{theme.casing}" stroke-linejoin="round" '
               f'stroke-width="{_f(stroke * 3.4)}" opacity="{_f(theme.casing_alpha)}">',
               *[f'<polygon points="{pts(r)}"/>' for r in rings], "</g>")
    cv.add(f'<g class="spokes" stroke-width="{_f(stroke * 0.95)}" opacity="0.88">',
           *[line(a, b, WHITE) for a, b in spokes], "</g>")
    cv.add(f'<g fill="none" stroke="{WHITE}" stroke-linejoin="round">',
           f'<polygon class="aperture-ring" points="{pts(outer)}" stroke-width="{_f(stroke * 2.2)}"/>',
           f'<polygon class="aperture-ring" points="{pts(inner)}" stroke-width="{_f(stroke * 1.8)}"/>', "</g>")

    def node(v: Vertex, size: float, colour: str, fill: str) -> None:
        x, y = pt(v)
        g = cv.radial((x, y), size * 3.4, [(0, colour, 0.8), (1, colour, 0)])
        cv.add(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(size * 3.4)}" fill="{g}"/>',
               f'<circle class="node" cx="{_f(x)}" cy="{_f(y)}" r="{_f(size)}" fill="{fill}" '
               f'stroke="{colour}" stroke-width="{_f(size * 0.55)}"/>')

    size = radius * node_scale
    for blade, corner in zip(blades, corners):
        node(corner, size, _hex(corner.colour), "#FFFFFF")
        for v, scale in ((blade.facets[0][0], 0.8), (blade.facets[0][2], 0.8),
                         (blade.edge[1], 0.65), (blade.edge[2], 0.6)):
            node(v, size * scale, _hex(spectral(v.turn)), "#FFFFFF")
    ring_node = theme.casing if theme.casing_alpha else WHITE
    for ring, scale in ((outer, 0.95), (inner, 0.75)):
        for v in ring:
            node(v, size * scale, ring_node, WHITE)


# ---------------------------------------------------------------- wordmark

Point = tuple[float, float]
CAP, STEM = 92.0, 18.0


def _ribbon(line: list[Point], width: float) -> list[Point]:
    """Outline a polyline at constant width with mitred joints."""
    h = width / 2
    left: list[Point] = []
    right: list[Point] = []
    for i, (x, y) in enumerate(line):
        dirs = []
        for a, b in ((i - 1, i), (i, i + 1)):
            if a >= 0 and b < len(line):
                dx, dy = line[b][0] - line[a][0], line[b][1] - line[a][1]
                d = math.hypot(dx, dy)
                dirs.append((-dy / d, dx / d))
        nx, ny = sum(d[0] for d in dirs), sum(d[1] for d in dirs)
        k = h / (nx * dirs[0][0] + ny * dirs[0][1])
        left.append((x + nx * k, y + ny * k))
        right.append((x - nx * k, y - ny * k))
    return left + right[::-1]


def _bowl(width: float, base: float) -> list[Point]:
    h, cut = STEM / 2, 13.0
    return _ribbon([(h, h), (width - h - cut, h), (width - h, h + cut),
                    (width - h, base - cut), (width - h - cut, base), (h, base)], STEM)


def _glyphs() -> dict[str, tuple[float, list[list[Point]]]]:
    h, cut, mid = STEM / 2, 12.0, CAP / 2
    stem = [(0.0, 0.0), (STEM, 0.0), (STEM, CAP), (0.0, CAP)]
    s = [(78.0, h), (h + cut, h), (h, h + cut), (h, mid - cut), (h + cut, mid),
         (82 - h - cut, mid), (82 - h, mid + cut), (82 - h, CAP - h - cut),
         (82 - h - cut, CAP - h), (4.0, CAP - h)]
    m = [(0.0, CAP), (0.0, 0.0), (19.0, 0.0), (54.0, 52.0), (89.0, 0.0), (108.0, 0.0),
         (108.0, CAP), (90.0, CAP), (90.0, 30.5), (54.0, 84.0), (18.0, 30.5), (18.0, CAP)]
    return {"P": (80, [stem, _bowl(80, 55)]),
            "R": (84, [stem, _bowl(82, 51), [(34, 51), (55, 51), (84, CAP), (62.5, CAP)]]),
            "I": (STEM, []),
            "S": (82, [_ribbon(s, STEM)]),
            "M": (108, [m])}


def draw_wordmark(cv: Canvas, x: float, y: float, tracking: float, ink: str = "") -> float:
    """Draw PRISM; the I is a seven-facet slice of the mesh. Returns the right edge.

    A solid `ink` means a light backdrop: the I then deepens instead of paling.
    """
    on_light = bool(ink)
    ink = ink or cv.linear((0, y), (0, y + CAP), [(0, "#FFFFFF"), (0.5, WHITE), (1, "#C9D4F2")])
    for name, (width, shapes) in _glyphs().items():
        if name == "I":
            # Zigzag strip: 7 triangles between two rails, one per optical band.
            n = len(SPECTRUM)
            step = CAP / (n - 1)
            zig = [(x, y)] + [(x + (STEM if k % 2 == 0 else 0), y + k * step)
                              for k in range(n)] + [(x + (0 if n % 2 else STEM), y + CAP)]
            cv.add('<g class="glyph" data-glyph="I" stroke-linejoin="round">')
            for k in range(n):
                tri = zig[k:k + 3]
                c = _rgb(SPECTRUM[k])
                g = cv.linear(tri[0], tri[2], [(0, _hex(shade(c, 0.14) if on_light else mix(c, _rgb(WHITE), 0.30))),
                                              (1, SPECTRUM[k])])
                p = " ".join(f"{_f(a)},{_f(b)}" for a, b in tri)
                cv.add(f'<polygon class="band" points="{p}" fill="{g}" stroke="{g}" stroke-width="0.4"/>')
            if on_light:
                # Crisp dark casing lifts light-mode cyan/green/amber I contrast above 3:1 against paper.
                cv.add(f'<rect class="i-casing" x="{_f(x)}" y="{_f(y)}" width="{_f(STEM)}" '
                       f'height="{_f(CAP)}" fill="none" stroke="{ink}" stroke-width="1.8"/>')
            cv.add("</g>")
        else:
            d = "".join("M" + "L".join(f"{_f(x + a)} {_f(y + b)}" for a, b in _clockwise(s)) + "Z"
                        for s in shapes)
            cv.add(f'<path class="glyph" data-glyph="{name}" d="{d}" fill="{ink}"/>')
        x += width + tracking
    return x - tracking


def _signed_area(p: list[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def _clockwise(p: list[Point]) -> list[Point]:
    # Overlapping parts must wind the same way or nonzero fill would punch holes.
    return p if _signed_area(p) > 0 else p[::-1]


# ---------------------------------------------------------------- files

DESC = ("A twisted hexagonal crystal mesh. White light in the central core disperses outward "
        "through triangular facets into violet, blue, cyan, green, amber, orange and red.")

APERTURE_DESC = ("An open hexagonal aperture. A white double-ring hexagon frames empty space while six "
                 "overlapping translucent blades spiral outward through violet, blue, cyan, green, "
                 "amber, orange and red.")


def _backdrop(cv: Canvas, c: Point, r: float, inner: str, outer: str, corner: float = 0) -> None:
    g = cv.radial(c, r, [(0, inner, 1), (1, outer, 1)])
    cv.add(f'<rect class="backdrop" width="{cv.width}" height="{cv.height}" rx="{_f(corner)}" fill="{g}"/>')


def render_dark() -> str:
    cv = Canvas(640, 640, "pd", "Prism", DESC)
    _backdrop(cv, (320, 320), 430, "#0E1326", "#070913")
    draw_mesh(cv, build_mesh(HERO_RINGS, 2), DARK, 320, 320, 236, 1.5, 0.0165)
    return cv.render()


def render_light() -> str:
    cv = Canvas(640, 640, "pl", "Prism", DESC)
    _backdrop(cv, (320, 320), 450, "#FFFFFF", PAPER)
    draw_mesh(cv, build_mesh(HERO_RINGS, 2), LIGHT, 320, 320, 236, 1.5, 0.0165)
    return cv.render()


def render_mark() -> str:
    cv = Canvas(512, 512, "pm", "Prism", DESC)
    draw_mesh(cv, build_mesh(MARK_RINGS, 0), FLAT, 256, 256, 246, 5.0, 0)
    return cv.render()


def render_wordmark() -> str:
    cv = Canvas(960, 280, "pw", "PRISM", DESC)
    _backdrop(cv, (156, 140), 800, "#0E1326", "#070913", 28)
    draw_mesh(cv, build_mesh(HERO_RINGS, 1), DARK, 156, 140, 100, 0.9, 0.02)
    draw_wordmark(cv, 314, 140 - CAP / 2, 50)
    return cv.render()


def render_wordmark_light() -> str:
    cv = Canvas(960, 280, "pwl", "PRISM", DESC)
    _backdrop(cv, (156, 140), 800, PAPER, PAPER, 28)
    draw_mesh(cv, build_mesh(HERO_RINGS, 1), LIGHT, 156, 140, 100, 0.9, 0.02)
    draw_wordmark(cv, 314, 140 - CAP / 2, 50, OBSIDIAN)
    return cv.render()


def render_aperture_dark() -> str:
    cv = Canvas(640, 640, "pad", "Prism Aperture", APERTURE_DESC)
    _backdrop(cv, (320, 320), 430, "#0E1326", "#070913")
    draw_aperture(cv, APERTURE_DARK, 320, 320, 236, 1.5, 0.0175)
    return cv.render()


def render_aperture_light() -> str:
    cv = Canvas(640, 640, "pal", "Prism Aperture", APERTURE_DESC)
    _backdrop(cv, (320, 320), 450, "#FFFFFF", PAPER)
    draw_aperture(cv, APERTURE_LIGHT, 320, 320, 236, 1.5, 0.0175)
    return cv.render()


def render_aperture_wordmark() -> str:
    cv = Canvas(960, 280, "paw", "PRISM", APERTURE_DESC)
    _backdrop(cv, (156, 140), 800, "#0E1326", "#070913", 28)
    draw_aperture(cv, APERTURE_DARK, 156, 140, 100, 0.9, 0.021)
    draw_wordmark(cv, 314, 140 - CAP / 2, 50)
    return cv.render()


FILES = {
    "prism-logo-2d-dark.svg": (render_dark, 640, 640),
    "prism-logo-2d-light.svg": (render_light, 640, 640),
    "prism-logo-2d-mark.svg": (render_mark, 512, 512),
    "prism-logo-2d-wordmark.svg": (render_wordmark, 960, 280),
    "prism-logo-2d-wordmark-light.svg": (render_wordmark_light, 960, 280),
    "prism-logo-2d-aperture-dark.svg": (render_aperture_dark, 640, 640),
    "prism-logo-2d-aperture-light.svg": (render_aperture_light, 640, 640),
    "prism-logo-2d-aperture-wordmark.svg": (render_aperture_wordmark, 960, 280),
}


# ---------------------------------------------------------------- checks

class LogoError(Exception):
    """A generated SVG broke one of the design-brief invariants."""


_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_COORDS = {"x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "width", "height", "rx", "points", "d",
           "offset", "opacity", "stdDeviation", "stroke-width", "stop-opacity", "fill-opacity"}


def _numbers(e: ET.Element, key: str) -> list[float]:
    """Every number in an attribute; raises if anything else (nan, inf) is left over."""
    raw = e.get(key, "0")
    if re.sub(r"[\s,%MLZ]", "", _NUMBER.sub("", raw)):
        raise ValueError(f"{key}={raw[:40]!r}")
    return [float(v) for v in _NUMBER.findall(raw)]


def _extent(e: ET.Element) -> list[Point]:
    """Points that bound a painted element (none for defs and groups)."""
    tag = e.tag.split("}")[1]
    if tag in ("polygon", "polyline", "path"):
        v = _numbers(e, "d" if tag == "path" else "points")
        return list(zip(v[::2], v[1::2], strict=True))
    if tag == "line":
        x1, y1, x2, y2 = (_numbers(e, k)[0] for k in ("x1", "y1", "x2", "y2"))
        return [(x1, y1), (x2, y2)]
    if tag == "circle":
        x, y, r = (_numbers(e, k)[0] for k in ("cx", "cy", "r"))
        return [(x - r, y - r), (x + r, y + r)]
    if tag == "rect":
        x, y, w, h = (_numbers(e, k)[0] for k in ("x", "y", "width", "height"))
        return [(x, y), (x + w, y + h)]
    return []


_URL_REF_RX = re.compile(r"url\s*\(\s*([^)]+)\s*\)", re.IGNORECASE)
_EXTERNAL_URL_RX = re.compile(r"(?:https?:|//)", re.IGNORECASE)


def _round_pt(p: Point) -> tuple[int, int]:
    return round(p[0] * 10), round(p[1] * 10)


def verify_svg_text(name: str, text: str, width: int, height: int) -> tuple[dict[str, object], set[str]]:
    """Verify rendered SVG XML, geometry tiling, visibility, and local-only references in memory."""
    def need(ok: bool, why: str) -> None:
        if not ok:
            raise LogoError(f"{name}: {why}")

    root = ET.fromstring(text)
    need(root.tag == f"{{{SVG_NS}}}svg", "root is not <svg>")
    need((root.get("width"), root.get("height"), root.get("viewBox"))
         == (str(width), str(height), f"0 0 {width} {height}"), "wrong canvas size")

    elements = list(root.iter())
    tags = {e.tag.split("}")[1] for e in elements}
    need(not tags & {"script", "image", "text", "use", "foreignObject", "style"}, "non-vector content")
    need("transform" not in {k.lower() for e in elements for k in e.attrib}, "unexpected transform attribute")

    # Enforce strict local-only references on parsed XML attributes (blocks protocol-relative // too)
    ids: list[str] = []
    refs: set[str] = set()
    for e in elements:
        eid = e.get("id")
        if eid is not None:
            ids.append(eid)
        for k, v in e.attrib.items():
            kl = k.lower()
            if kl in ("opacity", "fill-opacity", "stroke-opacity") and float(v) <= 0.0 and e.tag.split("}")[1] != "stop":
                raise LogoError(f"{name}: invisible element {e.tag.split('}')[1]} ({k}={v})")
            if kl != "xmlns" and _EXTERNAL_URL_RX.search(v):
                raise LogoError(f"{name}: external or protocol-relative reference in {k}={v!r}")
            for m in _URL_REF_RX.finditer(v):
                target = m.group(1).strip().strip("'\"")
                need(target.startswith("#"), f"non-local url() reference {target!r}")
                refs.add(target[1:])
            if kl in ("href", "xlink:href", "src"):
                need(v.startswith("#"), f"non-local {k} reference {v!r}")
                refs.add(v[1:])

    id_set = set(ids)
    need(len(ids) == len(id_set), "duplicate ids")
    need(refs <= id_set, f"dangling references {sorted(refs - id_set)}")

    paints = {v for e in elements for k, v in e.attrib.items() if k in ("fill", "stroke", "stop-color")}
    colours = {v for v in paints if v != "none" and not v.startswith("url(#")}
    bad = sorted(c for c in colours if not re.fullmatch(r"#[0-9A-F]{6}", c))
    need(not bad, f"colours outside 8-bit sRGB {bad}")
    missing = set(OPTICAL_PALETTE.values()) - colours
    need(not missing, f"palette colours never painted {sorted(missing)}")

    for e in elements:
        try:
            for key in _COORDS & set(e.attrib):
                _numbers(e, key)
            extent = _extent(e)
        except ValueError as exc:
            raise LogoError(f"{name}: bad number in <{e.tag.split('}')[1]}>: {exc}") from exc
        need(all(0 <= x <= width and 0 <= y <= height for x, y in extent), f"{e.attrib} leaves the viewBox")

    facets: list[list[Point]] = []
    core = 0
    for e in elements:
        classes = (e.get("class") or "").split()
        if "facet" in classes:
            p = [tuple(map(float, q.split(","))) for q in e.get("points", "").split()]
            need(len(p) == 3, "facet is not a triangle")
            facets.append(p)
            core += "core-facet" in classes
    areas = [_signed_area(p) for p in facets]
    need(len(facets) >= 24, f"only {len(facets)} facets")
    need(min(areas) > 0.5, "inverted or degenerate facet")

    # Edge-incidence & uniqueness check (catches equal-area duplicate triangles / overlapping swaps)
    facet_keys = [tuple(sorted(_round_pt(q) for q in p)) for p in facets]
    need(len(facet_keys) == len(set(facet_keys)), "duplicate facet detected")
    edge_counts: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
    for p in facets:
        rp = [_round_pt(q) for q in p]
        for a, b in ((rp[0], rp[1]), (rp[1], rp[2]), (rp[2], rp[0])):
            ek = (a, b) if a <= b else (b, a)
            edge_counts[ek] = edge_counts.get(ek, 0) + 1
    need(max(edge_counts.values()) <= 2, "non-manifold overlapping facet edge detected")

    # Same-sign facets whose areas sum to the hexagon's tile it with no gap or overlap.
    xs, ys = zip(*[q for p in facets for q in p])
    cx_m, cy_m = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    radius = (max(ys) - min(ys)) / 2
    hexagon = 1.5 * math.sqrt(3) * radius ** 2
    need(abs((max(xs) - min(xs)) / 2 - radius * math.sqrt(3) / 2) < 0.05, "silhouette is not hexagonal")
    if "aperture" in name:
        by_class = {c: [e for e in elements if e.get("class") == c] for c in ("blade", "sail", "aperture-ring")}
        need(len(by_class["blade"]) == len(by_class["sail"]) == 6, "expected six overlapping blades")
        for sail_g in by_class["sail"]:
            sail_tris = [c for c in sail_g if "sail-facet" in (c.get("class") or "").split()]
            need(len(sail_tris) >= 1, "sail group is missing sail-facet triangles")
            for st in sail_tris:
                sp = [tuple(map(float, q.split(","))) for q in st.get("points", "").split()]
                need(len(sp) == 3 and _signed_area(sp) > 0.5, "degenerate or inverted sail facet")
        rings = [_extent(e) for e in by_class["aperture-ring"]]
        need([len(r) for r in rings] == [6, 6], "aperture is not a double hexagonal ring")
        need(core == 0, "aperture centre is filled")
        # Verify both rings are centered in the silhouette and inner ring is strictly nested inside outer
        for r_pts in rings:
            rcx = sum(q[0] for q in r_pts) / 6
            rcy = sum(q[1] for q in r_pts) / 6
            need(math.hypot(rcx - cx_m, rcy - cy_m) < 0.5, "aperture ring is displaced from centre")
        r_outer = [math.hypot(q[0] - cx_m, q[1] - cy_m) for q in rings[0]]
        r_inner = [math.hypot(q[0] - cx_m, q[1] - cy_m) for q in rings[1]]
        need(0 < max(r_inner) < min(r_outer) < radius, "aperture rings are not strictly concentric and nested")
        hole = abs(_signed_area(rings[1]))
        hexagon -= hole
    else:
        need(core == 6, "core is not a hexagonal fan")
    need(abs(sum(areas) / hexagon - 1) < 2e-3, "facets do not tile the silhouette")

    has_backdrop = any(e.get("class") == "backdrop" for e in elements)
    expect_backdrop = not name.endswith("-mark.svg")
    need(has_backdrop == expect_backdrop, f"backdrop mismatch (expected {expect_backdrop}, got {has_backdrop})")

    glyph_els = [e for e in elements if e.get("data-glyph")]
    glyphs = "".join(e.get("data-glyph", "") for e in glyph_els)
    need(glyphs == ("PRISM" if "wordmark" in name else ""), f"wrong glyphs {glyphs!r}")
    if "wordmark" in name:
        i_el = next(e for e in glyph_els if e.get("data-glyph") == "I")
        bands = [c for c in i_el if "band" in (c.get("class") or "").split()]
        need(len(bands) == len(SPECTRUM), f"wordmark I expected {len(SPECTRUM)} bands, got {len(bands)}")
        for b in bands:
            bp = [tuple(map(float, q.split(","))) for q in b.get("points", "").split()]
            need(len(bp) == 3 and abs(_signed_area(bp)) > 0.5, "degenerate wordmark I band")
    return {"facets": len(facets), "bytes": len(text.encode("utf-8"))}, id_set


def verify_svg(path: Path, width: int, height: int) -> dict[str, object]:
    """Re-read a written SVG and check it against the brief."""
    stats, _ = verify_svg_text(path.name, path.read_text(encoding="utf-8"), width, height)
    return stats


def generate_all(out_dir: Path = OUT_DIR) -> dict[str, object]:
    """Render and verify all 2D SVGs in memory before publishing atomically (fail-closed)."""
    staged: dict[str, str] = {}
    summary: dict[str, object] = {}
    owner: dict[str, str] = {}

    for name, (render, width, height) in FILES.items():
        svg_text = render()
        stats, id_set = verify_svg_text(name, svg_text, width, height)
        for eid in sorted(id_set):
            if eid in owner:  # would cross-wire gradients when inlined on one page
                raise LogoError(f"{name}: id {eid!r} also used by {owner[eid]}")
            owner[eid] = name
        staged[name] = svg_text
        summary[name] = stats

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, svg_text in staged.items():
        tmp = out_dir / f".{name}.tmp"
        tmp.write_text(svg_text, encoding="utf-8")
        tmp.replace(out_dir / name)
    return summary


def main() -> int:
    try:
        summary = generate_all()
    except (LogoError, ET.ParseError) as exc:
        print(f"FAULT {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
