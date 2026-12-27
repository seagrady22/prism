"""Tests for Slice 4B-i: content-sniffed extension collision dispatch (#1-#12) & `.ac -> CONTRACT` band."""
from __future__ import annotations

from pathlib import Path
import time

import pytest

from prism.lang_registry import resolve_extractor_name
from prism.skeleton import extract_skeleton
from prism.skeleton_types import infer_se_band


# ---------------------------------------------------------------------------
# 1. All 12 Empirically Verified Extension Collisions (Native + Colliding)
# ---------------------------------------------------------------------------

def test_collision_01_ac_prism_vs_autoconf():
    ac_src = "# header\ndomain auth_gate\n  law check\n    for a in [false, true]\n    expect ok = a\n"
    m4_src = "# configure.ac\nAC_INIT([demo], [1.0])\nAC_OUTPUT\n"
    assert resolve_extractor_name("contract.ac", ac_src) == "extract_ac_skeleton"
    assert resolve_extractor_name("configure.ac", m4_src) == "extract_m4_skeleton"


def test_collision_02_prt_idtech_vs_ncbi_genetic_code():
    quake_prt = "PRT1\n128\n256\n4 0 0 0 1 0 0 1 1 0 0 1 0\n"
    doom3_prt = 'particle "smoke/puff"\n{\n  stage {\n    count 20\n  }\n}\n'
    ncbi_prt = (
        "--  This is the NCBI genetic code table\n"
        + "--  Version history line\n" * 180  # pushes Genetic-code-table past 4096 B, like real gc.prt
        + 'Genetic-code-table ::= {\n  {\n    name "Standard",\n    id 1,\n    ncbieaa "FFLLSSSS"\n  }\n}\n'
    )
    ncbi_short = 'Genetic-code-table ::= {\n  {\n    name "Standard",\n    ncbieaa "FFLLSSSS"\n  }\n}\n'
    assert resolve_extractor_name("map01.prt", quake_prt) == "extract_idtech_rf_sgdc_elmer_skeleton"
    assert resolve_extractor_name("fx.prt", doom3_prt) == "extract_idtech_rf_sgdc_elmer_skeleton"
    assert resolve_extractor_name("gc.prt", ncbi_prt) is None
    assert resolve_extractor_name("gc_short.prt", ncbi_short) is None


def test_collision_03_scl_plc_vs_scala_tuning():
    plc_fb = 'FUNCTION_BLOCK "PID_Ctrl"\nBEGIN\n  #Out := #Kp * #Err;\nEND_FUNCTION_BLOCK\n'
    plc_fn = "FUNCTION CalcGain : REAL\nVAR_INPUT\n  x : REAL;\nEND_VAR\n"
    scala_comment = "! meanquar.scl\n1/4-comma meantone scale\n 12\n!\n 76.049\n 193.157\n 310.265\n 2/1\n"
    scala_bare = "Function of 12-tone equal temperament\n 12\n 100.0\n 200.0\n 300.0\n 2/1\n"
    assert resolve_extractor_name("pid.scl", plc_fb) == "extract_scilab_plc_skeleton"
    assert resolve_extractor_name("gain.scl", plc_fn) == "extract_scilab_plc_skeleton"
    assert resolve_extractor_name("meanquar.scl", scala_comment) is None
    assert resolve_extractor_name("tet12.scl", scala_bare) is None


def test_collision_04_list_debian_apt_vs_iers_leap_seconds():
    apt_classic = "# Debian bookworm\ndeb [signed-by=/usr/share/keyrings/deb.gpg] https://deb.debian.org/debian bookworm main\n"
    apt_src = "deb-src http://archive.ubuntu.com/ubuntu noble main universe\n"
    apt_deb822 = "Types: deb deb-src\nURIs: https://deb.debian.org/debian\nSuites: bookworm\n"
    iers_list = (
        "#\tATOMIC TIME\n#\tLEAP SECOND\n"
        "#$ 3967574400\n#@ 4007203200\n"
        "2272060800\t10\t# 1 Jan 1972\n"
        "3692217600\t37\t# 1 Jan 2017\n"
    )
    plain_list = "deb 123\nalpha\nbeta\n"
    assert resolve_extractor_name("sources.list", apt_classic) == "extract_distro_repo_ignition_skeleton"
    assert resolve_extractor_name("ubuntu.list", apt_src) == "extract_distro_repo_ignition_skeleton"
    assert resolve_extractor_name("debian.list", apt_deb822) == "extract_distro_repo_ignition_skeleton"
    assert resolve_extractor_name("iers_leap_seconds.list", iers_list) is None
    assert resolve_extractor_name("words.list", plain_list) is None


def test_collision_05_mm_objcpp_vs_metamath_and_freemind():
    objcpp = '#import <Foundation/Foundation.h>\n@interface View : NSObject\n@end\n'
    plain_cpp_mm = "ComputeOvertime(hours)\n"
    metamath_hdr = "$( This is demo0.mm. $)\n$c 0 + = -> ( ) term wff |- $.\n$v t r s P Q $.\n"
    metamath_long_open = "$( " + ("Metamath intro comment.\n" * 200) + "$)\n$c a $.\n"
    metamath_stmts = "$c a b $.\n$v x y $.\nax $a |- x $.\n"
    freemind_xml = '<?xml version="1.0" encoding="UTF-8"?>\n<map version="1.0.1"><node TEXT="Root"/></map>\n'
    freemind_map = '<map version="0.9.0">\n  <node TEXT="Mindmap"/>\n</map>\n'
    freemind_commented = '<!-- header -->\n<map version="1.0.1"><node TEXT="root"/></map>\n'
    freemind_with_include_comment = '<!--\n#include <stdio.h>\n-->\n<map version="1.0.1"/>\n'
    metamath_with_include_comment = "$( Note:\n#include <stdio.h>\n$)\n$c a $.\n"
    metamath_after_decl_include = "$c x $.\n$(\n#include <x>\n$)\n"
    metamath_midline_include = "$c x $. $(\n#include <x>\n$)\n"
    assert resolve_extractor_name("View.mm", objcpp) == "extract_objcpp_skeleton"
    assert resolve_extractor_name("View.mm", plain_cpp_mm) == "extract_objcpp_skeleton"
    assert resolve_extractor_name("demo0.mm", metamath_hdr) is None
    assert resolve_extractor_name("long_hdr.mm", metamath_long_open) is None
    assert resolve_extractor_name("stmts.mm", metamath_stmts) is None
    assert resolve_extractor_name("notes.mm", freemind_xml) is None
    assert resolve_extractor_name("outline.mm", freemind_map) is None
    assert resolve_extractor_name("mind.mm", freemind_commented) is None
    assert resolve_extractor_name("mind_inc.mm", freemind_with_include_comment) is None
    assert resolve_extractor_name("mm_inc.mm", metamath_with_include_comment) is None
    assert resolve_extractor_name("x.mm", metamath_after_decl_include) is None
    assert resolve_extractor_name("mid.mm", metamath_midline_include) is None
    # #165 #1, #169 #1, #172: ObjC++ with `// $(` / `// $)` stays ObjC++, while Metamath `$c // $.` returns None
    assert resolve_extractor_name("a.mm", "int x; // $(\n// $)\n#include <vector>\n") == "extract_objcpp_skeleton"
    assert resolve_extractor_name("b.mm", "// $(\n#include <vector>\n// $)\n") == "extract_objcpp_skeleton"
    assert resolve_extractor_name("c.mm", "int x;// $(\n#include <vector>\nint y;// $)\n") == "extract_objcpp_skeleton"
    assert resolve_extractor_name("slash.mm", "$c // $.\n") is None
    # #174: Metamath comment between label and $a/$f/$e/$p still detected as Metamath
    assert resolve_extractor_name("ax.mm", "ax $( note $) $a |- T $.\n") is None


def test_collision_06_epd_musescore_metafont_vs_chess_fen_epd():
    mf_src = 'mode_def ljfour = enddef;\nbeginchar("A", 10pt#, 10pt#, 0);\nendchar;\n'
    chess_epd = "8/2K5/8/8/8/8/3p4/1k2N3 b - - wdl_table 2; wdl 2; dtz 1;\n"
    chess960_epd = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b HAha e3 bm c5;\n"
    assert resolve_extractor_name("font.epd", mf_src) == "extract_musescore_metafont_skeleton"
    assert resolve_extractor_name("endgame.epd", chess_epd) is None
    assert resolve_extractor_name("chess960.epd", chess960_epd) is None


def test_collision_07_sdf_vlsi_vs_pubchem_mdl_molfile():
    vlsi_sdf = '(DELAYFILE\n  (SDFVERSION "3.0")\n  (CELL\n    (CELLTYPE "INV_X1")\n  )\n)\n'
    mdl_v2000 = "444097\n  -OEChem-12262622412D\n\n 75 78  0     0  0  0  0  0  0999 V2000\n    8.8575   -1.1537    0.0000 Fe  0  2\nM  END\n$$$$\n"
    mdl_large_nospace = "999999\n  RDKit\n\n105110  0  0  0  0  0  0  0  0999 V2000\n    1.0 2.0 3.0 C 0 0\n"
    mdl_v3000 = "mol3k\n  Prog\n\n  0  0  0     0  0            999 V3000\nM  V30 BEGIN CTAB\nM  END\n$$$$\n"
    assert resolve_extractor_name("chip.sdf", vlsi_sdf) == "extract_lef_def_sdf_skeleton"
    assert resolve_extractor_name("heme_b.sdf", mdl_v2000) == "extract_fasta_bed_xyz_mol_skeleton"
    assert resolve_extractor_name("peptide.sdf", mdl_large_nospace) == "extract_fasta_bed_xyz_mol_skeleton"
    assert resolve_extractor_name("mol3k.sdf", mdl_v3000) == "extract_fasta_bed_xyz_mol_skeleton"

    # #155 #1 & #159 #2: End-to-end extract_skeleton on MDL .sdf produces mol:/mol_blk:/sdf_prop: (incl. multi-space >  <ID>)
    water_sdf = "Water\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n> <FORMULA>\nH2O\n\n>  <ID>\n42\n\n$$$$\n"
    wevs = extract_skeleton(water_sdf, "water.sdf")
    assert any("mol:Water" in e.event_id for e in wevs)
    assert any("mol_blk:L4" in e.event_id for e in wevs)
    assert any("sdf_prop:FORMULA" in e.event_id for e in wevs)
    assert any("sdf_prop:ID" in e.event_id for e in wevs)
    assert not any("xyz:" in e.event_id for e in wevs)

    # #161 #2: Multi-record SDF emits molecule titles for every record separated by $$$$
    multi_sdf = (
        "Water\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
        "Methane\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
    )
    mevs = extract_skeleton(multi_sdf, "multi.sdf")
    assert any("mol:Water" in e.event_id for e in mevs)
    assert any("mol:Methane" in e.event_id for e in mevs)
    assert not any("xyz:" in e.event_id for e in mevs)

    # #163 #2: MDL .sdf titled "(CELL) assay" or "(CELL assay)" routes to MDL mol (never VLSI SDF)
    mdl_cell_title = "(CELL) assay\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
    mdl_cell_space = "(CELL assay)\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
    assert resolve_extractor_name("cell_assay.sdf", mdl_cell_title) == "extract_fasta_bed_xyz_mol_skeleton"
    assert resolve_extractor_name("cell_space.sdf", mdl_cell_space) == "extract_fasta_bed_xyz_mol_skeleton"
    cevs = extract_skeleton(mdl_cell_title, "cell_assay.sdf")
    assert any("mol:_CELL__assay" in e.event_id for e in cevs) and any("mol_blk:L4" in e.event_id for e in cevs)
    assert not any("xyz:" in e.event_id for e in cevs)

    # #165 #2: Multi-record MDL .sdf where record 2 is titled "(CELL assay)" still routes to MDL mol
    multi_cell_rec2 = (
        "A\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
        "(CELL assay)\n  RDKit\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n$$$$\n"
    )
    assert resolve_extractor_name("multi_cell.sdf", multi_cell_rec2) == "extract_fasta_bed_xyz_mol_skeleton"
    m2evs = extract_skeleton(multi_cell_rec2, "multi_cell.sdf")
    assert any("mol:A" in e.event_id for e in m2evs) and any("mol:_CELL_assay_" in e.event_id for e in m2evs)
    assert not any("xyz:" in e.event_id for e in m2evs)

    # #169 #2: VLSI SDF with a leading /* ... V2000 ... */ banner stays VLSI SDF
    vlsi_banner_v2000 = (
        "/*\n"
        " * timing export\n"
        " * 2024 release V2000\n"
        " * 1 2 0 0 0 999 V2000\n"
        " */\n"
        '(DELAYFILE\n  (SDFVERSION "3.0")\n  (CELL\n    (CELLTYPE "INV_X1")\n  )\n)\n'
    )
    assert resolve_extractor_name("banner_v2000.sdf", vlsi_banner_v2000) == "extract_lef_def_sdf_skeleton"


def test_collision_08_09_10_spice_net_lib_ckt_vs_native():
    # #8 .net: KiCad / SPL native vs SPICE netlist
    kicad_net = '(export (version "E")\n  (components (comp (ref "R1")))\n  (nets (net (code "1") (name "GND")))\n)\n'
    spice_net = '* SkyWater inverter\n.lib "sky130.lib.spice" tt\nVdd vdd 0 DC 1.8\nX1 in vdd 0 out inv\n.end\n'
    assert resolve_extractor_name("board.net", kicad_net) == "extract_spl_yq_xdg_skeleton"
    assert resolve_extractor_name("skywater_inverter.net", spice_net) == "extract_spice_skeleton"

    # #9 .lib: Synopsys Liberty vs SPICE model library
    liberty_lib = "library (sky130) {\n  delay_model : table_lookup;\n  cell (inv1) {\n    area : 3.5;\n  }\n}\n"
    spice_lib = "** Bipolar model\n.model M_NPN nbjt level=1\n+ options base.depth=0.15\n"
    assert resolve_extractor_name("cells.lib", liberty_lib) == "extract_liberty_skeleton"
    assert resolve_extractor_name("ngspice_pebjt.lib", spice_lib) == "extract_spice_skeleton"

    # #10 .ckt: Verilog-A/AMS vs SPICE circuit (including lowercase "analog ..." title card!)
    veriloga_ckt = '`include "disciplines.vams"\nmodule res(p, n);\n  analog V(p, n) <+ I(p, n) * 1000;\nendmodule\n'
    spice_ckt = "analog colpitts oscillator\nvdd dd 0 2.5\n.model ekv nmos TYPE=n\n.op\n.tran 1n 100n\n"
    assert resolve_extractor_name("res.ckt", veriloga_ckt) == "extract_veriloga_ams_skeleton"
    assert resolve_extractor_name("colpitts.ckt", spice_ckt) == "extract_spice_skeleton"


def test_collision_11_dict_and_symbols_openfoam_debian_vs_cmudict():
    # #11a .dict: OpenFOAM (inline & next-line brace) vs CMUdict
    foam_inline = "FoamFile {\n  version 2.0;\n  class dictionary;\n}\nsolvers { p { solver PCG; } }\n"
    foam_nextline = "/* OpenFOAM header */\nFoamFile\n{\n  version 2.0;\n  object fvSolution;\n}\n"
    foam_fragment_kv = "alpha 0.5;\nbeta 1.0;\n"
    foam_fragment_multi = "alpha 0.5; beta 1;\n"
    foam_fragment_inc = '#include "commonCoeffs"\n#calc "2 * $alpha"\n'
    foam_fragment_subdict = "p {\n  solver PCG;\n}\n"
    cmudict = "'bout B AW1 T\n'cause K AH0 Z\naaron EH1 R AH0 N\n"
    assert resolve_extractor_name("fvSolution.dict", foam_inline) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("transport.dict", foam_nextline) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("coeffs.dict", foam_fragment_kv) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("multi.dict", foam_fragment_multi) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("inc.dict", foam_fragment_inc) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("sub.dict", foam_fragment_subdict) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("cmudict.dict", cmudict) is None

    # #11b .symbols: Debian dpkg-gensymbols (incl. multi-dot soname & Build-Depends-Package) vs CMUdict
    deb_sym = "libfoo.so.1 libfoo1 #MINVER#\n foo_init@Base 1.0.0\n"
    deb_multidot = "libawesome.sound.so.2 libawesome2 #MINVER#\n snd_open@Base 2.0\n"
    deb_bdp = "* Build-Depends-Package: libfoo-dev\n foo_init@Base 1.0.0\n"
    cmu_sym = "AA\nAA0\nAA1\nAA2\nAE\nAE0\n"
    non_deb_sym = "foo.something bar\na.so.txt baz\n"
    assert resolve_extractor_name("libfoo.symbols", deb_sym) == "extract_debian_pkg_gnome_schema_skeleton"
    assert resolve_extractor_name("libawesome.symbols", deb_multidot) == "extract_debian_pkg_gnome_schema_skeleton"
    assert resolve_extractor_name("libfoo.symbols", deb_bdp) == "extract_debian_pkg_gnome_schema_skeleton"
    assert resolve_extractor_name("cmudict.symbols", cmu_sym) is None
    assert resolve_extractor_name("fake.symbols", non_deb_sym) is None


def test_collision_12_dat_dimacs_gmpl_gams_vs_psl_and_prose():
    dimacs = "c 3-SAT instance\np cnf 3 2\n1 -2 0\n2 3 0\n"
    gmpl = "data;\nset I := a b c;\nparam c := a 1 b 2;\nend;\n"
    gmpl_nodata = "set PROD := bands coils;\nparam rate := bands 200 coils 140;\n"
    ampl_tr = "param cost (tr): A B :=\nX 1 2\nY 3 4;\n"
    ampl_adj = "param: cost weight := A 1 2;\n"
    gams_hdr = "Sets\n  i canning plants / seattle, san-diego /;\n"
    gams_inline = "Parameters a(i) capacity / seattle 350 /;\nVariables x(i,j), z;\n"
    psl = (
        "// This Source Code Form is subject to the terms of the Mozilla Public\n"
        "// ===BEGIN ICANN DOMAINS===\nac\ncom.ac\nedu.ac\n"
    )
    prose_dat = "Set up the server\nParameter count\nVariable x\nTable of contents\n"
    numeric_dat = "1.0 2.0 3.0\n4.0 5.0 6.0\n"
    assert resolve_extractor_name("inst.dat", dimacs) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("model.dat", gmpl) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("diet.dat", gmpl_nodata) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("cost.dat", ampl_tr) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("multi_param.dat", ampl_adj) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("trnsport.dat", gams_hdr) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("vars.dat", gams_inline) == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("public_suffix_list.dat", psl) is None
    assert resolve_extractor_name("notes.dat", prose_dat) is None
    assert resolve_extractor_name("codata.dat", numeric_dat) is None


# ---------------------------------------------------------------------------
# 2. Bounded Prefix, BOM/CRLF Normalization & Linear-Time ReDoS Safety
# ---------------------------------------------------------------------------

def test_bounded_prefix_bom_crlf_and_linear_time_safety():
    # UTF-8 BOM + CRLF on OpenFOAM .dict and SPICE .ckt
    foam_crlf = "\ufeffFoamFile\r\n{\r\n  version 2.0;\r\n}\r\n"
    spice_crlf = "\ufeff* Title\r\n.model d1 d\r\n.tran 1n 10n\r\n"
    assert resolve_extractor_name("fv.dict", foam_crlf) == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("rc.ckt", spice_crlf) == "extract_spice_skeleton"

    # #155 #5: >4 KiB comment/license headers do not blind native dispatch (bounded 64 KiB scan)
    assert resolve_extractor_name("vendor.list", ("# license line\n" * 500) + "deb https://example.org/debian stable main\n") == "extract_distro_repo_ignition_skeleton"
    assert resolve_extractor_name("banner.dict", ("// path /* keep scanning\n" * 400) + "FoamFile\n{\n  version 2.0;\n}\n") == "extract_cfd_openfoam_dict_cas_skeleton"
    assert resolve_extractor_name("banner.scl", "(* " + ("PLC license\n" * 500) + "*)\nFUNCTION_BLOCK \"FB1\"\nBEGIN\nEND_FUNCTION_BLOCK\n") == "extract_scilab_plc_skeleton"
    assert resolve_extractor_name("banner.prt", ("// doom3 license\n" * 500) + "particle spark {\n  stage {}\n}\n") == "extract_idtech_rf_sgdc_elmer_skeleton"
    assert resolve_extractor_name("banner.symbols", ("# debian symbols banner\n" * 500) + "libfoo.so.1 libfoo1 #MINVER#\n") == "extract_debian_pkg_gnome_schema_skeleton"
    assert resolve_extractor_name("banner.dat", ("c dimacs comment\n" * 500) + "p cnf 10 20\n1 -2 0\n") == "extract_dimacs_gmpl_gams_opt_skeleton"
    assert resolve_extractor_name("banner.ckt", ("* spice header comment\n" * 500) + ".model d1 d\n.tran 1n 10n\n") == "extract_spice_skeleton"

    # Marker strictly past 64 KiB scan limit does not scan megabytes of data
    huge_non_foam = ("'word W ER1 D\n" * 6000) + "FoamFile {\n}\n"
    assert resolve_extractor_name("huge.dict", huge_non_foam) is None

    # Adversarial long single-line inputs complete in milliseconds (zero ReDoS)
    adversarial = [
        ("a.prt", "particle " + (" " * 4000) + "x\n"),
        ("a.scl", "FUNCTION " + ("a" * 4000) + "!\n"),
        ("a.list", "deb [" + ("a" * 4000) + "\n"),
        ("a.epd", "8/8/8/8/8/8/8/8 w " + ("K" * 4000) + "\n"),
        ("a.sdf", "12 34 " + ("0" * 4000) + "\n"),
        ("a.dat", "Parameters a " + ("x" * 4000) + "\n"),
        ("a.symbols", ("a." * 2000) + "so foo\n"),
        ("quad.dict", ("/**/" * 16000) + "alpha 0.5;\n"),
        ("quad.mm", ("<!-- c -->" * 6000) + "<map/>\n"),
    ]
    t0 = time.monotonic()
    for fname, payload in adversarial:
        res = resolve_extractor_name(fname, payload)
        if fname == "quad.dict":
            assert res == "extract_cfd_openfoam_dict_cas_skeleton"
        elif fname == "quad.mm":
            assert res is None
    assert time.monotonic() - t0 < 0.25


# ---------------------------------------------------------------------------
# 3. `.ac -> CONTRACT` Band Classification
# ---------------------------------------------------------------------------

def test_ac_files_route_to_contract_band_without_breaking_tests_or_sql():
    assert infer_se_band("books/001-eighteen-meter-ruler/contract.ac") == "CONTRACT"
    assert infer_se_band("schema/criteria_60.ac") == "CONTRACT"
    assert infer_se_band("laws/pitch.ac") == "CONTRACT"
    assert infer_se_band("sensor.AC") == "CONTRACT"
    # #155 #2 & #159 #6: Autoconf configure.ac (even under router/) & Autoconf/m4 signatures never hit CONTRACT
    assert infer_se_band("configure.ac") == "DEVOPS"
    assert infer_se_band("configure.ac", signature="AC_INIT([foo], [1.0])") == "DEVOPS"
    assert infer_se_band("sub/configure.ac") == "DEVOPS"
    assert infer_se_band("router/configure.ac") == "DEVOPS"
    assert infer_se_band("tests/configure.ac") == "DEVOPS"
    assert infer_se_band("macros.ac", signature="AC_DEFUN([MY_MACRO], [ok])") == "MODEL"
    assert infer_se_band("macros.ac", signature="m4_define([FOO], [1])") == "MODEL"
    # #177: Complete GNU Autoconf/Autoheader/Autoupdate/Autotest & M4 built-in signatures -> MODEL
    assert infer_se_band("macros.ac", signature="AH_TEMPLATE([HAVE_FOO], [Define if available])") == "MODEL"
    assert infer_se_band("macros.ac", signature="AU_DEFUN([OLD_MACRO], [NEW_MACRO])") == "MODEL"
    assert infer_se_band("macros.ac", signature="AT_CHECK([./run], [0])") == "MODEL"
    assert infer_se_band("macros.ac", signature="dnl comment header") == "MODEL"
    assert infer_se_band("macros.ac", signature="define([BAR], [2])") == "MODEL"
    # Prism .ac laws mentioning "dataclass" stay CONTRACT (protected by fixed=True)
    assert infer_se_band("books/042/contract.ac", signature="law dataclass_policy(x) -> ok") == "CONTRACT"
    # Test paths stay UNIT/INTEGRATION; SQL stays TYPES
    assert infer_se_band("tests/test_sample.ac") == "UNIT"
    assert infer_se_band("tests/integration_flow.ac") == "INTEGRATION"
    assert infer_se_band("migrations/schema.sql") == "TYPES"

    # Extracted skeleton events for a Prism .ac contract carry band == "CONTRACT"; configure.ac carries "DEVOPS"
    src = "domain demo\n  law check\n    for a in [false, true]\n    expect ok = a\n"
    evs = extract_skeleton(src, "books/042/contract.ac")
    assert evs and all(e.band == "CONTRACT" for e in evs)
    cfg_evs = extract_skeleton("AC_INIT([foo], [1.0])\nAC_OUTPUT\n", "configure.ac")
    assert cfg_evs and all(e.band == "DEVOPS" for e in cfg_evs)


# ---------------------------------------------------------------------------
# 4. Optional Live Corpus Smoke Checks (skipped when external repos absent)
# ---------------------------------------------------------------------------

def test_live_prism_library_colliding_files_if_mounted():
    lib_books = Path("/Users/seangrady/prism-library/books")
    if not lib_books.is_dir():
        pytest.skip("external prism-library corpus not mounted")

    checks = [
        (lib_books / "021-genetic-code/dataset/gc.prt", None),
        (lib_books / "036-timekeeping-clocks/source/iers_leap_seconds.list", None),
        (lib_books / "038-formal-logic/source/metamath_demo0.mm", None),
        (lib_books / "048-rules-of-chess/sources/endgame.epd", None),
        (lib_books / "050-myoglobin-pdb-548/dataset/heme_b_cid444097.sdf", "extract_fasta_bed_xyz_mol_skeleton"),
        (lib_books / "054-spice-circuits-621/dataset/skywater_inverter.net", "extract_spice_skeleton"),
        (lib_books / "054-spice-circuits-621/dataset/ngspice_pebjt.lib", "extract_spice_skeleton"),
        (lib_books / "054-spice-circuits-621/dataset/ahkab_colpitts.ckt", "extract_spice_skeleton"),
        (lib_books / "063-english-language/sources/cmudict.dict", None),
        (lib_books / "063-english-language/sources/cmudict.symbols", None),
    ]
    checked = 0
    for fp, expected in checks:
        if not fp.is_file():
            continue
        src = fp.read_text(encoding="utf-8", errors="replace")
        assert resolve_extractor_name(fp.name, src) == expected, f"Mismatch on {fp}"
        if fp.name == "heme_b_cid444097.sdf":
            evs = extract_skeleton(src, fp.name)
            assert any("mol:" in e.event_id for e in evs) and any("mol_blk:" in e.event_id for e in evs)
            assert not any("xyz:" in e.event_id for e in evs)
        checked += 1
    assert checked >= 8
