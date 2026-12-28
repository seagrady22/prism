"""Regression tests for Prism v0.26 geospatial, wikitext, and cross-library graph fixes.

Covers five empirical defects uncovered on real open-license corpora (Vol. 072):
1. Minified GeoJSON/TopoJSON semantic summaries & multiline <gpx>/<kml> XML headers (lang_tier91.py).
2. Extension Collision #10: ISO 19136 OGC .gml XML vs GameMaker Language .gml (lang_registry.py + lang_tier91.py).
3. .geojsonl cap-45 blind tail elimination (lang_tier244.py) & compact .prj/.wkt signatures (lang_tier96.py).
4. Wikitext bullet-list compression inversion & ARCH band parity with Markdown (lang_tier244.py + skeleton_types.py).
5. False cross-library Python cycles from self-owned symbols, dunders, local params, and docstrings (eidophone.py).
"""
from __future__ import annotations

import json

from prism.eidophone import build_code_graph_from_sources, find_rootless_cycles
from prism.lang_registry import resolve_extractor_name
from prism.skeleton import extract_skeleton, hydrate_spans, infer_se_band
from prism.skeleton_types import split_source_lines


def _assert_lossless_disjoint(events, source: str) -> None:
    lines = split_source_lines(source)
    assert events, "expected at least one SkeletonEvent"
    seen_ids: set[str] = set()
    prev_end = 0
    covered: set[int] = set()
    for ev in events:
        assert ev.event_id not in seen_ids, f"duplicate event_id: {ev.event_id}"
        seen_ids.add(ev.event_id)
        assert 1 <= ev.start_line <= ev.end_line <= len(lines), ev
        assert ev.start_line > prev_end, f"overlap {prev_end} >= {ev.start_line}"
        prev_end = ev.end_line
        covered.update(range(ev.start_line, ev.end_line + 1))
    nonblank = {i for i, ln in enumerate(lines, 1) if ln.strip()}
    assert nonblank <= covered, f"uncovered non-blank lines: {sorted(nonblank - covered)[:8]}"


# ------------------------------------------------------------------ 1. Minified GeoJSON & multiline GPX


def test_minified_geojson_and_topojson_emit_structural_summary() -> None:
    fc = {
        "type": "FeatureCollection",
        "name": "ne_110m_admin_0_countries",
        "features": [
            {"type": "Feature", "properties": {"NAME": f"Country_{i}"}, "geometry": {"type": "Polygon" if i % 5 else "MultiPolygon", "coordinates": []}}
            for i in range(25)
        ],
    }
    minified = json.dumps(fc, separators=(",", ":")) + "\n"
    evs = extract_skeleton(minified, "dataset/ne_110m_admin_0_countries.geojson")
    _assert_lossless_disjoint(evs, minified)
    assert len(evs) == 1
    ev = evs[0]
    assert ev.event_id.endswith("::geo:FeatureCollection")
    assert "25 feats" in ev.signature
    assert "Polygon:20" in ev.signature
    assert "MultiPolygon:5" in ev.signature
    assert "[minified 1L]" in ev.signature
    # Lossless hydration still restores the exact full line
    hyd = hydrate_spans(evs, {"dataset/ne_110m_admin_0_countries.geojson": minified}, [ev.event_id])
    assert len(hyd) == 1 and hyd[0].source == minified.rstrip("\n")

    topo = json.dumps({"type": "Topology", "objects": {"states": {}, "counties": {}}, "arcs": [[], [], []]}, separators=(",", ":")) + "\n"
    # Pad past minified length threshold (>256 chars)
    topo = topo.replace('"arcs":[[],[],[]]', '"arcs":[' + ",".join("[[0,0],[1,1]]" for _ in range(25)) + "]")
    tevs = extract_skeleton(topo, "maps/us.topojson")
    _assert_lossless_disjoint(tevs, topo)
    assert tevs[0].event_id.endswith("::geo:Topology")
    assert "objects=[states,counties]" in tevs[0].signature
    assert "arcs=25" in tevs[0].signature


def test_multiline_gpx_header_anchors_from_line_one() -> None:
    gpx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<gpx\n"
        '  version="1.0"\n'
        '  creator="GPSBabel - http://www.gpsbabel.org"\n'
        '  xmlns="http://www.topografix.com/GPX/1/0">\n'
        "<time>2010-12-14T06:17:04Z</time>\n"
        "<trk>\n"
        "<trkseg>\n"
        '<trkpt lat="46.434981" lon="13.748273"><ele>1614.678</ele></trkpt>\n'
        "</trkseg>\n"
        "</trk>\n"
        "</gpx>\n"
    )
    evs = extract_skeleton(gpx, "dataset/Mojstrovka.gpx")
    _assert_lossless_disjoint(evs, gpx)
    assert evs[0].event_id.endswith("::geo:gpx")
    assert evs[0].start_line == 1
    assert 'version="1.0"' in evs[0].signature
    assert any(e.event_id.endswith("::geo:trk") for e in evs)
    assert any(e.event_id.endswith("::geo:trkseg") for e in evs)


# ------------------------------------------------------------------ 2. Extension Collision #10 (.gml)


def test_ogc_gml_xml_vs_gamemaker_gml_content_sniffing() -> None:
    ogc_gml = (
        '<?xml version="1.0" encoding="utf-8" ?>\n'
        "<!-- ArcGIS WFS 2.0 sample -->\n"
        '<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" numberReturned="1">\n'
        "  <wfs:member>\n"
        '    <esri:World gml:id="World.1">\n'
        '      <esri:Shape><gml:MultiSurface gml:id="World.1.pl" srsName="urn:ogc:def:crs:EPSG::4326"></gml:MultiSurface></esri:Shape>\n'
        "    </esri:World>\n"
        "  </wfs:member>\n"
        "</wfs:FeatureCollection>\n"
    )
    assert resolve_extractor_name("dataset/gdal_arcgis_world_wfs.gml", ogc_gml) == "extract_kml_gpx_geojson_skeleton"
    evs = extract_skeleton(ogc_gml, "dataset/gdal_arcgis_world_wfs.gml")
    _assert_lossless_disjoint(evs, ogc_gml)
    assert evs[0].start_line == 1
    assert any("gml:FeatureCollection" in e.event_id for e in evs)
    assert any("gml:World_World.1" in e.event_id for e in evs)
    assert not any("script_main" in e.event_id for e in evs)

    # Without XML declaration, OGC namespace still routes cleanly to geospatial XML
    bare_ogc = '<gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml">\n  <gml:featureMember><City gml:id="C1"/></gml:featureMember>\n</gml:FeatureCollection>\n'
    assert resolve_extractor_name("world.gml", bare_ogc) == "extract_kml_gpx_geojson_skeleton"

    # Real GameMaker Language scripts still route cleanly to extract_gml_skeleton
    gamemaker = "#macro GRAVITY 9.81\nfunction player_step(dt) {\n  y += GRAVITY * dt;\n}\n"
    assert resolve_extractor_name("scripts/player_step.gml", gamemaker) == "extract_gml_skeleton"
    gm_evs = extract_skeleton(gamemaker, "scripts/player_step.gml")
    assert any(e.event_id.endswith("::player_step") and e.kind == "func" for e in gm_evs)


# ------------------------------------------------------------------ 3. .geojsonl cap-45 & .prj/.wkt bloat


def test_geojsonl_large_stream_eliminates_cap45_cliff() -> None:
    lines = [
        json.dumps(
            {"type": "Feature", "properties": {"name": f"City_{i:03d}"}, "geometry": {"type": "Point", "coordinates": [i * 0.5, i * 0.2]}},
            separators=(",", ":"),
        )
        for i in range(1, 244)
    ]
    src = "\n".join(lines) + "\n"
    evs = extract_skeleton(src, "dataset/ne_110m_populated_places_simple.geojsonl")
    _assert_lossless_disjoint(evs, src)
    assert 15 <= len(evs) <= 30
    max_span = max(e.end_line - e.start_line + 1 for e in evs)
    assert max_span <= 20, f"expected balanced windows without a 120-line tail cliff, got max_span={max_span}"
    assert all(e.stub_tokens <= e.raw_tokens for e in evs)
    assert "City_001" in evs[0].signature
    assert "City_243" in evs[-1].signature


def test_wkt_and_prj_compact_signatures_compress_positively() -> None:
    wgs84 = 'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]\n'
    for rel in ("dataset/ne_110m_admin_0_countries.prj", "dataset/wgs84_epsg4326.wkt"):
        evs = extract_skeleton(wgs84, rel)
        _assert_lossless_disjoint(evs, wgs84)
        assert len(evs) == 1
        assert evs[0].event_id.endswith("::wkt:GEOGCS")
        assert evs[0].signature == 'GEOGCS["GCS_WGS_1984"]'
        assert evs[0].stub_tokens < evs[0].raw_tokens, (rel, evs[0].raw_tokens, evs[0].stub_tokens)


# ------------------------------------------------------------------ 4. Wikitext bullet inversion & ARCH band


def test_wikitext_ignores_bullet_lists_and_uses_arch_band() -> None:
    wt = (
        "{{short description|Geodetic reference system}}\n"
        "The '''World Geodetic System''' ('''WGS''') is a standard.\n\n"
        "==Background==\n"
        "Factors motivating a unified datum:\n"
        + "".join(f"* Bullet item {i} describing [[geodesy]] and coordinate frame details.\n" for i in range(1, 31))
        + "\n==Updates==\n"
        "WGS 84 realizations progressed from G730 through G2296 in January 2024.\n"
        + "".join(f"* Realization G{i} improved orbital alignment.\n" for i in range(1, 12))
    )
    assert infer_se_band("dataset/wgs84_wiki.wikitext") == "ARCH"
    evs = extract_skeleton(wt, "dataset/wgs84_wiki.wikitext")
    _assert_lossless_disjoint(evs, wt)
    # Only header + 2 ==Section== anchors (NOT 41 bloated single-line * bullet events!)
    assert len(evs) == 3, evs
    assert all(e.band == "ARCH" for e in evs)
    assert sum(e.raw_tokens for e in evs) / sum(e.stub_tokens for e in evs) >= 8.0

    # Org-archive files still anchor Org-mode `* Heading` outlines cleanly
    org = "* Top Task\nBody line\n** Subtask\nMore details\n"
    org_evs = extract_skeleton(org, "notes/tasks.org_archive")
    _assert_lossless_disjoint(org_evs, org)
    assert len(org_evs) == 2


# ------------------------------------------------------------------ 5. Eidophone cross-library cycle guard


def test_code_graph_symbols_does_not_hallucinate_cross_library_python_cycle() -> None:
    sources = {
        "dataset/geopy_distance.py": (
            "from geopy.point import Point\n"
            "EARTH_RADIUS = 6371.009\n"
            "class Distance:\n"
            "    def __add__(self, other): return self\n"
            "    def __ne__(self, other): return False\n"
            "    @property\n"
            "    def kilometers(self): return 1.0\n"
            "    @property\n"
            "    def meters(self): return 1000.0\n"
            "def distance(a, b):\n"
            "    return Point(a), Point(b), EARTH_RADIUS\n"
        ),
        "dataset/geopy_point.py": (
            "from geopy import units\n"
            "class Point:\n"
            '    """Altitude in kilometers, miles, feet, or nautical meters."""\n'
            "    def __ne__(self, other): return False\n"
            "    @classmethod\n"
            "    def parse_altitude(cls, distance, unit):\n"
            "        if distance is not None:\n"
            "            return units.kilometers(meters=float(distance))\n"
            "        return 0.0\n"
        ),
        "dataset/gpxpy_geo.py": (
            "EARTH_RADIUS = 6378.137 * 1000\n"
            "class Location:\n"
            '    """Distance in meters over WGS84 sphere."""\n'
            "    def __add__(self, other): return self\n"
            "def distance(lat1, lon1, lat2, lon2):\n"
            "    return EARTH_RADIUS * (lat2 - lat1)\n"
        ),
    }
    events = {p: extract_skeleton(body, p) for p, body in sources.items()}
    graph = build_code_graph_from_sources(sources, events_by_path=events)
    edges = {(graph.nodes[u], graph.nodes[v]) for u, v, _ in graph.directed_edges}
    # Only the genuine AST reference geopy_distance -> geopy_point (Point) survives;
    # zero edges to/from unrelated gpxpy_geo.py and zero cycles!
    assert edges == {("dataset/geopy_distance.py", "dataset/geopy_point.py")}, edges
    cyc = find_rootless_cycles(graph)
    assert cyc["cycle_count"] == 0, cyc
