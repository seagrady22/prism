"""Tests for Wave 3 Slice 5A: Collision #13 (.gml XML) + 4 Extractor Blind-Spot Fixes."""
from __future__ import annotations

from pathlib import Path
import time

import pytest

from prism.lang_registry import resolve_extractor_name
from prism.lang_tier91 import extract_kml_gpx_geojson_skeleton
from prism.lang_tier100 import extract_json5_jsonld_skeleton
from prism.lang_tier103 import extract_dns_zone_squid_skeleton
from prism.lang_tier244 import extract_geojsonl_spatial_skeleton
from prism.skeleton import compress_skeleton, estimate_tokens, extract_skeleton, render_skeleton


# ---------------------------------------------------------------------------
# 1. Collision #13 — .gml (ISO 19136 OGC XML vs GameMaker Language)
# ---------------------------------------------------------------------------

def test_gml_collision_ogc_xml_fails_closed_and_gamemaker_preserved():
    ogc_xml_cases = [
        '<?xml version="1.0" encoding="utf-8" ?>\n<wfs:FeatureCollection xmlns:gml="http://www.opengis.net/gml"></wfs:FeatureCollection>\n',
        "\ufeff<?xml version='1.0'?>\n<gml:FeatureCollection></gml:FeatureCollection>\n",
        "<!-- WFS export -->\n<wfs:FeatureCollection>\n  <wfs:member/>\n</wfs:FeatureCollection>\n",
        "<gml:Dictionary id='d1'></gml:Dictionary>\n",
        "<FeatureCollection xmlns='http://example.org'>\n  <featureMember/>\n</FeatureCollection>\n",
        "<CityModel xmlns='http://www.opengis.net/citygml/2.0'></CityModel>\n",
        "<ogr:FeatureCollection xmlns:gml='http://www.opengis.net/gml'></ogr:FeatureCollection>\n",
        "<!DOCTYPE FeatureCollection>\n<custom xmlns:gml='http://www.opengis.net/gml'/>\n",
    ]
    for src in ogc_xml_cases:
        assert resolve_extractor_name("map/world.gml", src) is None, f"OGC XML hijacked: {src[:60]!r}"
        assert extract_skeleton(src, "map/world.gml") == ()

    gamemaker_cases = [
        "function move_player(dx, dy) {\n    if (a < b) {\n        x += dx;\n    }\n}\n",
        "// parses xmlns:gml and <?xml version=\"1.0\"?>\nvar score = 0;\n",
        "/* <wfs:FeatureCollection xmlns:gml=\"http://www.opengis.net/gml\"> */\n#macro MAX_HP 100\n",
        "/// @description Handle collision\nif (hp < max_hp) hp += 1;\n",
    ]
    for src in gamemaker_cases:
        assert resolve_extractor_name("scripts/player.gml", src) == "extract_gml_skeleton", f"GML rejected: {src[:60]!r}"

    # FreeMind .mm XML behavior stays 100% intact alongside .gml
    assert resolve_extractor_name("mind.mm", '<?xml version="1.0"?>\n<map version="1.0.1"/>\n') is None
    assert resolve_extractor_name("mind.mm", "<!-- c -->\n<map version='1.0.1'/>\n") is None
    assert resolve_extractor_name("App.mm", "#import <Foundation/Foundation.h>\n@interface Foo : NSObject\n@end\n") == "extract_objcpp_skeleton"


def test_gml_xml_prologue_linear_time_no_redos():
    # Adversarial unclosed XML comments and deep whitespace stay strictly linear O(N)
    adversarial_inputs = [
        "<!-- " + ("a" * 120_000),
        ("<!-- x -->\n" * 6_000) + "<wfs:FeatureCollection/>",
        (" " * 120_000) + "if (a < b) return;",
    ]
    t0 = time.perf_counter()
    for body in adversarial_inputs:
        resolve_extractor_name("adv.gml", body)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25, f"XML prologue sniffer too slow ({elapsed:.3f}s)"


# ---------------------------------------------------------------------------
# 2. Extractor Blind-Spot #1 — .jsonld nested records & zero `'},'` stubs
# ---------------------------------------------------------------------------

def test_jsonld_nested_records_full_span_and_zero_punctuation_stubs():
    # Build a 600-line deeply nested JSON-LD document mirroring Vasa SOCH structure
    rec_blocks = []
    for i in range(40):
        rec_blocks.append(
            "    {\n"
            '      "record": {\n'
            '        "@graph": [\n'
            "          {\n"
            f'            "@id": "http://example.org/item/{i}",\n'
            '            "@type": "ns1:Entity",\n'
            f'            "label": "Artifact {i}"\n'
            "          }\n"
            "        ]\n"
            "      }\n"
            "    }"
        )
    src = '{\n  "totalHits": 40,\n  "records": [\n' + ",\n".join(rec_blocks) + "\n  ]\n}\n"
    evs = extract_json5_jsonld_skeleton(src, "museum/sample.jsonld")
    assert len(evs) >= 20
    assert evs[-1].end_line >= len(src.splitlines()) - 2
    assert max(e.start_line for e in evs) > len(src.splitlines()) * 0.85
    for e in evs:
        st = e.signature.strip()
        assert st not in ("}", "},", "]", "],", "{", "["), f"Punctuation stub emitted: {e}"

    # Pure-punctuation chunk inside a >200-line span also never emits `},`
    big_span_lines = ['{', '  "items": ['] + ["    },"] * 180 + ['    {"k": "v"}', "  ]", "}"]
    big_evs = extract_json5_jsonld_skeleton("\n".join(big_span_lines) + "\n", "punct.jsonld")
    assert big_evs
    for e in big_evs:
        assert e.signature.strip() not in ("}", "},", "]", "],", "{", "["), f"Punctuation stub: {e}"


# ---------------------------------------------------------------------------
# 3. Extractor Blind-Spot #2 — multiline <gpx\n...> & minified .geojson/.topojson
# ---------------------------------------------------------------------------

def test_gpx_multiline_tag_and_no_closing_tag_chunk_stubs():
    trkpts = []
    for i in range(120):
        trkpts.append(
            f'<trkpt lat="46.{4300 + i}" lon="13.{7400 + i}">\n'
            f"  <ele>{1600 + i}</ele>\n"
            "  <time>2020-01-01T00:00:00Z</time>\n"
            "</trkpt>"
        )
    gpx = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<gpx\n"
        '  version="1.1"\n'
        '  creator="Test">\n'
        "<trk>\n"
        "<trkseg>\n"
        + "\n".join(trkpts)
        + "\n</trkseg>\n</trk>\n</gpx>\n"
    )
    evs = extract_kml_gpx_geojson_skeleton(gpx, "route/Mojstrovka.gpx")
    ids = [e.event_id.split("::", 1)[-1] for e in evs]
    assert "geo:gpx" in ids
    assert "geo:trk" in ids
    assert any(eid.startswith("geo:trkseg") for eid in ids)
    for e in evs:
        assert not e.signature.strip().startswith("</"), f"Closing-tag chunk stub: {e}"


def test_minified_and_compact_multiline_geojson_and_topojson():
    # Single-line minified GeoJSON FeatureCollection
    feats = ",".join(
        f'{{"type":"Feature","properties":{{"name":"C{i}"}},"geometry":{{"type":"Point","coordinates":[{i},{i}]}}}}'
        for i in range(12)
    )
    min_geojson = f'{{"type":"FeatureCollection","name":"world_cities","bbox":[-180,-90,180,90],"features":[{feats}]}}\n'
    evs = extract_kml_gpx_geojson_skeleton(min_geojson, "geo/cities.geojson")
    assert len(evs) == 1
    assert evs[0].event_id.endswith("::geo:FeatureCollection")
    assert "GeoJSON FeatureCollection: 12 features" in evs[0].signature
    assert 'name="world_cities"' in evs[0].signature
    assert "bbox" in evs[0].signature

    # Single-line minified TopoJSON
    min_topo = '{"type":"Topology","objects":{"states":{"type":"GeometryCollection","geometries":[]}},"arcs":[]}\n'
    tevs = extract_kml_gpx_geojson_skeleton(min_topo, "geo/states.topojson")
    assert len(tevs) == 1
    assert tevs[0].event_id.endswith("::geo:Topology")
    assert "TopoJSON Topology:" in tevs[0].signature

    # Compact multi-line GeoJSON (deeply indented so _GEO_JSON_RE doesn't match line start)
    ml_lines = ['{"type":"FeatureCollection","features":[']
    for i in range(160):
        sep = "," if i < 159 else ""
        ml_lines.append(f'        {{"type":"Feature","id":{i},"geometry":{{"type":"Point","coordinates":[0,0]}}}}{sep}')
    ml_lines.append("]}")
    ml_evs = extract_kml_gpx_geojson_skeleton("\n".join(ml_lines) + "\n", "geo/compact.geojson")
    assert 20 <= len(ml_evs) <= 130
    assert max(e.start_line for e in ml_evs) >= 155


# ---------------------------------------------------------------------------
# 4. Extractor Blind-Spot #3 — .zone / .rpz full-file strided RR coverage
# ---------------------------------------------------------------------------

def test_dns_zone_full_file_coverage_retains_directives_soa_and_tail():
    zone_lines = [
        "$ORIGIN example.org.",
        "$TTL 3600",
        "@ 86400 IN SOA ns1.example.org. hostmaster.example.org. 2026010101 1800 900 604800 86400",
    ]
    for i in range(300):
        zone_lines.append(f"tld{i:03d}. 172800 IN NS ns1.tld{i:03d}.")
        zone_lines.append(f"ns1.tld{i:03d}. 172800 IN A 192.0.2.{i % 250}")
        zone_lines.append(f"ns1.tld{i:03d}. 172800 IN AAAA 2001:db8::{i:x}")
    zone_src = "\n".join(zone_lines) + "\n"
    evs = extract_dns_zone_squid_skeleton(zone_src, "dns/root.zone")
    ids = [e.event_id.split("::", 1)[-1] for e in evs]
    assert any(eid.startswith("dns:$ORIGIN:") for eid in ids)
    assert any(eid.startswith("dns:$TTL:") for eid in ids)
    assert any(eid.startswith("dns:SOA:") for eid in ids)
    # Uniform coverage all the way to the last line (never cut off at L120)
    assert evs[-1].end_line == len(zone_lines)
    assert max(e.start_line for e in evs) == len(zone_lines)
    assert any("tld299" in e.signature for e in evs)


# ---------------------------------------------------------------------------
# 5. Extractor Blind-Spot #4 — .geojsonl strided >45 coverage + feature names
# ---------------------------------------------------------------------------

def test_geojsonl_strided_full_coverage_and_feature_name_signatures():
    lines = [
        f'{{"type":"Feature","properties":{{"scalerank":1,"name":"City_{i:03d}"}},"geometry":{{"type":"Point","coordinates":[{i},0]}}}}'
        for i in range(180)
    ]
    src = "\n".join(lines) + "\n"
    evs = extract_geojsonl_spatial_skeleton(src, "geo/places.geojsonl")
    assert len(evs) == 96
    assert evs[0].start_line == 1
    assert evs[-1].end_line == 180
    assert evs[-1].start_line == 180
    assert 'Feature "City_000" (Point)' == evs[0].signature
    assert 'Feature "City_179" (Point)' == evs[-1].signature

    # Numeric/string id fallback when name is absent
    id_src = '{"type":"Feature","id":"US-WA","properties":{},"geometry":{"type":"Polygon","coordinates":[]}}\n'
    id_evs = extract_geojsonl_spatial_skeleton(id_src, "geo/ids.geojsonl")
    assert len(id_evs) == 1
    assert 'Feature "US-WA" (Polygon)' == id_evs[0].signature


# ---------------------------------------------------------------------------
# 6. Guarded Live prism-library Regression Suite (skipped if unmounted in SPL)
# ---------------------------------------------------------------------------

def test_live_prism_library_wave3_six_targets_if_mounted():
    lib_books = Path("/Users/seangrady/prism-library/books")
    if not lib_books.is_dir():
        pytest.skip("external prism-library corpus not mounted")

    # 1. Collision #13: OGC GML XML -> None (zero GameMaker hijack)
    gml_fp = lib_books / "072-geodesy-wgs84-912/dataset/gdal_arcgis_world_wfs.gml"
    if gml_fp.is_file():
        gml_src = gml_fp.read_text(encoding="utf-8", errors="replace")
        assert resolve_extractor_name("books/072/dataset/gdal_arcgis_world_wfs.gml", gml_src) is None
        assert extract_skeleton(gml_src, "books/072/dataset/gdal_arcgis_world_wfs.gml") == ()

    # 2. Vasa .jsonld -> zero `'},'` stubs, spans full 7,355 lines
    jsonld_fp = lib_books / "069-vasa-ship/sources/vasa_museum_soch_sample50.jsonld"
    if jsonld_fp.is_file():
        src = jsonld_fp.read_text(encoding="utf-8", errors="replace")
        evs = extract_skeleton(src, "books/069/sources/vasa_museum_soch_sample50.jsonld")
        assert len(evs) >= 80
        assert max(e.start_line for e in evs) > 7000
        assert all(e.signature.strip() not in ("}", "},", "]", "],", "{", "[") for e in evs)

    # 3. IANA root .zone -> uniform L1..L24895 coverage (no L217 cutoff)
    zone_fp = lib_books / "065-dns-root-zone-004/dataset/iana_root.zone"
    if zone_fp.is_file():
        src = zone_fp.read_text(encoding="utf-8", errors="replace")
        n_lines = len(src.splitlines())
        evs = extract_skeleton(src, "books/065/dataset/iana_root.zone")
        assert evs[0].event_id.endswith("::dns:SOA:.")
        assert max(e.start_line for e in evs) >= n_lines - 5
        assert evs[-1].end_line == n_lines

    # 4. Populated places .geojsonl -> 96 strided anchors spanning L1..L243 with city names
    geojsonl_fp = lib_books / "072-geodesy-wgs84-912/dataset/ne_110m_populated_places_simple.geojsonl"
    if geojsonl_fp.is_file():
        src = geojsonl_fp.read_text(encoding="utf-8", errors="replace")
        evs = extract_skeleton(src, "books/072/dataset/ne_110m_populated_places_simple.geojsonl")
        assert len(evs) == 96
        assert "Vatican City" in evs[0].signature
        assert "Hong Kong" in evs[-1].signature
        assert evs[-1].end_line == 243

    # 5. Mojstrovka.gpx -> matches multiline <gpx\n...>, zero </trkpt> chunk stubs
    gpx_fp = lib_books / "072-geodesy-wgs84-912/dataset/Mojstrovka.gpx"
    if gpx_fp.is_file():
        src = gpx_fp.read_text(encoding="utf-8", errors="replace")
        evs = extract_skeleton(src, "books/072/dataset/Mojstrovka.gpx")
        assert any(e.event_id.endswith("::geo:gpx") for e in evs)
        assert all(not e.signature.strip().startswith("</") for e in evs)

    # 6. Minified ne_110m_admin_0_countries.geojson -> structured FeatureCollection summary
    gj_fp = lib_books / "072-geodesy-wgs84-912/dataset/ne_110m_admin_0_countries.geojson"
    if gj_fp.is_file():
        src = gj_fp.read_text(encoding="utf-8", errors="replace")
        evs = extract_skeleton(src, "books/072/dataset/ne_110m_admin_0_countries.geojson")
        assert len(evs) == 1
        assert evs[0].event_id.endswith("::geo:FeatureCollection")
        assert "GeoJSON FeatureCollection:" in evs[0].signature
        assert "ne_110m_admin_0_countries" in evs[0].signature
        # Also verify no-bloat render stays strictly <= raw
        comp = compress_skeleton(evs)
        out = render_skeleton(comp, {"books/072/dataset/ne_110m_admin_0_countries.geojson": src}, verbatim_on_bloat=True)
        assert estimate_tokens(out) < estimate_tokens(src)
