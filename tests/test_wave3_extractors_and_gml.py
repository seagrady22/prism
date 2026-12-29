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
        assert resolve_extractor_name("map/world.gml", src) == "extract_kml_gpx_geojson_skeleton", f"OGC XML hijacked: {src[:60]!r}"
        evs = extract_skeleton(src, "map/world.gml")
        assert evs and not any("script_main" in e.event_id for e in evs)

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
    assert "GeoJSON FeatureCollection: 12 feats" in evs[0].signature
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
    assert 15 <= len(evs) <= 30
    assert evs[0].start_line == 1
    assert evs[-1].end_line == 180
    assert "City_000" in evs[0].signature
    assert "City_179" in evs[-1].signature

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

    # 1. Collision #13: OGC GML XML -> geospatial XML extractor (zero GameMaker hijack)
    gml_fp = lib_books / "072-geodesy-wgs84-912/dataset/gdal_arcgis_world_wfs.gml"
    if gml_fp.is_file():
        gml_src = gml_fp.read_text(encoding="utf-8", errors="replace")
        assert resolve_extractor_name("books/072/dataset/gdal_arcgis_world_wfs.gml", gml_src) == "extract_kml_gpx_geojson_skeleton"
        gml_evs = extract_skeleton(gml_src, "books/072/dataset/gdal_arcgis_world_wfs.gml")
        assert gml_evs and any("gml:FeatureCollection" in e.event_id for e in gml_evs)
        assert not any("script_main" in e.event_id for e in gml_evs)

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

    # 4. Populated places .geojsonl -> balanced windows spanning L1..L243 with city names
    geojsonl_fp = lib_books / "072-geodesy-wgs84-912/dataset/ne_110m_populated_places_simple.geojsonl"
    if geojsonl_fp.is_file():
        src = geojsonl_fp.read_text(encoding="utf-8", errors="replace")
        evs = extract_skeleton(src, "books/072/dataset/ne_110m_populated_places_simple.geojsonl")
        assert 15 <= len(evs) <= 30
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


# ---------------------------------------------------------------------------
# 7. Slice 5A Round-2 Regressions (all #196 H1-H3 & M1-M18 repros)
# ---------------------------------------------------------------------------

def test_slice5a_r2_xml_pis_doctype_and_rejected_collision_filename_fallthrough():
    # [M1] XML PIs & <!DOCTYPE> with internal subset handled O(N) for both .gml and .mm
    pi_gml = '<?xml-stylesheet type="text/xsl" href="a.xsl"?>\n<gml:Point xmlns:gml="http://www.opengis.net/gml"/>\n'
    pi_export_gml = "<?export?><FeatureCollection/>\n"
    doctype_gml = '<!DOCTYPE FeatureCollection [ <!ENTITY x ">"> <!-- ]> --> ]><FeatureCollection/>\n'
    pi_mm = '<?xml-stylesheet type="text/xsl" href="a.xsl"?>\n<map version="1.0.1"/>\n'
    assert resolve_extractor_name("a.gml", pi_gml) == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("b.gml", pi_export_gml) == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("c.gml", doctype_gml) == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("d.mm", pi_mm) is None

    # [M2] Colliding XML suffix MUST NOT fall through to Kconfig.* / config-* filename rules
    ogc = '<gml:Point xmlns:gml="http://www.opengis.net/gml"/>\n'
    assert resolve_extractor_name("Kconfig.gml", ogc) == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("config-test.gml", ogc) == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("Kconfig.mm", pi_mm) is None


def test_slice5a_r2_dns_whitespace_directive_unique_ids_and_large_zone_priority():
    # [H1] Whitespace-only directive arg must not raise IndexError
    ws_zone = ("a A 0.0.0.0\nb AAAA ::1\n" * 60) + "$TTL  \n"
    evs_ws = extract_dns_zone_squid_skeleton(ws_zone, "ws.zone")
    assert evs_ws

    # [H2-dns] Literal '#2' directive arg must never duplicate generated '#2' event ID
    dup_zone = ("a A 0.0.0.0\nb AAAA ::1\n" * 10) + "$INCLUDE x\n$INCLUDE x\n$INCLUDE x#2\n"
    evs_dup = extract_dns_zone_squid_skeleton(dup_zone, "dup.zone")
    ids_dup = [e.event_id for e in evs_dup]
    assert len(ids_dup) == len(set(ids_dup)), f"Duplicate DNS IDs: {ids_dup}"

    # [M12] SOA/$ORIGIN/$TTL prioritized ahead of 118 $INCLUDEs and full 120 slots utilized
    inc_zone = (
        "$ORIGIN example.org.\n"
        "@ 86400 IN SOA ns1.example.org. admin.example.org. 1 2 3 4 5\n"
        "$TTL 3600\n"
        + "".join(f"$INCLUDE part{i}.inc\n" for i in range(118))
    )
    evs_inc = extract_dns_zone_squid_skeleton(inc_zone, "inc.zone")
    assert len(evs_inc) == 120
    inc_ids = [e.event_id.split("::", 1)[-1] for e in evs_inc]
    assert any(eid.startswith("dns:SOA:") for eid in inc_ids)
    assert any(eid.startswith("dns:$ORIGIN:") for eid in inc_ids)
    assert any(eid.startswith("dns:$TTL:") for eid in inc_ids)

    # [M11] 100k-line zone preserves SOA at L2 and both alternating RR families (NS + MX)
    big_zone = "; header\n@ 86400 IN SOA ns1.ex. host.ex. 1 2 3 4 5\n" + ("@ NS ns1.ex.\n@ MX 10 mail.ex.\n" * 50_000)
    evs_big = extract_dns_zone_squid_skeleton(big_zone, "big.zone")
    big_ids = [e.event_id.split("::", 1)[-1] for e in evs_big]
    assert any(eid.startswith("dns:SOA:") for eid in big_ids)
    assert any(eid.startswith("dns:NS:") for eid in big_ids)
    assert any(eid.startswith("dns:MX:") for eid in big_ids)


def test_slice5a_r2_geojsonl_redos_nested_metadata_chunks_and_gpxx():
    # [H3] Leading spaces must execute in milliseconds (no quadratic ReDoS)
    redos_line = (" " * 16_000) + '{"id":1,"type":"Feature","geometry":null,"properties":{}}\n'
    t0 = time.perf_counter()
    evs_r = extract_geojsonl_spatial_skeleton(redos_line, "pad.geojsonl")
    assert (time.perf_counter() - t0) < 0.15
    assert len(evs_r) == 1 and "id=1" in evs_r[0].signature

    # [M13+M14] Nested properties must not hijack top-level name/geometry; >48-char name & float/sci/17-digit IDs preserved
    nested_src = (
        '{"type":"Feature","properties":{"author":{"name":"Ann"},"name":"Park","geometry":{"type":"Polygon"}},"geometry":{"type":"Point","coordinates":[0,0]}}\n'
        '{"type":"Feature","properties":{"name":"' + ("A" * 55) + '"},"geometry":{"type":"MultiPoint","coordinates":[[0,0]]}}\n'
        '{"type":"Feature","id":17.9,"properties":{},"geometry":null}\n'
        '{"type":"Feature","id":1.21e+20,"properties":{},"geometry":null}\n'
        '{"type":"Feature","id":12345678901234567,"properties":{},"geometry":null}\n'
    )
    evs_n = extract_geojsonl_spatial_skeleton(nested_src, "nested.geojsonl")
    assert evs_n[0].signature == 'Feature "Park" (Point)'
    assert evs_n[1].signature == f'Feature "{"A" * 48}" (MultiPoint)'
    assert "id=17.9" in evs_n[2].signature
    assert "id=1.21e+20" in evs_n[3].signature
    assert "id=12345678901234567" in evs_n[4].signature

    # [M15] Continuation chunks (>160 lines between sampled anchors) label chunk by chunk's own start line
    many_feats = "\n".join(
        f'{{"type":"Feature","id":{i},"properties":{{"name":"F{i}"}},"geometry":null}}'
        for i in range(1, 20_001)
    ) + "\n"
    evs_many = extract_geojsonl_spatial_skeleton(many_feats, "many.geojsonl")
    assert len({e.event_id for e in evs_many}) == len(evs_many)
    for ev in evs_many:
        assert f'"F{ev.start_line}"' in ev.signature, f"Chunk sig mismatched start line L{ev.start_line}: {ev.signature}"

    # [M16] Large .gpxx with <gpx> at L2 and 99k comments must not lose <gpx>
    big_gpxx = '<?xml version="1.0"?>\n<gpx>\n' + ("<!--x-->\n" * 60_000) + "</gpx>\n"
    evs_gpxx = extract_geojsonl_spatial_skeleton(big_gpxx, "track.gpxx")
    assert any("gpx_2" in e.event_id for e in evs_gpxx)


def test_slice5a_r2_tier91_geojson_root_counts_multiline_comments_and_blanks():
    # [M6+M7] Root FeatureCollection after features, nested properties.type ignored, >60-char name kept, MultiLineString supported
    long_name = "Natural_Earth_Admin_0_Countries_WGS84_110m_Canonical_Dataset_Name_Long"
    src_fc = (
        '{"features":[{"type":"Feature","properties":{"type":"Feature"},"geometry":{"type":"MultiLineString","coordinates":[]}}],'
        f'"name":"{long_name}","type":"FeatureCollection"}}\n'
    )
    evs_fc = extract_kml_gpx_geojson_skeleton(src_fc, "fc.geojson")
    assert len(evs_fc) == 1
    assert evs_fc[0].event_id.endswith("::geo:FeatureCollection")
    assert "GeoJSON FeatureCollection: 1 feats" in evs_fc[0].signature
    assert f'name="{long_name[:36]}"' in evs_fc[0].signature

    # [M8] 2 conventional JSON header keys do not suppress multiline feature probe
    feat_ln = '        {"type":"Feature","geometry":{"type":"Point","coordinates":[0,0]},"properties":{}}'
    ml_fc = '{"type":"FeatureCollection",\n"features":[\n' + ",\n".join([feat_ln] * 120) + "\n]}\n"
    evs_ml = extract_kml_gpx_geojson_skeleton(ml_fc, "ml.geojson")
    assert len(evs_ml) >= 60
    assert max(e.start_line for e in evs_ml) >= 115

    # [M9] XML comments & CDATA ignored for multiline tags
    xml_comm = (
        '<?xml version="1.0"?>\n'
        "<!--\n<trk\n id=\"dummy\"/>\n-->\n"
        "<![CDATA[\n<gpx\n version=\"1.1\">\n]]>\n"
        "<gpx>\n  <trk>\n  </trk>\n</gpx>\n"
    )
    evs_xc = extract_kml_gpx_geojson_skeleton(xml_comm, "comm.gpx")
    assert all("dummy" not in e.event_id for e in evs_xc)
    assert any(e.event_id.endswith("::geo:gpx") and e.start_line == 10 for e in evs_xc)

    # [M10] Multi-closing-tag </ele></trkpt> skipped & blank-only 120-line chunks dropped
    blank_gpx = (
        "<gpx>\n<trkseg>\n"
        + ("  </ele></trkpt>\n" * 130)
        + ("\n" * 140)
        + '<trkpt lat="1" lon="2"><ele>5</ele></trkpt>\n'
        + "</trkseg>\n</gpx>\n"
    )
    evs_bg = extract_kml_gpx_geojson_skeleton(blank_gpx, "blank.gpx")
    for e in evs_bg:
        assert not e.signature.strip().startswith("</")
        assert e.signature.strip() != ""

    # [H2-geo] Unique IDs even when Placemark id literals contain '#2'
    dup_kml = '<kml>\n<Placemark id="a"/>\n<Placemark id="a"/>\n<Placemark id="a#2"/>\n</kml>\n'
    evs_dk = extract_kml_gpx_geojson_skeleton(dup_kml, "dup.kml")
    ids_dk = [e.event_id for e in evs_dk]
    assert len(ids_dk) == len(set(ids_dk))


def test_slice5a_r2_tier100_leading_prefix_comments_and_unique_ids():
    # [M3] Deep key at L5 must not drop lines 1..4 (>=85% coverage preserved)
    src_m3 = '{\n  "path/a": 1,\n  "a\\"b": 2,\n  "outer key": {\n      "items": []\n  }\n}\n'
    evs_m3 = extract_json5_jsonld_skeleton(src_m3, "m3.jsonld")
    covered = sum(e.end_line - e.start_line + 1 for e in evs_m3)
    assert covered / len(src_m3.splitlines()) >= 0.85
    assert evs_m3[0].start_line == 1

    # [M4] JSON5/JSONC /* ... */ and // comments must not be anchored as keys
    src_m4 = (
        "{\n"
        "  /*\n"
        '      "items": [1, 2, 3],\n'
        "  */\n"
        '  // "records": [],\n'
        '  "real_key": "http://example.org/ok"\n'
        "}\n"
    )
    evs_m4 = extract_json5_jsonld_skeleton(src_m4, "m4.json5")
    ids_m4 = [e.event_id.split("::", 1)[-1] for e in evs_m4]
    assert "json:items" not in ids_m4
    assert "json:records" not in ids_m4
    assert "json:real_key" in ids_m4

    # [H2-json] Literal '#2' key must never duplicate generated '#2' event ID
    src_dup = '{\n  "a": 1,\n  "a": 2,\n  "a#2": 3\n}\n'
    evs_dup = extract_json5_jsonld_skeleton(src_dup, "dup.json5")
    ids_dup = [e.event_id for e in evs_dup]
    assert len(ids_dup) == len(set(ids_dup))


# ---------------------------------------------------------------------------
# 8. Slice 5A Round-3 Regressions (all #199 4 HIGH + 4 MEDIUM repros)
# ---------------------------------------------------------------------------

def test_slice5a_r3_json_recursion_surrogates_injection_and_quadratic_xml():
    # [#199 #1 HIGH] Deeply nested JSON must not crash with RecursionError
    deep = '{"type":"Feature","geometry":null,"properties":{"x":' + ("[" * 2000) + "0" + ("]" * 2000) + "}}\n"
    evs_gj = extract_kml_gpx_geojson_skeleton(deep, "deep.geojson")
    evs_gjl = extract_geojsonl_spatial_skeleton(deep, "deep.geojsonl")
    assert evs_gj and evs_gjl

    # [#199 #2 HIGH] Unpaired UTF-16 surrogates from json.loads must be sanitized so UTF-8 encode succeeds
    sur_gjl = r'{"type":"Feature","properties":{"name":"\ud800"},"geometry":null}' + "\n"
    sur_gj = r'{"type":"FeatureCollection","name":"\ud800","features":[]}' + "\n"
    ev_sgjl = extract_geojsonl_spatial_skeleton(sur_gjl, "sur.geojsonl")
    ev_sgj = extract_kml_gpx_geojson_skeleton(sur_gj, "sur.geojson")
    for ev in ev_sgjl + ev_sgj:
        ev.event_id.encode("utf-8")
        ev.signature.encode("utf-8")

    # [#199 #3 HIGH] Unvalidated obj["type"] cannot inject newlines/headers into event_id
    inj = r'{"type":"Point\n## made-up","coordinates":[1,2]}' + "\n"
    evs_inj = extract_kml_gpx_geojson_skeleton(inj, "inj.geojson")
    for ev in evs_inj:
        assert "\n" not in ev.event_id
        assert "## made-up" not in ev.event_id

    # [#199 #4 HIGH] 40k XML comments on one line must run in linear O(N) time (< 0.25s)
    many_xml_c = "<gpx>" + ("<!--x-->" * 40_000) + "</gpx>\n"
    t0 = time.perf_counter()
    evs_xc = extract_kml_gpx_geojson_skeleton(many_xml_c, "fast.gpx")
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25, f"XML comment/CDATA scan took {elapsed:.3f}s (expected O(N))"
    assert evs_xc


def test_slice5a_r3_kconfig_doctype_pis_non_geo_fallback_and_soa_priority():
    import json

    # [#199 #5 MEDIUM] Valid Kconfig.list / config-test.dat preserved; DOCTYPE internal subset PIs handled
    assert resolve_extractor_name("Kconfig.list", 'config TEST\n\tbool "Test"\n') == "extract_kconfig_skeleton"
    assert resolve_extractor_name("config-test.dat", "CONFIG_TEST=y\n") == "extract_kernel_config_skeleton"
    assert resolve_extractor_name("a.gml", "<!DOCTYPE FeatureCollection [<?p [?>]><FeatureCollection/>\n") == "extract_kml_gpx_geojson_skeleton"
    assert resolve_extractor_name("b.mm", "<!DOCTYPE map [<?p ]?>]><map/>\n") is None

    # [#199 #6 MEDIUM] Non-GeoJSON dict must not fall through to nested Feature; >32KiB line prefers Feature over geometry Point
    non_geo = '{"type":"Metadata","properties":{"type":"Feature","name":"Oops"}}\n'
    evs_ng = extract_geojsonl_spatial_skeleton(non_geo, "meta.geojsonl")
    assert all('Feature "Oops"' not in e.signature for e in evs_ng)

    big_line = (
        '{"geometry":{"type":"Point","coordinates":[0,0]},"blob":"'
        + ("a" * 34_000)
        + '","type":"Feature","properties":{"name":"TailFeat"}}\n'
    )
    evs_bl = extract_geojsonl_spatial_skeleton(big_line, "big.geojsonl")
    assert len(evs_bl) == 1
    assert evs_bl[0].event_id.endswith("::geo:feature_1")
    assert evs_bl[0].signature.startswith("Feature")

    # [#199 #7 MEDIUM] >2MB fallback must not misclassify property value "Topology" as TopoJSON root
    big_fc = json.dumps({"type": "Feature", "properties": {"name": "Topology", "blob": "a" * 2_000_050}, "geometry": None}) + "\n"
    evs_bfc = extract_kml_gpx_geojson_skeleton(big_fc, "big_feat.geojson")
    assert len(evs_bfc) == 1
    assert evs_bfc[0].event_id.endswith("::geo:Feature")
    assert evs_bfc[0].signature.startswith("GeoJSON Feature:")

    # [#199 #8 MEDIUM] Sole SOA preserved ahead of 178 $ORIGIN/$TTL directives
    many_orig = (
        "$ORIGIN a.example.\n"
        "@ 86400 IN SOA ns1.example. admin.example. 1 2 3 4 5\n"
        "$TTL 3600\n"
        + "".join(f"$ORIGIN sub{i}.example.\n" for i in range(177))
    )
    evs_mo = extract_dns_zone_squid_skeleton(many_orig, "orig.zone")
    assert any(e.event_id.split("::", 1)[-1].startswith("dns:SOA:") for e in evs_mo)


# ---------------------------------------------------------------------------
# 9. Slice 5A Round-4 Regressions (all #203 M1-M7 repros)
# ---------------------------------------------------------------------------

def test_slice5a_r4_depth1_root_types_dns_aliasing_json5_multiline_and_xml_pi():
    import json

    # [#203 M1] >32KiB GeoJSONL nested properties.type must NOT override depth-1 root type
    m1_a = json.dumps({"type": "Feature", "geometry": None, "properties": {"type": "FeatureCollection", "pad": "x" * 32_768}}) + "\n"
    evs_m1a = extract_geojsonl_spatial_skeleton(m1_a, "m1a.geojsonl")
    assert len(evs_m1a) == 1 and evs_m1a[0].event_id.endswith("::geo:feature_1")
    m1_b = json.dumps({"features": [{"type": "Feature", "pad": "x" * 32_768}], "type": "FeatureCollection"}) + "\n"
    evs_m1b = extract_geojsonl_spatial_skeleton(m1_b, "m1b.geojsonl")
    assert len(evs_m1b) == 1 and evs_m1b[0].event_id.endswith("::geo:featurecollection_1")

    # [#203 M2] >2MB GeoJSON nested properties.type="Topology" must NOT override depth-1 root "Feature",
    # and tail root type is found even when head has 0 recognized types
    m2_a = json.dumps({"type": "Feature", "geometry": None, "properties": {"type": "Topology", "pad": "x" * 2_000_050}}) + "\n"
    evs_m2a = extract_kml_gpx_geojson_skeleton(m2_a, "m2a.geojson")
    assert len(evs_m2a) == 1 and evs_m2a[0].event_id.endswith("::geo:Feature")
    m2_b = '{"blob":"' + ("x" * 2_000_050) + '","type":"FeatureCollection","features":[]}\n'
    evs_m2b = extract_kml_gpx_geojson_skeleton(m2_b, "m2b.geojson")
    assert len(evs_m2b) == 1 and evs_m2b[0].event_id.endswith("::geo:FeatureCollection")

    # [#203 M3] Sole SOA above 250k lines is never dropped
    m3_zone = ("; comment\n" * 125_128) + "@ IN SOA ns.ex. admin.ex. 1 2 3 4 5\n" + ("$TTL 60\n" * 124_872)
    evs_m3 = extract_dns_zone_squid_skeleton(m3_zone, "m3.zone")
    assert any(e.event_id.split("::", 1)[-1].startswith("dns:SOA:") for e in evs_m3)

    # [#203 M4] Periodic alternating NS/MX transitions (239 transitions / 120 slots) never alias away MX
    m4_zone = ("@ NS ns.ex.\n@ MX 10 mail.ex.\n" * 119) + "@ NS ns.ex.\n"
    evs_m4 = extract_dns_zone_squid_skeleton(m4_zone, "m4.zone")
    m4_ids = [e.event_id.split("::", 1)[-1] for e in evs_m4]
    assert any(eid.startswith("dns:NS:") for eid in m4_ids)
    assert any(eid.startswith("dns:MX:") for eid in m4_ids)

    # [#203 M5] JSON5 backslash-continued multiline string with `/*` does not hide following keys
    m5_src = '{\n  msg: "first\\\n/* still a string",\n  real: 1,\n  next: 2\n}\n'
    evs_m5 = extract_json5_jsonld_skeleton(m5_src, "m5.json5")
    m5_ids = [e.event_id.split("::", 1)[-1] for e in evs_m5]
    assert "json:real" in m5_ids and "json:next" in m5_ids

    # [#203 M6] Non-alphanumeric quoted key `"/"` preserves leading prefix coverage (>=85%)
    m6_src = '{\n  "/": {\n      "items": []\n  }\n}\n'
    evs_m6 = extract_json5_jsonld_skeleton(m6_src, "m6.jsonld")
    covered = sum(e.end_line - e.start_line + 1 for e in evs_m6)
    assert covered / len(m6_src.splitlines()) >= 0.85
    assert evs_m6[0].start_line == 1 and '"/"' in evs_m6[0].signature

    # [#203 M7] `<!--` inside XML `<?...?>` PI does not swallow subsequent `<gpx>` / `<trk/>`
    m7_gpx = "<?export <!--?>\n<gpx>\n<trk/>\n</gpx>\n"
    evs_m7 = extract_kml_gpx_geojson_skeleton(m7_gpx, "m7.gpx")
    m7_ids = [e.event_id.split("::", 1)[-1] for e in evs_m7]
    assert "geo:gpx" in m7_ids and "geo:trk" in m7_ids


# ---------------------------------------------------------------------------
# 10. Slice 5A Round-5 Regressions (all #206 4 MEDIUM repros)
# ---------------------------------------------------------------------------

def test_slice5a_r5_tail_boundary_middle_root_unicode_escapes_and_blank_prefix():
    import json

    # [#206 #1] Root "type" starting at exact -4096 boundary must be detected cleanly
    child = {
        "geometry": {"type": "Point", "coordinates": [0, 0]},
        "properties": {"pad": "x" * 2_000_001},
        "type": "Feature",
    }
    r5_1 = json.dumps({"features": [child], "type": "FeatureCollection", "note": "x" * 4059}, separators=(",", ":"))
    assert r5_1[-4096:].startswith('"type"')
    evs_1_gj = extract_kml_gpx_geojson_skeleton(r5_1 + "\n", "b.geojson")
    assert len(evs_1_gj) == 1 and evs_1_gj[0].event_id.endswith("::geo:FeatureCollection")
    evs_1_gjl = extract_geojsonl_spatial_skeleton(r5_1 + "\n", "b.geojsonl")
    assert len(evs_1_gjl) == 1 and evs_1_gjl[0].event_id.endswith("::geo:featurecollection_1")

    # [#206 #2] Root "type":"Feature" sitting between 17KiB properties and 2MB note must win over nested types
    r5_2_gj = json.dumps(
        {"properties": {"type": "Topology", "pad": "x" * 17_000}, "type": "Feature", "geometry": None, "note": "x" * 2_000_001}
    )
    evs_2_gj = extract_kml_gpx_geojson_skeleton(r5_2_gj + "\n", "mid.geojson")
    assert len(evs_2_gj) == 1 and evs_2_gj[0].event_id.endswith("::geo:Feature")
    r5_2_gjl = json.dumps(
        {"properties": {"type": "FeatureCollection", "pad": "x" * 17_000}, "type": "Feature", "geometry": None, "note": "x" * 2_000_001}
    )
    evs_2_gjl = extract_geojsonl_spatial_skeleton(r5_2_gjl + "\n", "mid.geojsonl")
    assert len(evs_2_gjl) == 1 and evs_2_gjl[0].event_id.endswith("::geo:feature_1")

    # [#206 #3] Unicode-escaped root key/value ("t\u0079pe" / "Fe\u0061ture") decoded accurately on >2MB / >32KiB lines
    r5_3 = (
        json.dumps({"type": "Feature", "geometry": None, "properties": {"type": "Topology", "pad": "x" * 2_000_001}})
        .replace('"type"', r'"t\u0079pe"', 1)
        .replace('"Feature"', r'"Fe\u0061ture"', 1)
    )
    evs_3_gj = extract_kml_gpx_geojson_skeleton(r5_3 + "\n", "esc.geojson")
    assert len(evs_3_gj) == 1 and evs_3_gj[0].event_id.endswith("::geo:Feature")
    evs_3_gjl = extract_geojsonl_spatial_skeleton(r5_3 + "\n", "esc.geojsonl")
    assert len(evs_3_gjl) == 1 and evs_3_gjl[0].event_id.endswith("::geo:feature_1")

    # [#206 #4] Trailing blank line before first deep anchor must not drop coverage below 85%
    r5_4 = '{\n  "/": {\n\n      "items": []\n  }\n}\n'
    evs_4 = extract_json5_jsonld_skeleton(r5_4, "blank_pfx.jsonld")
    covered = sum(e.end_line - e.start_line + 1 for e in evs_4)
    assert covered / len(r5_4.splitlines()) >= 0.85


# ---------------------------------------------------------------------------
# 11. Slice 5A Round-6 Regressions (all #208 3 MEDIUM repros)
# ---------------------------------------------------------------------------

def test_slice5a_r6_step_cap_fail_closed_id_sentinel_and_blank_prefix_coverage():
    import json

    # [#208 #1] 40k children (<= 500k steps) recovers exact depth-1 root; >500k steps fails closed (never promotes nested Feature)
    child = '{"type":"Feature","geometry":null,"properties":{}}'
    r6_rec = '{"features":[' + ",".join([child] * 40_000) + '],"type":"FeatureCollection","note":"' + ("x" * 4060) + '"}\n'
    evs_rec_gj = extract_kml_gpx_geojson_skeleton(r6_rec, "rec.geojson")
    assert len(evs_rec_gj) == 1 and evs_rec_gj[0].event_id.endswith("::geo:FeatureCollection")
    evs_rec_gjl = extract_geojsonl_spatial_skeleton(r6_rec, "rec.geojsonl")
    assert len(evs_rec_gjl) == 1 and evs_rec_gjl[0].event_id.endswith("::geo:featurecollection_1")

    r6_unreach = '{"features":[' + ("[],") * 260_000 + child + '],"type":"FeatureCollection"}\n'
    evs_un_gj = extract_kml_gpx_geojson_skeleton(r6_unreach, "unreach.geojson")
    assert all(not e.event_id.endswith("::geo:Feature") for e in evs_un_gj)
    evs_un_gjl = extract_geojsonl_spatial_skeleton(r6_unreach, "unreach.geojsonl")
    assert all(not e.event_id.endswith("::geo:feature_1") for e in evs_un_gjl)

    # [#208 #2] String id "=7" must not collide with numeric id 7 on >32KiB GeoJSONL line
    r6_id_str = json.dumps({"type": "Feature", "id": "=7", "geometry": None, "properties": {}, "pad": "x" * 32_768}) + "\n"
    evs_id_str = extract_geojsonl_spatial_skeleton(r6_id_str, "id_str.geojsonl")
    assert len(evs_id_str) == 1 and evs_id_str[0].signature == 'Feature "=7"'
    r6_id_num = json.dumps({"type": "Feature", "id": 7, "geometry": None, "properties": {}, "pad": "x" * 32_768}) + "\n"
    evs_id_num = extract_geojsonl_spatial_skeleton(r6_id_num, "id_num.geojsonl")
    assert len(evs_id_num) == 1 and evs_id_num[0].signature == "Feature id=7"

    # [#208 #3] Blank prefixes and blank-only prefix chunks preserve >=85% coverage
    r6_3a = '{\n\n  "items": []\n}\n'
    evs_3a = extract_json5_jsonld_skeleton(r6_3a, "r6a.jsonld")
    assert sum(e.end_line - e.start_line + 1 for e in evs_3a) / len(r6_3a.splitlines()) >= 0.85

    r6_3b = '{\n  "/": {\n' + ("\n" * 140) + '      "items": []\n  }\n}\n'
    evs_3b = extract_json5_jsonld_skeleton(r6_3b, "r6b.jsonld")
    assert sum(e.end_line - e.start_line + 1 for e in evs_3b) / len(r6_3b.splitlines()) >= 0.85


# ---------------------------------------------------------------------------
# 12. Slice 5A Round-7 Regressions (#210 truncated JSON missing outer `}`)
# ---------------------------------------------------------------------------

def test_slice5a_r7_truncated_json_missing_outer_brace_never_promotes_nested():
    from prism.lang_tier91 import _geo_json_summary_anchor
    from prism.lang_tier244 import _geojsonl_parse_feature

    # Repro 1: truncated JSON without hitting step cap (EOF before outer `}`)
    trunc1 = r'{"properties":{"t\u0079pe":"Feature"}'
    assert _geojsonl_parse_feature(trunc1) is None
    assert _geo_json_summary_anchor(trunc1, ".geojson") is None

    # Repro 2: truncated JSON hitting step cap with nested `{...}` inside tail window
    trunc2 = '{"data":[' + ("[],") * 125_000 + '0],"properties":{"type":"Feature","pad":"' + ("x" * 4096) + '"}'
    assert _geojsonl_parse_feature(trunc2) is None
    assert _geo_json_summary_anchor(trunc2, ".geojson") is None

    # Repro 3: truncated JSON array element missing outer `]`
    trunc3 = '{"data":[' + ("[],") * 125_000 + '0],"items":[{"a":1,"type":"Feature"}'
    assert _geojsonl_parse_feature(trunc3) is None
    assert _geo_json_summary_anchor(trunc3, ".geojson") is None

    # [#212 R8] Truncated nested object whose `{` is >16KiB before end (both <=500k and >500k steps) fails closed
    trunc4 = '{"properties":{"data":[' + ("[],") * 125_000 + '0],"type":"Feature"}'
    assert _geojsonl_parse_feature(trunc4) is None
    assert _geo_json_summary_anchor(trunc4, ".geojson") is None

    trunc5 = '{"properties":{"data":[' + ("[],") * 260_000 + '0],"type":"Feature"}'
    assert _geojsonl_parse_feature(trunc5) is None
    assert _geo_json_summary_anchor(trunc5, ".geojson") is None


# ---------------------------------------------------------------------------
# 13. Slice 6 R2 Regressions (#326 M1 & M2 — GeoJSONL sampling label & GML open tag)
# ---------------------------------------------------------------------------

def test_slice6_r2_m1_geojsonl_sampled_count_provenance_and_m2_gml_open_tag_only():
    # [M1] >50,000-line GeoJSONL labels sampled window counts honestly instead of claiming exact counts
    line = '{"type":"Feature","properties":{"name":"Pt"},"geometry":null}'
    big_src = "\n".join([line] * 50_020) + "\n"
    evs = extract_geojsonl_spatial_skeleton(big_src, "huge.geojsonl")
    assert evs
    assert "sampled features" in evs[0].signature
    assert "from 50020L" in evs[0].signature

    # [M2] Single-line GML must not steal child element's gml:id for the parent FeatureCollection
    gml_line = (
        '<gml:FeatureCollection xmlns:gml="http://www.opengis.net/gml">'
        '<gml:featureMember><city gml:id="p1"/></gml:featureMember>'
        "</gml:FeatureCollection>\n"
    )
    gml_evs = extract_kml_gpx_geojson_skeleton(gml_line, "x.gml")
    assert len(gml_evs) == 1
    assert gml_evs[0].event_id == "x.gml::gml:FeatureCollection"
    assert "id=p1" not in gml_evs[0].signature







