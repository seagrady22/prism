"""Build Prism's Rainbow Dispersion Mesh and verify the five offline assets."""
from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
import json
import math
from pathlib import Path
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

OUT_DIR = Path(__file__).resolve().parent / "out_3d"
NAME = "prism-logo-3d"
WHITE, *BANDS = OPTICAL_PALETTE.values()
DARK, LIGHT = "#070913", "#FAFBFF"
Vec = tuple[float, float, float]
Tri = tuple[int, int, int]


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w - z*v, z*u - x*w, x*v - y*u


def unit(a):
    length = math.sqrt(dot(a, a))
    return tuple(x / length for x in a)


def normal(a, b, c):
    return unit(cross(sub(b, a), sub(c, a)))


def center(*points):
    return tuple(sum(axis) / len(points) for axis in zip(*points))


def rgb(color):
    return tuple(int(color[i:i+2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    return "#" + "".join(f"{round(x + (y-x)*t):02X}" for x, y in zip(rgb(a), rgb(b)))


def hue(p):
    # A full turn around the optical axis, with a slight twist through depth.
    return (math.atan2(p[1], p[0]) - 2.22 + .39*p[2]) / math.tau % 1


def spectrum(p):
    i, t = divmod(7*hue(p), 1)
    return mix(BANDS[int(i)], BANDS[(int(i)+1) % 7], t)


def _rot_x(v: Vec, angle: float) -> Vec:
    c, s = math.cos(angle), math.sin(angle)
    return (v[0], v[1] * c - v[2] * s, v[1] * s + v[2] * c)


def platonic_icosahedron() -> tuple[list[Vec], list[tuple[int, int, int]], list[list[int]]]:
    """Return the exact unit-circumsphere Regular Icosahedron (12 vertices, 20 equilateral faces),
    ordered as 6 exact antipodal pairs (2k, 2k+1) matching Prism's 12 chromatic SE bins and
    rigidly stood upright on its 5-fold polar axis (+Y / -Y) for wobble-free spin."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    inv = 1.0 / math.sqrt(1.0 + phi * phi)
    a, b = inv, phi * inv
    # Rigid rotation around X aligning vertex (0, a, b) onto the +Y pole (0, 1, 0).
    tilt = -math.atan2(phi, 1.0)
    half_axes = (
        (0.0,  a,  b),  # Pair 0: MODEL <-> TYPES       (+Y / -Y poles)
        ( a,  b, 0.0),  # Pair 1: CONTROLLER <-> CONTRACT
        (-a,  b, 0.0),  # Pair 2: VIEW <-> INTERACTION
        ( b, 0.0,  a),  # Pair 3: INTEGRATION <-> UNIT
        (-b, 0.0,  a),  # Pair 4: DOMAIN <-> ARCH
        (0.0, -a,  b),  # Pair 5: PROCESS <-> DEVOPS
    )
    vertices: list[Vec] = []
    for axis in half_axes:
        pos = _rot_x(axis, tilt)
        vertices.append(pos)
        vertices.append((-pos[0], -pos[1], -pos[2]))

    edge_len = 2.0 * a
    adj_sets = {
        i: {j for j in range(12) if j != i and abs(math.dist(vertices[i], vertices[j]) - edge_len) < 1e-6}
        for i in range(12)
    }
    faces: list[tuple[int, int, int]] = []
    for i in range(12):
        for j in sorted(adj_sets[i]):
            if j <= i:
                continue
            for k in sorted(adj_sets[i] & adj_sets[j]):
                if k <= j:
                    continue
                va, vb, vc = vertices[i], vertices[j], vertices[k]
                c = center(va, vb, vc)
                n = normal(va, vb, vc)
                faces.append((i, j, k) if dot(n, c) > 0 else (i, k, j))
    adjacency = [sorted(adj_sets[i]) for i in range(12)]
    return vertices, faces, adjacency


def platonic_octahedron(radius: float, offset: int) -> tuple[list[Vec], list[tuple[int, int, int]]]:
    """Return a concentric Regular Octahedron (6 vertices, 8 equilateral faces) sharing the exact
    same rigid frame as the upright icosahedron so all 8 core faces stay co-normal with the 8 octant faces."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    tilt = -math.atan2(phi, 1.0)
    vertices: list[Vec] = [
        _rot_x(p, tilt)
        for p in (
            ( radius, 0.0, 0.0), (-radius, 0.0, 0.0),
            (0.0,  radius, 0.0), (0.0, -radius, 0.0),
            (0.0, 0.0,  radius), (0.0, 0.0, -radius),
        )
    ]
    faces: list[tuple[int, int, int]] = []
    for sx in (1, -1):
        for sy in (1, -1):
            for sz in (1, -1):
                ids = (
                    offset + (0 if sx > 0 else 1),
                    offset + (2 if sy > 0 else 3),
                    offset + (4 if sz > 0 else 5),
                )
                va, vb, vc = (vertices[idx - offset] for idx in ids)
                c = center(va, vb, vc)
                n = normal(va, vb, vc)
                faces.append(ids if dot(n, c) > 0 else (ids[0], ids[2], ids[1]))
    return vertices, faces


def verify_platonic_scene(scene: dict[str, object]) -> None:
    """Fail closed if outer shell (icosahedron) or inner core (octahedron) departs from exact Platonic regularity."""
    verts: list[Vec] = scene["vertices"]  # type: ignore[assignment]
    faces: list[dict[str, object]] = scene["faces"]  # type: ignore[assignment]
    n_shell = int(scene["shell_vertex_count"])
    if n_shell != 12 or len(verts) != 18:
        raise AssertionError(f"Expected 12 icosahedron + 6 octahedron vertices, got {n_shell}/{len(verts)}")

    shell_faces = [f for f in faces if f["style"] != "core"]
    core_faces = [f for f in faces if f["style"] == "core"]
    if len(shell_faces) != 20 or len(core_faces) != 8:
        raise AssertionError(f"Expected 20 shell + 8 core Platonic faces, got {len(shell_faces)}+{len(core_faces)}")

    # Every shell vertex sits on the unit sphere; every core vertex sits on the concentric core sphere.
    shell_r = [math.sqrt(dot(v, v)) for v in verts[:n_shell]]
    core_r = [math.sqrt(dot(v, v)) for v in verts[n_shell:]]
    if max(abs(r - 1.0) for r in shell_r) > 1e-9:
        raise AssertionError(f"Outer icosahedron vertices are not on unit sphere: {shell_r}")
    if max(core_r) - min(core_r) > 1e-9:
        raise AssertionError(f"Inner octahedron vertices are not concentric: {core_r}")

    for label, group, expected_edges in (("icosahedron", shell_faces, 30), ("octahedron", core_faces, 12)):
        edge_lens: dict[tuple[int, int], float] = {}
        areas: list[float] = []
        for f in group:
            ids = f["ids"]
            va, vb, vc = (verts[i] for i in ids)
            area = 0.5 * math.sqrt(dot(cross(sub(vb, va), sub(vc, va)), cross(sub(vb, va), sub(vc, va))))
            areas.append(area)
            for u, w in ((ids[0], ids[1]), (ids[1], ids[2]), (ids[2], ids[0])):
                edge_lens[tuple(sorted((u, w)))] = math.dist(verts[u], verts[w])
        if len(edge_lens) != expected_edges:
            raise AssertionError(f"{label} expected {expected_edges} edges, got {len(edge_lens)}")
        if max(edge_lens.values()) - min(edge_lens.values()) > 1e-9:
            raise AssertionError(f"{label} edges are not equal length")
        if max(areas) - min(areas) > 1e-9:
            raise AssertionError(f"{label} faces are not congruent equilateral triangles")

    # Every dispersion ray must align strictly co-normally between inner octahedron and outer icosahedron octant faces.
    for inner_idx, outer_idx in scene["rays"]:  # type: ignore[iterable]
        alignment = dot(faces[inner_idx]["n"], faces[outer_idx]["n"])
        if alignment < 1.0 - 1e-9:
            raise AssertionError(f"Dispersion ray ({inner_idx}, {outer_idx}) misaligned: dot={alignment}")


def crystal():
    """Build nested Platonic solids: Regular Icosahedron outer shell + Regular Octahedron white-light core.

    The 8 octant faces of the canonical icosahedron share exact normals (+/-1, +/-1, +/-1)/sqrt(3)
    with the 8 faces of the concentric octahedron core, so all 8 optical dispersion filaments travel
    strictly normal from core to shell with zero geometric irregularity.
    """
    shell_verts, shell_tris, shell_adj = platonic_icosahedron()
    core_verts, core_tris = platonic_octahedron(radius=0.34, offset=len(shell_verts))
    vertices: list[Vec] = shell_verts + core_verts
    faces = []

    def facet(ids, style):
        a, b, c = (vertices[i] for i in ids)
        n = normal(a, b, c)
        p = center(a, b, c)
        if dot(n, p) < 0:
            ids = (ids[0], ids[2], ids[1])
            n = tuple(-v for v in n)
        band = int(7 * hue(p)) % 7
        material = "white" if style == "core" else list(OPTICAL_PALETTE)[1 + band]
        faces.append(dict(ids=ids, n=n, p=p, style=style, material=material, band=band, layer=0))

    # Compute the 8 rotated Regular Octahedron normals first (coordinate-invariant octant matching).
    core_normals = []
    for ids in core_tris:
        a, b, c = (vertices[i] for i in ids)
        n, p = normal(a, b, c), center(a, b, c)
        core_normals.append(tuple(-v for v in n) if dot(n, p) < 0 else n)

    # Build the 20 congruent equilateral faces of the Regular Icosahedron.
    for ids in shell_tris:
        a, b, c = (vertices[i] for i in ids)
        n, p = normal(a, b, c), center(a, b, c)
        if dot(n, p) < 0:
            n = tuple(-v for v in n)
        is_octant = any(dot(n, cn) > 1.0 - 1e-6 for cn in core_normals)
        facet(ids, "window" if is_octant else "facet")

    # Sort shell faces around the spectrum and assign all 12 SE EQ layers evenly (0..11).
    shell_order = sorted(range(len(faces)), key=lambda i: (hue(faces[i]["p"]), faces[i]["p"][2]))
    for rank, idx in enumerate(shell_order):
        faces[idx]["layer"] = rank % 12

    # Build the 8 congruent equilateral faces of the concentric Regular Octahedron core.
    for ids in core_tris:
        facet(ids, "core")

    # Pair each of the 8 core faces with its exact parallel octant face on the outer icosahedron.
    shell_windows = [i for i, f in enumerate(faces) if f["style"] == "window"]
    rays = []
    for i, f in enumerate(faces):
        if f["style"] == "core":
            j = max(shell_windows, key=lambda k: dot(f["n"], faces[k]["n"]))
            shell_windows.remove(j)
            rays.append((i, j))

    # Store color stops once so the SVG and interactive renderers share identical optical coatings.
    for f in faces:
        if f["style"] == "core":
            shade = max(0.0, dot(f["n"], unit((-.65, .8, .35))))
            f["colors"] = ["#FFFFFF", mix("#C0D4FF", WHITE, shade),
                           mix("#6982D3", WHITE, shade)]
        else:
            color = OPTICAL_PALETTE[f["material"]]
            tint = mix(color, spectrum(f["p"]), .65)
            strength = {"facet": .46, "window": .64}[f["style"]]
            f["colors"] = [mix(tint, WHITE, .34), color, mix(tint, "#10143D", strength)]

    scene = dict(
        solid="icosahedron",
        core_solid="octahedron",
        shell_vertex_count=len(shell_verts),
        bin_keys=[
            "MODEL", "TYPES", "CONTROLLER", "CONTRACT", "VIEW", "INTERACTION",
            "INTEGRATION", "UNIT", "DOMAIN", "ARCH", "PROCESS", "DEVOPS",
        ],
        adjacency=shell_adj,
        vertices=vertices,
        faces=faces,
        rays=rays,
        hues=[spectrum(p) if idx < len(shell_verts) else WHITE for idx, p in enumerate(vertices)],
        palette=BANDS,
        pitch=-.22,
        yaw=.25,
        distance=4.6,
        scale=238,
        offset=0,
    )
    verify_platonic_scene(scene)
    return scene


def wavefront(scene):
    """Connect the shell to the inward-facing core with eight open-ended tubes.

    Each tube replaces two triangular patches. Its rims share actual vertex
    indices with both surfaces so even the narrow filaments are watertight.
    """
    vertices = scene["vertices"].copy()
    faces = scene["faces"]
    ports = {i for pair in scene["rays"] for i in pair}
    holes = {}
    triangles: list[tuple[Tri, str]] = []

    def strip(a, b, material):
        for k in range(3):
            i = k-1
            triangles.append(((a[i], a[k], b[k]), material))
            triangles.append(((a[i], b[k], b[i]), material))

    for index, f in enumerate(faces):
        core = f["style"] == "core"
        ids = f["ids"][::-1] if core else f["ids"]
        if index not in ports:
            triangles.append((ids, f["material"]))
            continue
        start = len(vertices)
        for i in ids:
            delta = sub(vertices[i], f["p"])
            vertices.append(tuple(x + d*(.047 if core else .036)
                                  for x, d in zip(f["p"], delta)))
        holes[index] = tuple(range(start, start+3))
        strip(ids, holes[index], f["material"])

    for inner, outer in scene["rays"]:
        a, b = holes[inner], holes[outer][::-1]
        # Choose the cyclic pairing with the least twist.
        def cost(order):
            return sum(math.dist(vertices[i], vertices[j])**2 for i, j in zip(a, order))

        b = min((b[k:] + b[:k] for k in range(3)), key=cost)
        strip(a, b, faces[outer]["material"])

    def coords(p):
        return " ".join(f"{v:.9f}" for v in p)

    obj = [f"mtllib {NAME}.mtl", "o Prism"]
    obj.extend("v " + coords(p) for p in vertices)
    for ids, _ in triangles:
        obj.append("vn " + coords(normal(*(vertices[i] for i in ids))))
    obj.append("s off")
    last = None
    for index, (ids, material) in enumerate(triangles, 1):
        if last != material:
            obj.append("usemtl " + material)
            last = material
        obj.append("f " + " ".join(f"{i+1}//{index}" for i in ids))

    mtl = []
    for name, color in OPTICAL_PALETTE.items():
        diffuse = [v/255 for v in rgb(color)]
        emission = [v*(.92 if name == "white" else .20) for v in diffuse]
        mtl.extend([f"newmtl {name}", "Kd " + coords(diffuse), "Ke " + coords(emission),
                    "Ks 0.95 0.98 1", "Ns 180", "Ni 1.52", "illum 4",
                    "d 0.98" if name == "white" else "d 0.48", ""])
    return "\n".join(obj) + "\n", "\n".join(mtl)


def rotate(point, yaw, pitch):
    x, y, z = point
    x, z = x*math.cos(yaw) + z*math.sin(yaw), z*math.cos(yaw) - x*math.sin(yaw)
    return x, y*math.cos(pitch) - z*math.sin(pitch), z*math.cos(pitch) + y*math.sin(pitch)


def svg(scene, light):
    distance = scene["distance"]

    def view(p):
        return rotate(p, scene["yaw"], scene["pitch"])

    def project(p):
        scale = scene["scale"] * distance / (distance - p[2])
        return (320 + scale*p[0], 320 + scene["offset"] - scale*p[1])

    def xy(p):
        return f"{p[0]:.2f},{p[1]:.2f}"

    pfx = "l3_" if light else "d3_"
    points = [project(view(p)) for p in scene["vertices"]]
    defs = [
        f'<radialGradient id="{pfx}studio"><stop stop-color="#0E1326"/>'
        f'<stop offset="1" stop-color="{DARK}"/></radialGradient>',
        f'<filter id="{pfx}glow" x="-50%" y="-50%" width="200%" height="200%">'
        '<feGaussianBlur stdDeviation="5"/></filter>',
    ]
    elements = []

    def gradient(a, b, colors):
        name = f"{pfx}g{len(defs)}"
        stops = "".join(f'<stop offset="{k/(len(colors)-1):.3f}" stop-color="{c}"/>'
                        for k, c in enumerate(colors))
        defs.append(f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" '
                    f'x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}">'
                    f'{stops}</linearGradient>')
        return f"url(#{name})"

    def halo(p, radius, color, opacity):
        name = f"{pfx}h{color[1:]}"
        if name not in halos:
            halos.add(name)
            defs.append(f'<radialGradient id="{name}"><stop stop-color="{color}"/>'
                        f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>')
        elements.append(f'<circle cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="{radius}" '
                        f'fill="url(#{name})" opacity="{opacity:.3f}"/>')

    def line(a, b, color, width, opacity):
        return (f'<path d="M{xy(a)} L{xy(b)}" stroke="{color}" '
                f'stroke-width="{width:.2f}" opacity="{opacity:.3f}"/>')

    n_shell = scene["shell_vertex_count"]
    halos = set()
    bg = LIGHT if light else f"url(#{pfx}studio)"
    elements.append(f'<rect width="640" height="640" fill="{bg}"/>')
    for i in range(n_shell):
        halo(points[i], 96, scene["hues"][i], .055 if light else .095)

    # Painter's order for transparent convex glass: rear skin, optical
    # filaments and emitter, then the front skin. Sort each pass in depth.
    passes = [[], [], []]
    for f in scene["faces"]:
        p, n = view(f["p"]), view(f["n"])
        eye = unit(sub((0, 0, distance), p))
        facing = dot(n, eye)
        fresnel = .04 + .96*(1 - abs(facing))**5
        if f["style"] == "core":
            if facing <= 0:
                continue
            layer = 1
        else:
            layer = 2 if facing > 0 else 0
        passes[layer].append((p[2], f, fresnel, n))

    origin = project((0, 0, 0))
    emission = []
    for layer, facets in enumerate(passes):
        core = layer == 1
        if core:
            for i, j in scene["rays"]:
                a, b = (project(view(scene["faces"][k]["p"])) for k in (i, j))
                color = OPTICAL_PALETTE[scene["faces"][j]["material"]]
                ray = gradient(a, b, (WHITE, mix(color, WHITE, .62), color))
                elements.extend([line(a, b, ray, 8, .17), line(a, b, ray, 2.4, .95)])
                halo(b, 14, color, .85)
            halo(origin, 148, "#6484EE" if light else WHITE, .54)
        edges = {}
        for depth, f, fresnel, n in sorted(facets, key=lambda item: item[0]):
            ids = f["ids"]
            poly = " ".join(xy(points[i]) for i in ids)
            a, b = sorted((points[i] for i in ids), key=lambda p: math.dist(p, origin))[::2]
            colors = f["colors"]
            if core:
                opacity = 1
            else:
                opacity = {"facet": .58, "window": .44}.get(f["style"], .52)
                opacity = min(.94, opacity + .42*fresnel + (.09 if light else 0))
                if layer == 0:
                    opacity *= .54
                colors = colors[::-1]
            fill = gradient(a, b, colors)
            elements.append(f'<polygon points="{poly}" fill="{fill}" opacity="{opacity:.3f}"/>')
            if core:
                emission.append(f'<polygon points="{poly}" fill="{fill}" stroke="{WHITE}" '
                                'stroke-width="1.6" opacity=".90"/>')
            specular = max(0, dot(n, unit((-.35, .46, 1))))**24
            if specular > .015:
                elements.append(f'<polygon points="{poly}" fill="#FFFFFF" opacity="{.29*specular:.3f}"/>')
            for i, j in zip(ids, ids[1:] + ids[:1]):
                key = tuple(sorted((i, j)))
                edges[key] = max(fresnel, edges.get(key, 0))

        glow, wires = [], []
        for (i, j), fresnel in edges.items():
            a, b = points[i], points[j]
            colors = [scene["hues"][k] if k < n_shell else WHITE for k in (i, j)]
            if light and not core:
                colors = [mix(c, "#203178", .24) for c in colors]
            stroke = gradient(a, b, colors)
            width = (1.1 if layer == 0 else 2.05) + 1.65*fresnel
            opacity = (.36, 1, .97)[layer]
            glow.append(line(a, b, stroke, width*3.6, opacity*.64))
            wires.append(line(a, b, stroke, width, opacity))
            wires.append(line(a, b, "#FFFFFF", width*.38, opacity*(.48+.48*fresnel)))
        elements.extend([f'<g filter="url(#{pfx}glow)">', *glow, '</g>', *wires])
        for i in sorted({v for edge in edges for v in edge}):
            p = points[i]
            color = scene["hues"][i] if i < n_shell else WHITE
            radius = 2.9 if i < n_shell else 2.1
            if layer:
                halo(p, 17, color, .85)
                elements.append(f'<circle cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="{radius}" '
                                f'fill="white" stroke="{color}" stroke-width="1.1"/>')
    elements.extend(emission)
    halo(origin, 58, "#FFFFFF", .82)
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="640" viewBox="0 0 640 640" '
        'role="img" stroke-linecap="round" stroke-linejoin="round">',
        '<title>Prism · Rainbow Dispersion Mesh</title>', '<defs>', *defs, '</defs>',
        *elements, '</svg>', ''
    ])


def viewer_html(scene) -> str:
    """Zero-CDN, self-contained 60fps interactive 3D Canvas studio viewer for Prism."""
    scene_json = json.dumps(scene, separators=(",", ":"))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prism · 3D Rainbow Dispersion Mesh Studio</title>
<style>
  :root {{
    --bg: #070913;
    --panel: rgba(14, 19, 38, 0.82);
    --border: rgba(242, 246, 255, 0.14);
    --fg: #F2F6FF;
    --muted: #9AA7C7;
    --accent: #00E5FF;
  }}
  body.light {{
    --bg: #FAFBFF;
    --panel: rgba(255, 255, 255, 0.88);
    --border: rgba(16, 20, 61, 0.14);
    --fg: #10143D;
    --muted: #516085;
    --accent: #5294FF;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", system-ui, sans-serif;
    transition: background 240ms ease, color 240ms ease;
  }}
  canvas {{
    display: block; width: 100vw; height: 100vh; cursor: grab; touch-action: none;
  }}
  canvas:active {{ cursor: grabbing; }}
  .hud {{
    position: fixed; left: 20px; top: 20px; z-index: 10;
    background: var(--panel); border: 1px solid var(--border);
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border-radius: 14px; padding: 14px 16px; width: 292px;
    box-shadow: 0 18px 48px rgba(0,0,0,0.28);
  }}
  .brand {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }}
  .brand h1 {{ font-size: 13px; letter-spacing: 0.18em; font-weight: 700; }}
  .badge {{ font-size: 10px; color: var(--muted); letter-spacing: 0.06em; }}
  .modes {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 12px; }}
  button {{
    appearance: none; border: 1px solid var(--border); background: transparent;
    color: var(--fg); font-size: 11.5px; font-weight: 500; padding: 7px 9px;
    border-radius: 8px; cursor: pointer; transition: all 140ms ease;
  }}
  button:hover {{ border-color: var(--accent); }}
  button.active {{
    background: linear-gradient(135deg, rgba(186,114,255,0.22), rgba(0,229,255,0.22));
    border-color: var(--accent); font-weight: 600;
  }}
  .row {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 8px; font-size: 11.5px; color: var(--muted); }}
  input[type="range"] {{ flex: 1; accent-color: var(--accent); }}
  .actions {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px; margin-top: 12px; }}
  .hint {{
    position: fixed; right: 20px; bottom: 18px; z-index: 10;
    font-size: 11px; color: var(--muted); background: var(--panel);
    border: 1px solid var(--border); padding: 7px 11px; border-radius: 999px;
    backdrop-filter: blur(10px);
  }}
</style>
</head>
<body>
<canvas id="stage"></canvas>
<div class="hud">
  <div class="brand">
    <h1>PRISM 3D MESH</h1>
    <span class="badge">CODEX · ZERO-CDN</span>
  </div>
  <div class="modes" id="modes">
    <button data-mode="glass" class="active">Glass + Mesh</button>
    <button data-mode="wire">Pure Wireframe</button>
    <button data-mode="caustic">Spectral Caustics</button>
    <button data-mode="explode">Exploded 12-Band</button>
  </div>
  <div class="row">
    <span>Core Light</span>
    <input id="coreSlider" type="range" min="0.2" max="1.6" step="0.05" value="1.0">
  </div>
  <div class="row">
    <span>Explode</span>
    <input id="explodeSlider" type="range" min="0" max="1" step="0.02" value="0">
  </div>
  <div class="actions">
    <button id="spinBtn" class="active">Spin: On</button>
    <button id="themeBtn">Light</button>
    <button id="pngBtn">Export PNG</button>
  </div>
</div>
<div class="hint">Drag to orbit · Scroll to zoom · Double-click to reset</div>
<script>
(() => {{
  const SCENE = {scene_json};
  const canvas = document.getElementById("stage");
  const ctx = canvas.getContext("2d");

  let yaw = SCENE.yaw;
  let pitch = SCENE.pitch;
  let zoom = 1.0;
  let autoSpin = true;
  let lightTheme = false;
  let mode = "glass";
  let coreIntensity = 1.0;
  let explodeAmount = 0.0;
  let dragging = false;
  let lastX = 0, lastY = 0;

  function hexToRgb(h) {{
    return [parseInt(h.slice(1,3),16), parseInt(h.slice(3,5),16), parseInt(h.slice(5,7),16)];
  }}
  function rgbaHex(h, a) {{
    const [r, g, b] = hexToRgb(h);
    return `rgba(${{r}},${{g}},${{b}},${{a}})`;
  }}
  function mixHex(a, b, t) {{
    const ca = hexToRgb(a), cb = hexToRgb(b);
    const r = Math.round(ca[0] + (cb[0]-ca[0])*t);
    const g = Math.round(ca[1] + (cb[1]-ca[1])*t);
    const bl = Math.round(ca[2] + (cb[2]-ca[2])*t);
    return `rgb(${{r}},${{g}},${{bl}})`;
  }}
  function rotate3(p, y, pt) {{
    const cy = Math.cos(y), sy = Math.sin(y);
    const cp = Math.cos(pt), sp = Math.sin(pt);
    const x1 = p[0]*cy + p[2]*sy;
    const z1 = p[2]*cy - p[0]*sy;
    const y2 = p[1]*cp - z1*sp;
    const z2 = z1*cp + p[1]*sp;
    return [x1, y2, z2];
  }}
  function dot3(a, b) {{ return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]; }}
  function norm3(a) {{
    const l = Math.hypot(a[0], a[1], a[2]) || 1;
    return [a[0]/l, a[1]/l, a[2]/l];
  }}

  function resize() {{
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(window.innerWidth * dpr);
    canvas.height = Math.floor(window.innerHeight * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }}
  window.addEventListener("resize", resize);
  resize();

  canvas.addEventListener("pointerdown", (e) => {{
    dragging = true; lastX = e.clientX; lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  }});
  canvas.addEventListener("pointermove", (e) => {{
    if (!dragging) return;
    yaw += (e.clientX - lastX) * 0.0085;
    pitch = Math.max(-1.45, Math.min(1.45, pitch + (e.clientY - lastY) * 0.0085));
    lastX = e.clientX; lastY = e.clientY;
  }});
  const stopDrag = () => {{ dragging = false; }};
  canvas.addEventListener("pointerup", stopDrag);
  canvas.addEventListener("pointercancel", stopDrag);
  canvas.addEventListener("lostpointercapture", stopDrag);
  canvas.addEventListener("wheel", (e) => {{
    if (!e.deltaY) return;
    e.preventDefault();
    zoom = Math.max(0.55, Math.min(2.1, zoom * (e.deltaY > 0 ? 0.93 : 1.07)));
  }}, {{ passive: false }});
  canvas.addEventListener("dblclick", () => {{ yaw = SCENE.yaw; pitch = SCENE.pitch; zoom = 1.0; }});

  document.querySelectorAll("#modes button").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      document.querySelectorAll("#modes button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      mode = btn.dataset.mode;
      if (mode === "explode" && explodeAmount < 0.35) {{
        explodeAmount = 0.55;
        document.getElementById("explodeSlider").value = "0.55";
      }} else if (mode !== "explode" && explodeAmount > 0) {{
        explodeAmount = 0.0;
        document.getElementById("explodeSlider").value = "0";
      }}
    }});
  }});
  document.getElementById("coreSlider").addEventListener("input", (e) => {{ coreIntensity = parseFloat(e.target.value); }});
  document.getElementById("explodeSlider").addEventListener("input", (e) => {{ explodeAmount = parseFloat(e.target.value); }});
  document.getElementById("spinBtn").addEventListener("click", (e) => {{
    autoSpin = !autoSpin;
    e.target.textContent = autoSpin ? "Spin: On" : "Spin: Off";
    e.target.classList.toggle("active", autoSpin);
  }});
  document.getElementById("themeBtn").addEventListener("click", (e) => {{
    lightTheme = !lightTheme;
    document.body.classList.toggle("light", lightTheme);
    e.target.textContent = lightTheme ? "Dark" : "Light";
  }});
  document.getElementById("pngBtn").addEventListener("click", () => {{
    const link = document.createElement("a");
    link.download = `prism-logo-3d-${{mode}}-${{lightTheme ? "light" : "dark"}}.png`;
    link.href = canvas.toDataURL("image/png");
    link.click();
  }});

  let lastTs = performance.now();
  function draw(now) {{
    const dt = Math.min(0.05, (now - lastTs) / 1000);
    lastTs = now;
    if (autoSpin && !dragging) yaw += dt * 0.42;

    const W = window.innerWidth, H = window.innerHeight;
    const cx = W * 0.5, cy = H * 0.5;
    const baseScale = Math.min(W, H) * 0.35 * zoom;
    const dist = SCENE.distance;

    // Studio backdrop
    const bgGrad = ctx.createRadialGradient(cx, cy, 10, cx, cy, Math.max(W, H) * 0.65);
    if (lightTheme) {{
      bgGrad.addColorStop(0, "#FFFFFF");
      bgGrad.addColorStop(1, "#EEF2FC");
    }} else {{
      bgGrad.addColorStop(0, "#101730");
      bgGrad.addColorStop(1, "#060811");
    }}
    ctx.fillStyle = bgGrad;
    ctx.fillRect(0, 0, W, H);

    function project(v3) {{
      const s = baseScale * dist / (dist - v3[2]);
      return [cx + s * v3[0], cy - s * v3[1], v3[2]];
    }}

    const rv = SCENE.vertices.map((v) => rotate3(v, yaw, pitch));
    const pv = rv.map(project);
    const origin = project([0, 0, 0]);

    // Spectral floor caustic pool in caustic/glass modes
    const nShell = SCENE.shell_vertex_count || 12;
    if (mode === "caustic" || mode === "glass") {{
      ctx.save();
      ctx.globalCompositeOperation = lightTheme ? "multiply" : "lighter";
      for (let i = 0; i < nShell; i++) {{
        const p = pv[i];
        const r = baseScale * (mode === "caustic" ? 0.56 : 0.40);
        const g = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
        const col = SCENE.hues[i];
        g.addColorStop(0, col);
        g.addColorStop(1, rgbaHex(col, 0));
        ctx.globalAlpha = Math.min(1, (lightTheme ? 0.045 : (mode === "caustic" ? 0.14 : 0.075)) * coreIntensity);
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, Math.PI * 2); ctx.fill();
      }}
      ctx.restore();
    }}

    // Classify faces into 3 transparent Painter's passes: rear skin, core+rays, front skin
    const passes = [[], [], []];
    const exp = explodeAmount;
    for (let idx = 0; idx < SCENE.faces.length; idx++) {{
      const f = SCENE.faces[idx];
      const isCore = f.style === "core";
      const shiftScale = isCore ? 0 : exp * 0.28;
      const fn = norm3(rotate3(f.n, yaw, pitch));
      const fpBase = rotate3(f.p, yaw, pitch);
      const fp = [fpBase[0] + fn[0]*shiftScale, fpBase[1] + fn[1]*shiftScale, fpBase[2] + fn[2]*shiftScale];
      const eye = norm3([-fp[0], -fp[1], dist - fp[2]]);
      const facing = dot3(fn, eye);
      const fresnel = 0.04 + 0.96 * Math.pow(1 - Math.abs(facing), 5);
      if (isCore && facing <= 0) continue;
      const pts = f.ids.map((vi) => {{
        const v = rv[vi];
        return project([v[0] + fn[0]*shiftScale, v[1] + fn[1]*shiftScale, v[2] + fn[2]*shiftScale]);
      }});
      const layer = isCore ? 1 : (facing > 0 ? 2 : 0);
      passes[layer].push({{ z: fp[2], f, fn, fresnel, pts, isCore }});
    }}

    const lightDir = norm3([-0.35, 0.46, 1.0]);

    for (let layer = 0; layer < 3; layer++) {{
      const group = passes[layer].sort((a, b) => a.z - b.z);

      // Internal white-to-rainbow optical dispersion rays at core pass
      if (layer === 1) {{
        ctx.save();
        ctx.lineCap = "round";
        for (const [i, j] of SCENE.rays) {{
          const fa = SCENE.faces[i], fb = SCENE.faces[j];
          const pa = project(rotate3(fa.p, yaw, pitch));
          const nb = norm3(rotate3(fb.n, yaw, pitch));
          const pb3 = rotate3(fb.p, yaw, pitch);
          const s = exp * 0.28;
          const pb = project([pb3[0]+nb[0]*s, pb3[1]+nb[1]*s, pb3[2]+nb[2]*s]);
          const col = SCENE.palette[fb.band];
          const g = ctx.createLinearGradient(pa[0], pa[1], pb[0], pb[1]);
          g.addColorStop(0, "#FFFFFF");
          g.addColorStop(0.45, mixHex(col, "#FFFFFF", 0.55));
          g.addColorStop(1, col);
          ctx.strokeStyle = g;
          ctx.globalAlpha = Math.min(1, 0.25 * coreIntensity);
          ctx.lineWidth = mode === "caustic" ? 9 : 6;
          ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
          ctx.globalAlpha = Math.min(1, 0.92 * coreIntensity);
          ctx.lineWidth = 2.0;
          ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
        }}
        // Core radial halo
        const hr = baseScale * 0.55 * coreIntensity;
        const hg = ctx.createRadialGradient(origin[0], origin[1], 0, origin[0], origin[1], hr);
        hg.addColorStop(0, lightTheme ? "rgba(100,132,238,0.48)" : "rgba(255,255,255,0.72)");
        hg.addColorStop(0.35, lightTheme ? "rgba(186,114,255,0.16)" : "rgba(242,246,255,0.22)");
        hg.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = hg;
        ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(origin[0], origin[1], hr, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }}

      // Facets + Wireframe Mesh
      for (const item of group) {{
        const {{ f, fn, fresnel, pts, isCore }} = item;
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        ctx.lineTo(pts[1][0], pts[1][1]);
        ctx.lineTo(pts[2][0], pts[2][1]);
        ctx.closePath();

        if (mode !== "wire" || isCore) {{
          const sortedPts = pts.slice().sort((a, b) => Math.hypot(a[0]-origin[0], a[1]-origin[1]) - Math.hypot(b[0]-origin[0], b[1]-origin[1]));
          const grad = ctx.createLinearGradient(sortedPts[0][0], sortedPts[0][1], sortedPts[2][0], sortedPts[2][1]);
          const cols = isCore ? f.colors : f.colors.slice().reverse();
          grad.addColorStop(0, cols[0]);
          grad.addColorStop(0.5, cols[1]);
          grad.addColorStop(1, cols[2]);
          let op = isCore ? Math.min(1, 0.95 * coreIntensity) : ({{ facet: 0.56, window: 0.42 }}[f.style] || 0.52);
          if (!isCore) {{
            op = Math.min(0.94, op + 0.42 * fresnel + (lightTheme ? 0.08 : 0));
            if (mode === "caustic") op *= 0.68;
            if (layer === 0) op *= 0.52;
          }}
          ctx.fillStyle = grad;
          ctx.globalAlpha = op;
          ctx.fill();

          const spec = Math.pow(Math.max(0, dot3(fn, lightDir)), 20);
          if (spec > 0.02) {{
            ctx.fillStyle = "#FFFFFF";
            ctx.globalAlpha = Math.min(0.65, spec * 0.35 * coreIntensity);
            ctx.fill();
          }}
        }}

        // Crisp prismatic wireframe edges
        for (let e = 0; e < 3; e++) {{
          const a = pts[e], b = pts[(e + 1) % 3];
          const ia = f.ids[e], ib = f.ids[(e + 1) % 3];
          let ca = ia < nShell ? SCENE.hues[ia] : "#FFFFFF";
          let cb = ib < nShell ? SCENE.hues[ib] : "#FFFFFF";
          if (lightTheme && !isCore) {{
            ca = mixHex(ca, "#203178", 0.25);
            cb = mixHex(cb, "#203178", 0.25);
          }}
          const eg = ctx.createLinearGradient(a[0], a[1], b[0], b[1]);
          eg.addColorStop(0, ca);
          eg.addColorStop(1, cb);
          const w = (layer === 0 ? 0.9 : 1.75) + 1.35 * fresnel + (mode === "wire" ? 0.55 : 0);
          ctx.strokeStyle = eg;
          ctx.lineWidth = w;
          ctx.globalAlpha = layer === 0 ? 0.35 : (isCore ? 0.95 : 0.92);
          ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();

          if (layer > 0) {{
            ctx.strokeStyle = "#FFFFFF";
            ctx.lineWidth = w * 0.32;
            ctx.globalAlpha = (0.38 + 0.45 * fresnel) * Math.min(1.2, coreIntensity);
            ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
          }}
        }}
      }}
    }}

    // Luminous vertex nodes on front shell (fade out cleanly while facets explode)
    const nodeFade = Math.max(0, 1 - exp * 2.5);
    if (nodeFade > 0.01) {{
      for (let i = 0; i < nShell; i++) {{
        const p = pv[i];
        if (p[2] < -0.2 && mode !== "wire") continue;
        const col = SCENE.hues[i];
        ctx.save();
        const ng = ctx.createRadialGradient(p[0], p[1], 0, p[0], p[1], 11);
        ng.addColorStop(0, col); ng.addColorStop(1, rgbaHex(col, 0));
        ctx.fillStyle = ng; ctx.globalAlpha = Math.min(1, 0.72 * coreIntensity) * nodeFade;
        ctx.beginPath(); ctx.arc(p[0], p[1], 11, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = nodeFade;
        ctx.fillStyle = "#FFFFFF"; ctx.strokeStyle = col; ctx.lineWidth = 1.1;
        ctx.beginPath(); ctx.arc(p[0], p[1], 2.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.restore();
      }}
    }}

    requestAnimationFrame(draw);
  }}
  requestAnimationFrame(draw);
}})();
</script>
</body>
</html>
"""


import re


_EXTERNAL_TEXT_RX = re.compile(
    r"(?:url\s*\(\s*['\"]?\s*(?:https?:|//)|@import\s+['\"]?(?:https?:|//)|"
    r"\bfetch\s*\(\s*['\"](?:https?:|//)|\bimport\s*\(\s*['\"](?:https?:|//))",
    re.IGNORECASE,
)


class _ExternalRefCheck(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.external_refs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for k, v in attrs:
            if not v:
                continue
            low = v.strip().lower()
            if k.lower() in ("src", "href", "xlink:href", "action", "poster", "data") and (
                low.startswith(("http://", "https://", "//"))
            ):
                if not (tag.lower() == "svg" and k.lower() == "xmlns"):
                    self.external_refs.append(f"<{tag} {k}={v!r}>")


def verify_no_external_refs(text: str, *, label: str) -> None:
    """Case-insensitively verify zero external URLs across HTML/SVG attributes, CSS, and scripts."""
    checker = _ExternalRefCheck()
    checker.feed(text)
    matches = _EXTERNAL_TEXT_RX.findall(text)
    if checker.external_refs or matches:
        raise AssertionError(f"External references found in {label}: {checker.external_refs + matches}")


def verify_obj_manifold(obj_text: str, mtl_text: str) -> dict[str, object]:
    """Verify non-empty finite geometry, valid indices, non-degenerate faces, positive volume, MTL match, and watertight 2-manifold."""
    declared_mtls = {
        line.split()[1]
        for line in mtl_text.splitlines()
        if line.strip().startswith("newmtl ") and len(line.split()) >= 2
    }
    verts: list[Vec] = []
    norms: list[Vec] = []
    faces = 0
    signed_vol6 = 0.0
    directed_edges: Counter[tuple[int, int]] = Counter()
    materials: set[str] = set()
    for raw in obj_text.splitlines():
        line = raw.strip()
        if line.startswith("v "):
            coords = tuple(float(c) for c in line.split()[1:])
            if len(coords) != 3 or not all(math.isfinite(c) for c in coords):
                raise AssertionError(f"Invalid OBJ vertex: {line}")
            verts.append(coords)
        elif line.startswith("vn "):
            nc = tuple(float(c) for c in line.split()[1:])
            if len(nc) != 3 or not all(math.isfinite(c) for c in nc) or math.sqrt(dot(nc, nc)) < 1e-6:
                raise AssertionError(f"Invalid OBJ normal: {line}")
            norms.append(nc)
        elif line.startswith("usemtl "):
            mname = line.split()[1]
            if mname not in declared_mtls:
                raise AssertionError(f"OBJ references undeclared material {mname!r}")
            materials.add(mname)
        elif line.startswith("f "):
            parts = line.split()[1:]
            if len(parts) != 3:
                raise AssertionError(f"Non-triangular OBJ face: {line}")
            tri: list[int] = []
            for p in parts:
                v_s, _, vn_s = p.partition("//")
                vi, vni = int(v_s), int(vn_s)
                if not (1 <= vi <= len(verts)) or not (1 <= vni <= len(norms)):
                    raise AssertionError(f"Out-of-range OBJ index: {p} (verts={len(verts)}, norms={len(norms)})")
                tri.append(vi)
            if len(set(tri)) != 3:
                raise AssertionError(f"Collapsed OBJ face with duplicate vertex: {line}")
            va, vb, vc = verts[tri[0] - 1], verts[tri[1] - 1], verts[tri[2] - 1]
            area2 = math.sqrt(dot(cross(sub(vb, va), sub(vc, va)), cross(sub(vb, va), sub(vc, va))))
            if area2 < 1e-9:
                raise AssertionError(f"Degenerate zero-area OBJ face: {line}")
            signed_vol6 += dot(va, cross(vb, vc))
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                directed_edges[(a, b)] += 1
            faces += 1
    if faces == 0 or not verts:
        raise AssertionError("OBJ mesh is empty")
    if signed_vol6 <= 0.0:
        raise AssertionError(f"OBJ mesh has non-positive signed volume ({signed_vol6 / 6.0:.6f})")
    non_manifold = [e for e, c in directed_edges.items() if c != 1 or directed_edges.get((e[1], e[0]), 0) != 1]
    if non_manifold:
        raise AssertionError(f"OBJ mesh is not watertight manifold ({len(non_manifold)} bad half-edges)")
    return {
        "vertices": len(verts),
        "normals": len(norms),
        "faces": faces,
        "volume": round(signed_vol6 / 6.0, 4),
        "materials": sorted(materials),
        "watertight_manifold": True,
    }


def generate_all(out_dir: Path = OUT_DIR) -> dict[str, object]:
    """Generate and verify the 3D rainbow-mesh OBJ/MTL, perspective 3D SVGs, and interactive HTML viewer."""
    scene = crystal()
    obj_text, mtl_text = wavefront(scene)
    dark_svg = svg(scene, light=False)
    light_svg = svg(scene, light=True)
    html_text = viewer_html(scene)

    files = {
        f"{NAME}.obj": obj_text,
        f"{NAME}.mtl": mtl_text,
        f"{NAME}-dark.svg": dark_svg,
        f"{NAME}-light.svg": light_svg,
        f"{NAME}.html": html_text,
    }

    # Verify all generated artifacts in memory BEFORE writing to disk (fail-closed)
    obj_stats = verify_obj_manifold(obj_text, mtl_text)
    svg_stats: dict[str, dict[str, int]] = {}
    all_svg_ids: set[str] = set()
    for sname in (f"{NAME}-dark.svg", f"{NAME}-light.svg"):
        verify_no_external_refs(files[sname], label=sname)
        root = ET.fromstring(files[sname])
        ids = [el.attrib["id"] for el in root.iter() if "id" in el.attrib]
        if len(ids) != len(set(ids)) or (all_svg_ids & set(ids)):
            raise AssertionError(f"Duplicate or cross-SVG colliding IDs detected in {sname}")
        all_svg_ids.update(ids)
        polys = sum(1 for el in root.iter() if el.tag.endswith("polygon"))
        if polys < 24:
            raise AssertionError(f"{sname} has only {polys} polygons (< 24)")
        svg_stats[sname] = {"polygons": polys, "bytes": len(files[sname].encode("utf-8"))}

    verify_no_external_refs(html_text, label=f"{NAME}.html")

    out_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in files.items():
        (out_dir / fname).write_text(content, encoding="utf-8")

    return {
        "obj": obj_stats,
        "svgs": svg_stats,
        "html_bytes": len(html_text.encode("utf-8")),
        "external_refs": 0,
    }


def main() -> int:
    summary = generate_all()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

