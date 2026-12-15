"""Prism token skeletons: a compact, addressed map of code and Markdown files.

1. Extract (`extract_skeleton`, `extract_python_skeleton`, `extract_markdown_skeleton`,
   `extract_ts_skeleton`, `extract_rust_skeleton`, `extract_sql_skeleton`, `extract_cpp_skeleton`).
   Every top-level statement of a Python file becomes one entry with its exact line range:
   the module docstring, each block of imports, each constant, function and class, and each
   method of a class (`Class.method`). Decorators and the comment lines directly above a
   definition belong to it. Markdown sections (`#` to `###`, skipping fenced code), plus
   TypeScript/JavaScript, Rust, SQL DDL, and C/C++ declarations follow the same exact-span contract.
2. Rank (`assign_relative_tiers`). Entries are ranked high/mid/low against each other by
   lexical novelty. Given a task, the entries that share its words (in their name,
   signature or source lines) come first instead.
3. Compress (`compress_skeleton`). Each of the twelve bands (`prism.bands`) gets its own
   token budget, and inside it each entry is shown in full, as a one-line stub, or as its
   address only. Sidechain keys are always full and push everything else down to stubs and
   addresses (while 1-hop `neighbor_ids` stay at stub); focus entries are full too.
4. Render (`render_skeleton`) & KV-Cache Frozen Prefix (`FrozenPrefixSession`).
   `render_skeleton` produces text whose header counts that exact text; `FrozenPrefixSession`
   locks Turn-1 bytes `0..len(prefix)` and appends deduplicated `+HYDRATE` / `+FOCUS_CUE` /
   `+DELTA_NOTE` deltas strictly to the tail so provider prompt caches stay warm.
   To see an entry's exact source, read its line range from the file (`hydrate_spans`
   does the same in Python).

Tokens are estimated as UTF-8 bytes / 4 (`estimate_tokens`). Zero external dependencies
(Python standard library only). Run it from a shell with
`python -m prism <files or folders> [--task "..."]`.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterator, Mapping, Sequence

from prism.bands import DEFAULT_MULTIBAND_RACK, BandCompressorSpec, multiband_compress_bands

__all__ = [
    "SUPPORTED_SKELETON_SUFFIXES",
    "SUPPORTED_SKELETON_FILENAMES",
    "MAX_SOURCE_BYTES",
    "SkeletonEvent",
    "CompressedEvent",
    "CompressedSkeleton",
    "HydratedSpan",
    "PrefixTurnResult",
    "FrozenPrefixSession",
    "estimate_tokens",
    "infer_se_band",
    "extract_skeleton",
    "extract_file_skeleton",
    "extract_python_skeleton",
    "extract_markdown_skeleton",
    "extract_ts_skeleton",
    "extract_rust_skeleton",
    "extract_sql_skeleton",
    "extract_cpp_skeleton",
    "extract_go_skeleton",
    "extract_zig_skeleton",
    "extract_java_skeleton",
    "extract_csharp_skeleton",
    "extract_kotlin_skeleton",
    "extract_swift_skeleton",
    "extract_php_skeleton",
    "extract_ruby_skeleton",
    "extract_shell_skeleton",
    "extract_fortran_skeleton",
    "extract_matlab_skeleton",
    "extract_perl_skeleton",
    "extract_scala_skeleton",
    "extract_dart_skeleton",
    "extract_lua_skeleton",
    "extract_elixir_skeleton",
    "extract_julia_skeleton",
    "extract_r_skeleton",
    "extract_haskell_skeleton",
    "extract_ocaml_skeleton",
    "extract_erlang_skeleton",
    "extract_clojure_skeleton",
    "extract_solidity_skeleton",
    "extract_systemverilog_skeleton",
    "extract_nim_skeleton",
    "extract_lisp_skeleton",
    "extract_groovy_skeleton",
    "extract_fsharp_skeleton",
    "extract_vhdl_skeleton",
    "extract_crystal_skeleton",
    "extract_ada_skeleton",
    "extract_gleam_skeleton",
    "extract_d_skeleton",
    "extract_odin_skeleton",
    "extract_wgsl_skeleton",
    "extract_glsl_skeleton",
    "extract_nix_skeleton",
    "extract_hcl_skeleton",
    "extract_proto_skeleton",
    "extract_powershell_skeleton",
    "extract_lean_skeleton",
    "extract_cmake_skeleton",
    "extract_graphql_skeleton",
    "extract_typst_skeleton",
    "extract_vyper_skeleton",
    "extract_move_skeleton",
    "extract_cairo_skeleton",
    "extract_awk_skeleton",
    "extract_tcl_skeleton",
    "extract_makefile_skeleton",
    "extract_sfc_skeleton",
    "extract_pascal_skeleton",
    "extract_css_skeleton",
    "extract_elm_skeleton",
    "extract_vala_skeleton",
    "extract_wat_skeleton",
    "extract_objcpp_skeleton",
    "extract_rego_skeleton",
    "extract_cue_skeleton",
    "extract_fbs_skeleton",
    "extract_thrift_skeleton",
    "extract_purescript_skeleton",
    "extract_llvm_ir_skeleton",
    "extract_capnp_skeleton",
    "extract_tla_skeleton",
    "extract_starlark_skeleton",
    "extract_jsonnet_skeleton",
    "extract_idris_skeleton",
    "extract_agda_skeleton",
    "extract_dhall_skeleton",
    "extract_haxe_skeleton",
    "extract_asm_skeleton",
    "extract_dafny_skeleton",
    "extract_koka_skeleton",
    "extract_bicep_skeleton",
    "extract_dockerfile_skeleton",
    "extract_meson_skeleton",
    "extract_antlr_skeleton",
    "extract_scad_skeleton",
    "extract_justfile_skeleton",
    "extract_mlir_skeleton",
    "extract_tablegen_skeleton",
    "extract_yacc_skeleton",
    "extract_raku_skeleton",
    "extract_cobol_skeleton",
    "extract_smalltalk_skeleton",
    "extract_forth_skeleton",
    "extract_wit_skeleton",
    "extract_hlsl_skeleton",
    "extract_webidl_skeleton",
    "extract_pony_skeleton",
    "extract_prolog_skeleton",
    "extract_isabelle_skeleton",
    "extract_gdscript_skeleton",
    "extract_qml_skeleton",
    "extract_rescript_skeleton",
    "extract_fstar_skeleton",
    "extract_p4_skeleton",
    "extract_mojo_skeleton",
    "extract_chapel_skeleton",
    "extract_modelica_skeleton",
    "extract_nushell_skeleton",
    "extract_sml_skeleton",
    "extract_alloy_skeleton",
    "extract_promela_skeleton",
    "extract_fish_skeleton",
    "extract_squirrel_skeleton",
    "extract_opencl_skeleton",
    "extract_metal_skeleton",
    "extract_janet_skeleton",
    "extract_wren_skeleton",
    "extract_actionscript_skeleton",
    "extract_factor_skeleton",
    "extract_wolfram_skeleton",
    "extract_gherkin_skeleton",
    "extract_bqn_skeleton",
    "extract_red_skeleton",
    "extract_dot_skeleton",
    "extract_uiua_skeleton",
    "extract_j_skeleton",
    "extract_pike_skeleton",
    "extract_eiffel_skeleton",
    "extract_io_skeleton",
    "extract_fennel_skeleton",
    "extract_bluespec_skeleton",
    "extract_ballerina_skeleton",
    "extract_qsharp_skeleton",
    "extract_hy_skeleton",
    "extract_coffeescript_skeleton",
    "extract_moonscript_skeleton",
    "extract_xquery_skeleton",
    "extract_ats_skeleton",
    "extract_ceylon_skeleton",
    "extract_slang_skeleton",
    "extract_nickel_skeleton",
    "extract_smithy_skeleton",
    "extract_flix_skeleton",
    "extract_astro_skeleton",
    "extract_livescript_skeleton",
    "extract_grain_skeleton",
    "extract_gnuplot_skeleton",
    "extract_rexx_skeleton",
    "extract_d2_skeleton",
    "extract_plantuml_skeleton",
    "extract_shaderlab_skeleton",
    "extract_logtalk_skeleton",
    "extract_clean_skeleton",
    "extract_imba_skeleton",
    "extract_ahk_skeleton",
    "extract_clarity_skeleton",
    "extract_abap_skeleton",
    "extract_ptx_skeleton",
    "extract_xslt_skeleton",
    "extract_less_skeleton",
    "extract_processing_skeleton",
    "extract_gml_skeleton",
    "extract_ink_skeleton",
    "extract_tact_skeleton",
    "extract_bitbake_skeleton",
    "extract_asn1_skeleton",
    "extract_stylus_skeleton",
    "extract_pug_skeleton",
    "extract_twig_skeleton",
    "extract_openqasm_skeleton",
    "extract_datalog_skeleton",
    "extract_minizinc_skeleton",
    "extract_osl_skeleton",
    "extract_ldscript_skeleton",
    "extract_handlebars_skeleton",
    "extract_haml_skeleton",
    "extract_liquid_skeleton",
    "extract_ejs_skeleton",
    "extract_jinja_skeleton",
    "extract_erb_skeleton",
    "extract_rpmspec_skeleton",
    "extract_kdl_skeleton",
    "extract_why3_skeleton",
    "extract_mermaid_skeleton",
    "extract_spvasm_skeleton",
    "extract_viper_skeleton",
    "extract_oberon_skeleton",
    "extract_dylan_skeleton",
    "extract_lobster_skeleton",
    "extract_cython_skeleton",
    "extract_circom_skeleton",
    "extract_stan_skeleton",
    "extract_faust_skeleton",
    "extract_yang_skeleton",
    "extract_noir_skeleton",
    "extract_supercollider_skeleton",
    "extract_gdshader_skeleton",
    "extract_nsis_skeleton",
    "extract_jq_skeleton",
    "extract_m4_skeleton",
    "extract_peg_skeleton",
    "extract_avdl_skeleton",
    "extract_cddl_skeleton",
    "extract_inno_skeleton",
    "extract_rst_skeleton",
    "extract_asciidoc_skeleton",
    "extract_batch_skeleton",
    "extract_yul_skeleton",
    "extract_smt2_skeleton",
    "extract_org_skeleton",
    "extract_sway_skeleton",
    "extract_usf_skeleton",
    "extract_sdc_skeleton",
    "extract_ron_skeleton",
    "extract_vbscript_skeleton",
    "extract_autoit_skeleton",
    "extract_leo_skeleton",
    "extract_huff_skeleton",
    "extract_ebnf_skeleton",
    "extract_reasonml_skeleton",
    "extract_gcode_skeleton",
    "extract_sed_skeleton",
    "extract_texinfo_skeleton",
    "extract_bc_skeleton",
    "extract_ispc_skeleton",
    "extract_futhark_skeleton",
    "extract_vcl_skeleton",
    "extract_gn_skeleton",
    "extract_boogie_skeleton",
    "extract_cadence_skeleton",
    "extract_renpy_skeleton",
    "extract_pddl_skeleton",
    "extract_bpftrace_skeleton",
    "extract_sail_skeleton",
    "extract_applescript_skeleton",
    "extract_firrtl_skeleton",
    "extract_nusmv_skeleton",
    "extract_systemtap_skeleton",
    "extract_clingo_skeleton",
    "extract_sas_skeleton",
    "extract_stata_skeleton",
    "extract_postscript_skeleton",
    "extract_ninja_skeleton",
    "extract_povray_skeleton",
    "extract_spice_skeleton",
    "extract_selinux_te_skeleton",
    "extract_asl_skeleton",
    "extract_cfengine_skeleton",
    "extract_roff_skeleton",
    "extract_salt_sls_skeleton",
    "extract_kicad_skeleton",
    "extract_xcconfig_skeleton",
    "extract_zon_skeleton",
    "extract_bmethod_skeleton",
    "extract_sparql_skeleton",
    "extract_turtle_skeleton",
    "extract_cypher_skeleton",
    "extract_prql_skeleton",
    "extract_systemd_skeleton",
    "extract_vimscript_skeleton",
    "extract_prisma_skeleton",
    "extract_pkl_skeleton",
    "extract_automake_skeleton",
    "extract_usda_skeleton",
    "extract_gettext_po_skeleton",
    "extract_fluent_ftl_skeleton",
    "extract_ini_cfg_skeleton",
    "extract_plist_pbxproj_skeleton",
    "extract_nginx_skeleton",
    "extract_desktop_entry_skeleton",
    "extract_winreg_skeleton",
    "extract_bazel_skeleton",
    "extract_hxml_skeleton",
    "extract_msbuild_skeleton",
    "extract_svg_skeleton",
    "extract_diff_patch_skeleton",
    "extract_vs_sln_skeleton",
    "extract_csh_ksh_skeleton",
    "extract_qmake_skeleton",
    "extract_podspec_skeleton",
    "extract_subtitles_skeleton",
    "extract_perl_pod_skeleton",
    "extract_latex_pkg_skeleton",
    "extract_tptp_skeleton",
    "extract_lef_def_sdf_skeleton",
    "extract_haproxy_caddy_skeleton",
    "extract_razor_skeleton",
    "extract_xliff_skeleton",
    "extract_avsc_skeleton",
    "extract_owl_rdf_skeleton",
    "extract_n3_skeleton",
    "extract_ass_subtitle_skeleton",
    "extract_tmux_skeleton",
    "extract_nuspec_skeleton",
    "extract_tfvars_skeleton",
    "extract_apple_strings_skeleton",
    "extract_vs_proj_skeleton",
    "extract_plantuml_iuml_skeleton",
    "extract_yacc_bnf_skeleton",
    "extract_velocity_skeleton",
    "extract_liberty_skeleton",
    "extract_upf_skeleton",
    "extract_docstrip_skeleton",
    "extract_jsp_skeleton",
    "extract_xaml_skeleton",
    "extract_textproto_skeleton",
    "extract_ragel_skeleton",
    "extract_opentype_fea_skeleton",
    "extract_vbnet_skeleton",
    "extract_q_kdb_skeleton",
    "extract_apl_skeleton",
    "extract_jcl_skeleton",
    "extract_rpgle_skeleton",
    "extract_qss_skeleton",
    "extract_server_conf_skeleton",
    "extract_editorconfig_skeleton",
    "extract_resx_skeleton",
    "extract_apple_ib_skeleton",
    "extract_fpga_constraints_skeleton",
    "extract_aspx_skeleton",
    "extract_gsp_skeleton",
    "extract_slim_skeleton",
    "extract_win_inf_skeleton",
    "extract_sfd_bdf_skeleton",
    "extract_kicad_lib_skeleton",
    "extract_gerber_skeleton",
    "extract_vcd_skeleton",
    "extract_arb_skeleton",
    "extract_xbase_skeleton",
    "extract_properties_skeleton",
    "extract_soong_bp_skeleton",
    "extract_ebuild_pkgbuild_skeleton",
    "extract_wavefront_obj_skeleton",
    "extract_nasm_skeleton",
    "extract_git_rules_skeleton",
    "extract_vba_form_skeleton",
    "extract_scene3d_skeleton",
    "extract_rfc_pim_ldif_skeleton",
    "extract_psd1_skeleton",
    "extract_xlf_tmx_skeleton",
    "extract_latte_rhtml_skeleton",
    "extract_ply_stl_skeleton",
    "extract_m3u_pls_skeleton",
    "extract_cnf_skeleton",
    "extract_xsd_dtd_skeleton",
    "extract_snmp_mib_skeleton",
    "extract_cedar_skeleton",
    "extract_wix_skeleton",
    "extract_nomad_skeleton",
    "extract_fx_shader_skeleton",
    "extract_wsdl_wadl_skeleton",
    "extract_gdb_lldb_skeleton",
    "extract_ohm_grammar_skeleton",
    "extract_raml_apib_skeleton",
    "extract_maven_pom_skeleton",
    "extract_antlr_lemon_skeleton",
    "extract_wiki_markup_skeleton",
    "extract_linter_rc_skeleton",
    "extract_verilog_hdr_do_skeleton",
    "extract_debian_dsc_skeleton",
    "extract_ruby_devops_dsl_skeleton",
    "extract_sbt_skeleton",
    "extract_cnc_nc_skeleton",
    "extract_npmrc_mailmap_skeleton",
    "extract_ipc_idl_skeleton",
    "extract_modulemap_skeleton",
    "extract_javacc_jflex_skeleton",
    "extract_gyp_qbs_skeleton",
    "extract_edn_hocon_skeleton",
    "extract_mak_skeleton",
    "extract_entitlements_skeleton",
    "extract_wast_skeleton",
    "extract_midl_odl_skeleton",
    "extract_devrc_skeleton",
    "extract_eda_sch_brd_skeleton",
    "extract_pcf_wcfg_skeleton",
    "extract_spef_skeleton",
    "extract_glyphs_skeleton",
    "extract_radare2_skeleton",
    "extract_cabal_skeleton",
    "extract_lilypond_skeleton",
    "extract_rbs_rbi_skeleton",
    "extract_nft_pf_skeleton",
    "extract_heex_eex_skeleton",
    "extract_typespec_skeleton",
    "extract_godot_scene_skeleton",
    "extract_rtlil_blif_skeleton",
    "extract_win_rc_manifest_skeleton",
    "extract_ocamllex_menhir_skeleton",
    "extract_asdf_skeleton",
    "extract_gnat_gpr_skeleton",
    "extract_gff_gtf_skeleton",
    "extract_pgn_sgf_skeleton",
    "extract_quarto_rmd_skeleton",
    "extract_udev_rules_skeleton",
    "extract_shell_vim_rc_skeleton",
    "extract_pdb_cif_skeleton",
    "extract_veryl_spade_skeleton",
    "extract_kcl_surql_skeleton",
    "extract_aiken_skeleton",
    "extract_hare_c3_skeleton",
    "extract_delphi_form_skeleton",
    "extract_r7rs_mlb_skeleton",
    "extract_xonsh_elvish_skeleton",
    "extract_bond_bebop_skeleton",
    "extract_msil_cil_skeleton",
    "extract_aspectj_xtend_skeleton",
    "extract_cel_polar_skeleton",
    "extract_mcfunc_yarn_skeleton",
    "extract_lfe_unison_skeleton",
    "extract_roc_mint_skeleton",
    "extract_lhs_hsc_skeleton",
    "extract_di_nimble_skeleton",
    "extract_mxml_vapi_skeleton",
    "extract_cpp20_module_skeleton",
    "extract_hack_skeleton",
    "extract_ligo_teal_skeleton",
    "extract_nelua_terra_carp_skeleton",
    "extract_malloy_hql_plsql_skeleton",
    "extract_pyi_mts_cts_skeleton",
    "extract_hip_sycl_skeleton",
    "extract_why_boogie_smt_skeleton",
    "extract_gams_ampl_zpl_skeleton",
    "extract_firrtl_edif_aag_skeleton",
    "extract_gap_sage_maxima_skeleton",
    "extract_curry_mercury_clingo_skeleton",
    "extract_step_iges_dxf_skeleton",
    "extract_fasta_bed_xyz_mol_skeleton",
    "extract_pcss_ecr_unreal_skeleton",
    "extract_abc_mei_musicxml_skeleton",
    "extract_pact_ride_fe_scilla_tolk_skeleton",
    "extract_gltf_off_kicadpro_skeleton",
    "extract_jags_mata_codon_coco_skeleton",
    "extract_nq_trig_xproc_ion_skeleton",
    "extract_kml_gpx_geojson_skeleton",
    "extract_re2c_sexp_skylark_skeleton",
    "extract_manpage_troff_skeleton",
    "extract_systemd_dbginit_skeleton",
    "extract_mumps_pli_jai_skeleton",
    "extract_rnc_skeleton",
    "extract_sentinel_hcl2_skeleton",
    "extract_hpc_batch_skeleton",
    "extract_spice_spectre_skeleton",
    "extract_bvh_vrml_skeleton",
    "extract_sam_fastq_skeleton",
    "extract_jsonl_tfstate_skeleton",
    "extract_ssa_xspf_ical_skeleton",
    "extract_wixproj_vcproj_skeleton",
    "extract_spss_dc_joy_skeleton",
    "extract_snakemake_wdl_cwl_skeleton",
    "extract_opam_rockspec_skeleton",
    "extract_asymptote_metapost_skeleton",
    "extract_gromacs_nexus_skeleton",
    "extract_csl_glade_ged_skeleton",
    "extract_bst_ris_skeleton",
    "extract_expect_wsf_skeleton",
    "extract_fxh_mdl_skeleton",
    "extract_texinfo_rdoc_skeleton",
    "extract_dpk_4gl_hlasm_skeleton",
    "extract_wig_maf_phy_skeleton",
    "extract_rss_atom_skeleton",
    "extract_eda_pdc_ibis_skeleton",
    "extract_geo_wkt_qgs_skeleton",
    "extract_chordpro_board_skeleton",
    "extract_urdf_xacro_mjcf_skeleton",
    "extract_slint_skeleton",
    "extract_pest_lark_skeleton",
    "extract_csound_chuck_sfz_skeleton",
    "extract_ipdl_xdr_skeleton",
    "extract_func_zokrates_skeleton",
    "extract_austral_vale_carbon_skeleton",
    "extract_al_apex_skeleton",
    "extract_scilab_plc_skeleton",
    "extract_tikz_marko_skeleton",
    "extract_qchem_mmcif_skeleton",
    "extract_gerber_eagle_skeleton",
    "extract_stockholm_clustal_skeleton",
    "extract_gotmpl_sass_skeleton",
    "extract_ttml_vcard_eml_skeleton",
    "extract_unity_godot_uss_skeleton",
    "extract_vk_rt_shader_skeleton",
    "extract_pkgconfig_manifest_skeleton",
    "extract_hsboot_mir_skeleton",
    "extract_json5_jsonld_skeleton",
    "extract_debian_pkg_skeleton",
    "extract_firmware_hex_map_skeleton",
    "extract_bio_fa_mol2_skeleton",
    "extract_pd_maxpat_rib_skeleton",
    "extract_graphqls_mdx_mermaid_skeleton",
    "extract_luau_yue_teal_skeleton",
    "extract_blp_fxml_qtui_skeleton",
    "extract_nextflow_ros_idl_skeleton",
    "extract_valve_vdf_qc_skeleton",
    "extract_obs_query_dsl_skeleton",
    "extract_rebol_dm_genie_golo_skeleton",
    "extract_admx_networkd_skeleton",
    "extract_genbank_embl_msf_skeleton",
    "extract_dns_zone_squid_skeleton",
    "extract_fountain_nyquist_tidal_skeleton",
    "extract_cangjie_modula_self_skeleton",
    "extract_phtml_jspx_eta_skeleton",
    "extract_db_ddl_plsql_n1ql_skeleton",
    "extract_fpga_mem_srec_skeleton",
    "extract_cad_hpgl_csg_skeleton",
    "extract_visualforce_aura_skeleton",
    "extract_shell_earth_mill_skeleton",
    "extract_music_tab_strudel_skeleton",
    "extract_mbox_mdoc_man_skeleton",
    "extract_game_mod_twine_skeleton",
    "extract_hpc_vasp_orca_skeleton",
    "extract_hidl_casbin_polkit_skeleton",
    "extract_shadergraph_unity_asset_skeleton",
    "extract_classic_forth_lsp_objc_skeleton",
    "extract_pkgbuild_jenkins_packer_skeleton",
    "extract_asm_dialect_inc_skeleton",
    "extract_spl_yq_xdg_skeleton",
    "extract_pcb_cam_bom_skeleton",
    "extract_phylo_medline_skeleton",
    "extract_raku_rack_fsx_fzn_skeleton",
    "extract_devicetree_dts_skeleton",
    "extract_kconfig_bbappend_skeleton",
    "extract_vtk_xdmf_gmsh_skeleton",
    "extract_veriloga_ams_skeleton",
    "extract_selinux_cil_vtc_skeleton",
    "extract_bio_gfa_xvg_skeleton",
    "extract_pig_aql_shacl_skeleton",
    "extract_vk_mesh_task_shader_skeleton",
    "extract_embed_scatter_hex_skeleton",
    "extract_musescore_metafont_skeleton",
    "extract_zeek_bird_routing_skeleton",
    "extract_orbital_astro_las_skeleton",
    "extract_game_zscript_sqf_wml_skeleton",
    "extract_graphml_gexf_pajek_skeleton",
    "extract_pvs_mizar_twelf_hal_skeleton",
    "extract_gnuradio_rf_nec_skeleton",
    "extract_daw_reaper_ardour_skeleton",
    "extract_mapcss_nmea_igc_skeleton",
    "extract_retro_z80_6502_fasm_skeleton",
    "extract_docbook_tei_jats_skeleton",
    "extract_md_lammps_top_skeleton",
    "extract_font_glif_afm_skeleton",
    "extract_gtkw_jam_slackbuild_skeleton",
    "extract_gotmpl_sugarss_skeleton",
    "extract_objj_b_bf_skeleton",
    "extract_sbml_obo_sysbio_skeleton",
    "extract_pbrt_radiance_scene_skeleton",
    "extract_ibis_ragel_cartfile_skeleton",
    "extract_vpn_wg_netops_skeleton",
    "extract_apparmor_rsyslog_sec_skeleton",
    "extract_prism_maude_uppaal_skeleton",
    "extract_clif_qbe_sil_ir_skeleton",
    "extract_arff_pcd_envi_skeleton",
    "extract_clips_icon_simula_skeleton",
    "extract_djot_markdoc_kern_skeleton",
    "extract_beancount_ledger_hl7_skeleton",
    "extract_baml_prompty_pbtxt_skeleton",
    "extract_hurl_bruno_robot_skeleton",
    "extract_caddy_sieve_dhcpd_skeleton",
    "extract_skript_xmgrace_cnc_skeleton",
    "extract_bazelrc_dune_work_skeleton",
    "extract_spice_mps_wcnf_skeleton",
    "extract_bpmn_ecore_xmi_skeleton",
    "extract_cdl_rinex_sinex_skeleton",
    "extract_bend_hvm_koka_skeleton",
    "extract_sby_fpga_formal_skeleton",
    "extract_jcamp_pdbqt_molden_skeleton",
    "extract_eclass_systemd_aux_skeleton",
    "extract_osu_sm_chart_music_skeleton",
    "extract_modula3_seed7_lagda_skeleton",
    "extract_yara_snort_oval_sec_skeleton",
    "extract_hmmer_meme_chain_bio_skeleton",
    "extract_cartocss_vrt_nastran_skeleton",
    "extract_materialx_renderman_fgd_skeleton",
    "extract_inform7_tjs_ibmi_dds_skeleton",
    "extract_autosar_a2l_fieldbus_skeleton",
    "extract_ttx_designspace_ppd_skeleton",
    "extract_ttcn3_yin_sdl_telecom_skeleton",
    "extract_ecsv_spice_mtx_astro_skeleton",
    "extract_source2_gsc_condor_dvc_skeleton",
    "extract_ipxe_butane_routeros_skeleton",
    "extract_nearley_treetop_ttir_skeleton",
    "extract_mgf_amber_genbank_bio_skeleton",
    "extract_blackbird_serpent_tecplot_skeleton",
    "extract_eos_nxos_hba_netacl_skeleton",
    "extract_zscript_papyrus_unreal_mod_skeleton",
    "extract_systemrdl_ipxact_vlsi_skeleton",
    "extract_plc_l5x_iec61499_scada_skeleton",
    "extract_modflow_galaxy_grid_skeleton",
    "extract_bpftrace_ldap_authpolicy_skeleton",
    "extract_smali_jasmin_gir_ir_skeleton",
    "extract_gdml_xtce_apdl_aero_skeleton",
    "extract_dita_sdoc_mets_pub_skeleton",
    "extract_ifc_poly_bim_geo_skeleton",
    "extract_chai_ahk2_eql_embed_skeleton",
    "extract_pkg_vm_kickstart_skeleton",
    "extract_chordpro_synth_patch_skeleton",
    "extract_edi_fix_banking_xml_skeleton",
    "extract_gnss_geodesy_nautical_skeleton",
    "extract_freebasic_gawk_xgmml_skeleton",
    "extract_proteomics_biopax_xml_skeleton",
    "extract_hoa_ltl_fof_stil_automata_skeleton",
    "extract_arch_asm_m68k_mips_avr_skeleton",
    "extract_unix_x11_rc_config_skeleton",
    "extract_schematron_mathml_tcx_skeleton",
    "extract_templ_mako_webtpl_skeleton",
    "extract_souffle_jsonata_feel_dsl_skeleton",
    "extract_xcode_scheme_workspace_skeleton",
    "extract_rviz_gazebo_vsh_shader_skeleton",
    "extract_qchem_cp2k_qe_dft_skeleton",
    "extract_lookml_dbml_sql_dsl_skeleton",
    "extract_hlo_stablehlo_amdgcn_mlir_skeleton",
    "extract_asmdef_gdextension_rsp_skeleton",
    "extract_a3m_hhm_uniprot_msa_skeleton",
    "extract_appstream_flatpak_world_skeleton",
    "extract_candbc_drone_ros_repos_skeleton",
    "extract_opentofu_tftest_cloud_iac_skeleton",
    "extract_conllu_textgrid_usfm_ling_skeleton",
    "extract_nmr_nef_bmrb_spectro_skeleton",
    "extract_ipkg_merlin_drat_proof_skeleton",
    "extract_spdx_sarif_sbom_sec_skeleton",
    "extract_bsdl_svf_rf_jtag_skeleton",
    "extract_pac_usercss_warc_web_skeleton",
    "extract_tetgen_mesh_eps_geo_skeleton",
    "extract_gift_mediawiki_groff_edu_skeleton",
    "extract_sigma_osquery_clamav_intel_skeleton",
    "extract_cfd_chemkin_nml_deck_skeleton",
    "extract_eagle_ulp_kicad_dru_eda_skeleton",
    "extract_vegalite_mscgen_blockdiag_viz_skeleton",
    "extract_scxml_btproj_mde_statechart_skeleton",
    "extract_easybuild_spack_conan_pkg_skeleton",
    "extract_fcmacro_jscad_cad_skeleton",
    "extract_dimacs_gmpl_gams_opt_skeleton",
    "extract_context_mkiv_eqn_typeset_skeleton",
    "extract_qgc_mission_ccsds_aero_skeleton",
    "extract_dyalog_apl_link_skeleton",
    "extract_algol68_bcpl_bliss_sys_skeleton",
    "extract_idtech_ogre_material_game_skeleton",
    "extract_gel_partiql_yql_epl_query_skeleton",
    "extract_sdp_siv_netdaemon_ctl_skeleton",
    "extract_jsfx_eel2_dspreset_audio_skeleton",
    "extract_xul_xbl_xrc_ui_skeleton",
    "extract_robot_karate_bdd_test_skeleton",
    "extract_cicd_earthly_drone_pipeline_skeleton",
    "extract_spirv_ptxas_onnxtxt_ir_skeleton",
    "extract_rgbds_65816_retro_asm_skeleton",
    "extract_beancount_fpml_finance_skeleton",
    "extract_fpga_hwh_qsys_soc_skeleton",
    "extract_extxyz_gromacs_rtp_chem_skeleton",
    "extract_ead_onix_ubl_archive_xml_skeleton",
    "extract_quadlet_butane_cloudinit_sys_skeleton",
    "extract_jte_pebble_volt_tpl_web_skeleton",
    "extract_gabc_pmx_humdrum_music_skeleton",
    "extract_ncml_citygml_landxml_geo_skeleton",
    "extract_gimple_ghc_stg_compiler_ir_skeleton",
    "extract_warehouse_psql_duckdb_sql_skeleton",
    "extract_openinventor_x3dv_oogl_scene_skeleton",
    "extract_csp_openssl_websec_policy_skeleton",
    "extract_iob_conll03_brat_ml_corpus_skeleton",
    "extract_gff2_gtf2_menhir_bio_gram_skeleton",
    "extract_video_nle_vfx_compositing_skeleton",
    "extract_quantum_qec_circuit_ir_skeleton",
    "extract_automotive_capl_odx_diag_skeleton",
    "extract_ling_fst_praat_hunspell_skeleton",
    "extract_bio_neuroml_bngl_kappa_skeleton",
    "extract_radio_seismo_epanet_skeleton",
    "extract_retro_68k_8080_chiptune_skeleton",
    "extract_process_calc_mcrl2_sygus_skeleton",
    "extract_if_zil_tads3_narrative_skeleton",
    "extract_net_ios_mikrotik_p4info_skeleton",
    "extract_cellular_automata_golly_lsys_skeleton",
    "extract_linux_init_openrc_dinit_fw_skeleton",
    "extract_aviation_openair_fpl_aixm_skeleton",
    "extract_audio_genexpr_nyquist_xiz_skeleton",
    "extract_mpost_excellon_ipc356_cam_skeleton",
    "extract_optics_zemax_codev_lens_skeleton",
    "extract_gzdoom_gldefs_dehacked_skeleton",
    "extract_finance_iso20022_fixml_skeleton",
    "extract_ibm_ims_dbd_psb_mfs_skeleton",
    "extract_waf_modsec_seclang_selinux_skeleton",
    "extract_uefi_edk2_firmware_vfr_skeleton",
    "extract_cas_gap_maple_singular_skeleton",
    "extract_gis_overpass_carto_style_skeleton",
    "extract_uiua_lolcode_forth_esolang_skeleton",
    "extract_lazarus_oberon_pascal_lpi_skeleton",
    "extract_arm_cmsis_svd_mcu_desc_skeleton",
    "extract_industrial_robot_krl_rapid_ur_skeleton",
    "extract_planning_hddl_xcsp_gringo_skeleton",
    "extract_daw_qtr_font_cid_metrics_skeleton",
    "extract_jvm_tagx_facelet_freemarker_skeleton",
    "extract_rpc_ice_franca_idl_skeleton",
    "extract_ebook_opf_ncx_alto_xml_skeleton",
    "extract_gpu_cgfx_glslv_shader_skeleton",
    "extract_fpga_vivado_xpr_cbp_skeleton",
    "extract_cfd_openfoam_dict_cas_skeleton",
    "extract_proof_dedukti_lambdapi_ott_skeleton",
    "extract_idtech_md5_ldtk_level_skeleton",
    "extract_autodock_dpf_inchi_ctab_skeleton",
    "extract_audio_aupreset_h2p_sampler_skeleton",
    "extract_pld_stapl_bsdl_jedec_cupl_skeleton",
    "extract_omnetpp_ned_network_skeleton",
    "extract_fricas_spad_aldor_cas_skeleton",
    "extract_w3c_vxml_grxml_ssml_skeleton",
    "extract_eclipse_exsd_product_rcp_skeleton",
    "extract_xml_xslfo_nvdl_ditaval_skeleton",
    "extract_powerbi_tmdl_dax_pq_skeleton",
    "extract_authz_openfga_cedarschema_xacml_skeleton",
    "extract_dotnet_pubxml_settings_xml_skeleton",
    "extract_android_proguard_renderscript_skeleton",
    "extract_dft_abinit_siesta_papyrus_skeleton",
    "extract_javaee_tld_xjb_jnlp_xml_skeleton",
    "extract_retro_8051_6809_a51_asm_skeleton",
    "extract_quantum_eqasm_xbb_qobj_skeleton",
    "extract_toolchain_asdf_mise_lint_skeleton",
    "extract_lsdyna_explicit_fea_deck_skeleton",
    "extract_closure_soy_dust_template_skeleton",
    "extract_dotnet_slnx_sqlproj_runsettings_skeleton",
    "extract_nasa_pvl_ivoa_adql_sci_skeleton",
    "extract_omg_bpmn2_dmn2_sirius_xml_skeleton",
    "extract_swig_iface_rockstar_dsl_skeleton",
    "extract_cpp_template_impl_ipp_tpp_skeleton",
    "extract_osgi_bnd_e4xmi_bundle_skeleton",
    "extract_sweave_rnw_ox_dynare_stat_skeleton",
    "extract_atl_rgs_unity_controller_skeleton",
    "extract_lisp_arc_picolisp_newlisp_skeleton",
    "extract_bison_ypp_lpp_jison_sablecc_skeleton",
    "extract_vdm_eventb_kore_formal_skeleton",
    "extract_ocio_clf_osim_sci_skeleton",
    "extract_mof_ps1xml_resw_wsc_win_skeleton",
    "extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton",
    "extract_semweb_shexc_obda_r2rml_doap_skeleton",
    "extract_hpc_x10_upc_sac_dex_skeleton",
    "extract_rddl_smc_jani_fsm_model_skeleton",
    "extract_doxygen_alda_kern_music_skeleton",
    "extract_cake_nant_scons_ldraw_bsh_skeleton",
    "extract_sap_cds_bdef_ddls_rap_skeleton",
    "extract_csp_fsp_lts_process_algebra_skeleton",
    "extract_eiffel_lazarus_vb6_proj_skeleton",
    "extract_litcoffee_cjsx_gren_effekt_skeleton",
    "extract_blitzmax_purebasic_monkey2_oz_skeleton",
    "extract_rexx_fgl_jcl_proc_mainframe_skeleton",
    "extract_sml_cm_cakeml_vhdl_sim_skeleton",
    "extract_nuxmv_ta_castep_vcml_formal_sci_skeleton",
    "extract_otio_ale_sbe_jgf_vfx_schema_skeleton",
    "extract_kicad_table_quadlet_metalink_rc_skeleton",
    "extract_pyhdl_clash_hardcaml_spark_skeleton",
    "extract_urweb_ecl_dlv_links_logic_skeleton",
    "extract_godot_gdn_yyp_hxsl_game_skeleton",
    "extract_ridl_widl_cda_ocil_idl_xml_skeleton",
    "extract_mkfile_amm_jake_xstate_build_skeleton",
    "extract_vs_polyglot_msbuild_proj_skeleton",
    "extract_cocor_atg_tablegen_grammar_skeleton",
    "extract_hspice_liberty_silice_eda_skeleton",
    "extract_apple_tbd_msl_pkrvars_cfg_skeleton",
    "extract_md_forcefield_qchem_deck_skeleton",
    "extract_aspnet_master_inx_isl_jxa_skeleton",
    "extract_semweb_rdfxml_turtle_owl2_skeleton",
    "extract_gem5_isa_aarch64_baksmali_hdl_skeleton",
    "extract_dtrace_vtk_trc_lapw_sci_skeleton",
    "extract_spin_gdmo_postscript_alt_lang_skeleton",
    "extract_dotnet_t4_edmx_ruleset_skeleton",
    "extract_biblatex_bbx_cbx_lbx_skeleton",
    "extract_salesforce_aura_vf_relaxng_skeleton",
    "extract_drawio_excalidraw_vrscene_diag_skeleton",
    "extract_dmm_craft_menudef_uncrustify_cfg_skeleton",
    "extract_modelica_aadl_ssp_eiffel_skeleton",
    "extract_lalrpop_parol_alex_grammar_skeleton",
    "extract_tptp_zimpl_gobra_formal_skeleton",
    "extract_retro_asm_uxntal_forth_skeleton",
    "extract_debian_pkg_gnome_schema_skeleton",
    "extract_eda_vlsi_eblif_cad_skeleton",
    "extract_bio_stockholm_charmm_qchem_skeleton",
    "extract_reaper_sal_troff_info_skeleton",
    "extract_unix_xinetd_rc_daemon_skeleton",
    "extract_if_tads_game_formal_alias_skeleton",
    "extract_valve_kv3_gzdoom_mod_skeleton",
    "extract_jvm_jasm_parrot_nxc_skeleton",
    "extract_routing_httpd_mail_infra_skeleton",
    "extract_rpm_provisioning_manifest_skeleton",
    "extract_rinex_geodesy_metar_skeleton",
    "extract_quant_pine_mql_afl_skeleton",
    "extract_keyboard_xkb_terminfo_skeleton",
    "extract_wayland_wm_conky_desktop_skeleton",
    "extract_xpp_pta_linker_script_skeleton",
    "extract_bio_neuro_astro_spec_skeleton",
    "extract_vsix_dgml_aspnet_xml_skeleton",
    "extract_fem_openfoam_pvtk_skeleton",
    "extract_tick_painless_bi_query_skeleton",
    "extract_sva_fpga_timing_ddf_skeleton",
    "extract_music_dsl_vb_designer_skeleton",
    "extract_maya_ies_3d_ascii_skeleton",
    "extract_cas_maxima_gauss_spss_skeleton",
    "extract_sgml_s1000d_avpr_skeleton",
    "extract_devops_iac_ignore_xcode_skeleton",
    "extract_mainframe_natural_label_dsl_skeleton",
    "extract_netlogo_gaml_energyplus_skeleton",
    "extract_seatbelt_sandbox_mobileconfig_skeleton",
    "extract_jakt_ante_zir_gle_skeleton",
    "extract_fastlane_rake_snake_mlproj_skeleton",
    "extract_xmp_spice_kvn_skos_skeleton",
    "extract_defold_engine_proto_script_skeleton",
    "extract_formal_arend_lem_btor_essence_skeleton",
    "extract_unity_uxml_timeline_shaderinc_skeleton",
    "extract_idtech_rf_sgdc_elmer_skeleton",
    "extract_cloud_procfile_coredns_snyk_sys_skeleton",
    "extract_asam_opendrive_webots_argos_skeleton",
    "extract_sublime_textmate_vscode_ws_skeleton",
    "extract_intellij_eclipse_xcode_hocr_skeleton",
    "extract_eda_xilinx_cmsis_lihata_skeleton",
    "extract_daw_gendsp_carla_hydrogen_skeleton",
    "extract_natvis_idc_yaral_re_dbg_skeleton",
    "extract_kettle_tableau_bpel_traceql_skeleton",
    "extract_qgis_tldraw_tilejson_vfx_skeleton",
    "extract_iec61850_hla_uorb_industrial_skeleton",
    "extract_xasm_meep_mpb_quantum_em_skeleton",
    "extract_mjml_web_toolchain_config_skeleton",
    "extract_apple_xcprivacy_testplan_rsh_skeleton",
    "extract_biopath_gpml_kgml_rsf_skeleton",
    "extract_vs_wapproj_trx_rproj_skeleton",
    "extract_slicer_cura_fff_cad_skeleton",
    "extract_xtext_mwe2_sysml_reqif_skeleton",
    "extract_kde_kcfg_notify_hwdb_skeleton",
    "extract_jvm_jspf_kte_qute_jad_skeleton",
    "extract_lyx_jmd_sweave_wiki_skeleton",
    "extract_quakec_con_fomod_decaldef_skeleton",
    "extract_petri_pnml_lola_tina_epml_skeleton",
    "extract_birt_fop_jdo_talend_xml_skeleton",
    "extract_bmfont_gimp_palette_ctf_skeleton",
    "extract_fpga_bmm_mmi_jlink_mxproject_skeleton",
    "extract_ci_linter_nycrc_url_adm_skeleton",
    "extract_cfml_component_skeleton",
    "extract_mel_macro_skeleton",
    "extract_gemtext_texinfo_skeleton",
    "extract_gohtml_install_skeleton",
    "extract_formal_gxl_ipe_skeleton",
    "extract_diagram_papyrus_sbgn_skeleton",
    "extract_tex_clo_fd_tikz_skeleton",
    "extract_godot_dialogue_aslx_skeleton",
    "extract_vax_macro32_bliss_apl_skeleton",
    "extract_vhost_proxy_xrdml_skeleton",
    "extract_scribble_rhombus_sxp_skeleton",
    "extract_spoofax_rascal_skeleton",
    "extract_bicepparam_vsct_delphi_skeleton",
    "extract_wesl_bh_modest_skeleton",
    "extract_pmml_wkt2_toolchain_skeleton",
    "extract_sap_hana_abap_rap_skeleton",
    "extract_libreoffice_scribus_icml_skeleton",
    "extract_quantum_xsf_dftb_mzid_skeleton",
    "extract_eda_ipc2581_spice_skeleton",
    "extract_systemd_policy_xoml_skeleton",
    "extract_erlang_leex_yecc_dtl_skeleton",
    "extract_ats_clean_oberon_curry_skeleton",
    "extract_luxrender_geometry_dsl_skeleton",
    "extract_phylo_mrbayes_hmmer_skeleton",
    "extract_jetbrains_sublime_jpdl_skeleton",
    "extract_qml_meta_wxfb_skeleton",
    "extract_distro_repo_ignition_skeleton",
    "extract_picat_bosque_c2_tonel_skeleton",
    "extract_scons_bjam_tup_lint_skeleton",
    "extract_opendap_premis_archival_skeleton",
    "extract_cocoon_wsdd_faces_xml_skeleton",
    "extract_vrl_logstash_nagios_alfa_skeleton",
    "extract_satysfi_sile_zim_pub_skeleton",
    "extract_unicon_plm_algol_urbi_skeleton",
    "extract_synth_patch_qpj_gis_skeleton",
    "extract_miniprogram_wxml_wxss_skeleton",
    "extract_powerbuilder_abap_easytrieve_skeleton",
    "extract_nwscript_lslp_adv3_rgss_skeleton",
    "extract_akoma_ruleml_dxl_ixbrl_skeleton",
    "extract_karel_plcopen_velocity_skeleton",
    "extract_kaitai_txtpb_schema_skeleton",
    "extract_swiftiface_dconf_pssc_skeleton",
    "extract_soot_jimple_stratego_skeleton",
    "extract_kakoune_rpmspec_shellrc_skeleton",
    "extract_opl_mosel_npl_telecom_skeleton",
    "extract_arduino_ino_embedded_skeleton",
    "extract_vex_ogre_material_skeleton",
    "extract_fastbuild_easybuild_sky_skeleton",
    "extract_gauge_tavern_venom_qa_skeleton",
    "extract_latexmk_pajek_openfoam_skeleton",
    "extract_avisynth_dctl_jsfx_media_skeleton",
    "extract_inko_fantom_umka_cyber_skeleton",
    "extract_wannier_plumed_madx_physics_skeleton",
    "extract_scheme_aleo_sophia_contract_skeleton",
    "extract_cloud_devfile_ci_spec_skeleton",
    "extract_apertium_cg3_nlp_skeleton",
    "extract_hpsg_tdl_amr_treebank_skeleton",
    "extract_openfl_lime_qsp_quickbms_skeleton",
    "extract_retro_asm_graphviz_texmacs_skeleton",
    "extract_gqls_powerquery_bio_xds_skeleton",
    "extract_codeql_osquery_skeleton",
    "extract_twincat_plcopen_skeleton",
    "extract_freefem_cas_skeleton",
    "extract_jass_wurst_game_skeleton",
    "extract_cmm_kind_frege_logica_skeleton",
    "extract_guido_mml_tracker_skeleton",
    "extract_lofar_spice_radio_astro_skeleton",
    "extract_modflow_swan_hydro_skeleton",
    "extract_telecom_radius_enterprise_skeleton",
    "extract_esoteric_robotics_skeleton",
    "extract_catala_concerto_ergo_skeleton",
    "extract_openehr_kerml_ocl_skeleton",
    "extract_qlik_lookml_econ_skeleton",
    "extract_ti_xdc_mcuxpresso_skeleton",
    "extract_dialog_naninovel_if_skeleton",
    "extract_fusion_vfx_macro_skeleton",
    "extract_plpgsql_mson_bebop_skeleton",
    "extract_ctest_vloga_ibis_skeleton",
    "extract_figlet_svgbob_spmd_skeleton",
    "extract_kuka_src_flowgraph_skeleton",
    "extract_bsl_onescript_skeleton",
    "extract_wenyan_nadeshiko_kumir_skeleton",
    "extract_calyx_llhd_bluespec_skeleton",
    "extract_hyperscript_lasso_netlogo_skeleton",
    "extract_qe_abinit_gromacs_db_skeleton",
    "extract_nmap_nse_nasl_cna_skeleton",
    "extract_miller_oils_xonsh_skeleton",
    "extract_drools_mvel_flora_rules_skeleton",
    "extract_sparksql_fql_sdlpr_skeleton",
    "extract_music_synth_patch_dsl_skeleton",
    "extract_esterel_rebeca_jpf_skeleton",
    "extract_epics_snl_ioc_skeleton",
    "extract_amber_vmd_chimerax_skeleton",
    "extract_qlcplus_dmx_lighting_skeleton",
    "extract_langium_pollen_lout_skeleton",
    "extract_asterisk_ael_telecom_skeleton",
    "extract_clarion_4gl_template_skeleton",
    "extract_torque_vjass_geant4_skeleton",
    "extract_murex_rawtherapee_skeleton",
    "extract_paraview_vms_cbmc_skeleton",
    "extract_klayout_drc_lvs_skeleton",
    "extract_verilator_vlt_eda_skeleton",
    "extract_valgrind_supp_secrules_skeleton",
    "extract_neuromorpho_swc_prover9_skeleton",
    "extract_tracktion_daw_patch_skeleton",
    "extract_retroarch_shader_preset_skeleton",
    "extract_gzdoom_opentoonz_skeleton",
    "extract_drake_gmat_aerospace_skeleton",
    "extract_wrf_wps_njoy_skeleton",
    "extract_lintian_firejail_skeleton",
    "extract_segger_emproject_dofile_skeleton",
    "extract_opcua_nodeset_bacnet_skeleton",
    "extract_motif_uil_skeleton",
    "extract_installshield_aimms_skeleton",
    "extract_miranda_mesh_skeleton",
    "extract_freebsd_ucl_illumos_mog_skeleton",
    "extract_rpsl_stig_ckl_skeleton",
    "extract_tas_emulator_dosbox_skeleton",
    "extract_vesta_nexml_crystal_skeleton",
    "extract_neomutt_pgbouncer_unix_skeleton",
    "extract_pulseaudio_alsa_skeleton",
    "extract_gerris_moose_xspec_skeleton",
    "extract_vs_filters_keil_uvproj_skeleton",
    "extract_arpa_ngram_htk_mlf_skeleton",
    "extract_cvrplib_vrp_pdn_pbn_skeleton",
    "extract_altera_ahdl_quartus_skeleton",
    "extract_xilinx_edk_mhs_xco_skeleton",
    "extract_calibre_svrf_cadence_drf_skeleton",
    "extract_unity_inputactions_blockdiag_skeleton",
    "extract_monit_vsprops_gimp_skeleton",
    "extract_php_phpt_test_skeleton",
    "extract_swift_gyb_mintfile_skeleton",
    "extract_r_rd_rprofile_namespace_skeleton",
    "extract_ruby_jbuilder_rabl_thor_skeleton",
    "extract_perl_psgi_ep_mason_skeleton",
    "extract_mugen_cns_air_skeleton",
    "extract_gcov_lcov_valgrind_trace_skeleton",
    "extract_fluent_jou_qucs_skeleton",
    "extract_openbve_b3d_msts_skeleton",
    "extract_vifm_getmail_ocamlinit_skeleton",
    "extract_tptp_progress_p_skeleton",
    "extract_textx_spoofax_dsl_skeleton",
    "extract_capistrano_cap_skeleton",
    "extract_x11_session_keybind_skeleton",
    "extract_snmp_smiv2_mib_skeleton",
    "extract_metamath_mm0_mm1_skeleton",
    "extract_ocaml_eliom_ocp_skeleton",
    "extract_fortran_fypp_cuf_skeleton",
    "extract_cakephp_ctp_ruby_builder_skeleton",
    "extract_erlang_escript_stata_smcl_skeleton",
    "extract_cvc_cvc4_smt_skeleton",
    "extract_smalltalk_ston_slate_skeleton",
    "extract_groovy_gvy_bloop_skeleton",
    "extract_yap_kawa_rkts_skeleton",
    "extract_nrrd_metaimage_stata_dct_skeleton",
    "extract_tera_askama_djhtml_skeleton",
    "extract_autoconf_in_make_skeleton",
    "extract_geda_pcb_drc_lvs_skeleton",
    "extract_rscript_rpres_skeleton",
    "extract_xbel_sami_skeleton",
    "extract_cson_config_skeleton",
    "extract_js_jst_template_skeleton",
    "extract_ada_gnat_ali_adc_skeleton",
    "extract_procmail_exim4_skeleton",
    "extract_radare2_valgrind_prof_skeleton",
    "extract_checksum_manifest_skeleton",
    "extract_shotcut_mlt_project_skeleton",
    "extract_cloud_infra_cfn_drizzle_skeleton",
    "extract_cnc_eia_mpt_ncc_skeleton",
    "extract_explicit_kernel_compute_skeleton",
    "extract_netpbm_image_skeleton",
    "extract_patch_reject_skeleton",
    "extract_linker_ver_abi_skeleton",
    "extract_arm_scatter_embedded_skeleton",
    "extract_vasp_qe_electronic_skeleton",
    "extract_cron_anacron_skeleton",
    "extract_ghc_profile_hpc_skeleton",
    "extract_bio_gvf_blast_skeleton",
    "extract_ilasm_kasm_llvm_skeleton",
    "extract_toolchain_version_narinfo_skeleton",
    "extract_qbf_maxsat_aiger_skeleton",
    "extract_gis_worldfile_skeleton",
    "extract_sextractor_conv_skeleton",
    "extract_gaussian_g98_g03_skeleton",
    "extract_infra_terragrunt_paket_skeleton",
    "extract_iec_plc_skeleton",
    "extract_csound_spec_skeleton",
    "extract_nasdaq_itch_ouch_skeleton",
    "extract_mix_swiftpm_skeleton",
    "extract_perl_header_ph_skeleton",
    "extract_fortran_f18_ftn_skeleton",
    "extract_csx_vbnet_skeleton",
    "extract_racket_dat_lpy_skeleton",
    "extract_arch_asm_rv_arm64_skeleton",
    "extract_cvc5_byacc_skeleton",
    "extract_jshell_groovy_dsl_skeleton",
    "extract_pharo_squeak_skeleton",
    "extract_cnc_firmware_cfg_skeleton",
    "extract_java_tpl_thymeleaf_skeleton",
    "extract_opencl_dpcpp_kernel_skeleton",
    "extract_cminusminus_skeleton",
    "extract_cas_maxima_pluto_skeleton",
    "extract_ldap_oid_spec_skeleton",
    "extract_vfp_plsql_pll_skeleton",
    "extract_elixir_wlt_skeleton",
    "extract_raku_pl6_test_skeleton",
    "extract_puppet_epp_ops_skeleton",
    "extract_borgo_myr_chapel_skeleton",
    "extract_nimcfg_systemd_skeleton",
    "extract_contcar_turbomole_skeleton",
    "extract_vhdl_inst_template_skeleton",
    "extract_pfam_alignment_skeleton",
    "extract_gold_jflex_grammar_skeleton",
    "extract_cobol_itk_skeleton",
    "extract_aafig_mpx_changelog_skeleton",
    "extract_citation_cff_bibtex_skeleton",
    "extract_openapi_swagger_osv_skeleton",
    "extract_xyce_kicad_pads_skeleton",
    "extract_trelby_highland_sfen_skeleton",
    "extract_latex_aux_index_skeleton",
    "extract_jaxb_ktm_jav_skeleton",
    "extract_omp_acc_kokkos_raja_skeleton",
    "extract_taichi_triton_kernel_skeleton",
    "extract_kea_notmuch_cfg_skeleton",
    "extract_stylex_play_rats_skeleton",
    "extract_man_sec469_skeleton",
    "extract_rakudoc_doxy_yard_skeleton",
    "extract_flamegraph_objdump_perf_skeleton",
    "extract_htmlhelp_hhp_hhc_skeleton",
    "extract_i18n_bio_psv_skeleton",
    "extract_theme_cursor_cfg_skeleton",
    "extract_wx_eda_altium_skeleton",
    "extract_oai_marc_acronym_skeleton",
    "extract_fwf_adv_sbx_skeleton",
    "extract_plg_at_simulink_skeleton",
    "extract_noir_reach_lll_skeleton",
    "extract_ppl_probabilistic_skeleton",
    "extract_cafeobj_mozart_skeleton",
    "extract_symvers_ampl_nl_skeleton",
    "extract_fullname_alt_src_skeleton",
    "extract_mplus_limdep_sem_skeleton",
    "extract_ed_caf_boron_iol_skeleton",
    "extract_babashka_tvm_pymc_skeleton",
    "extract_id_sac_sepia_skeleton",
    "extract_aml_vv_eft_skeleton",
    "extract_alt_unix_shell_skeleton",
    "extract_wrap_latexmk_skeleton",
    "extract_cocoa5_giac_cas_skeleton",
    "extract_veusz_gnuplot_skeleton",
    "extract_wannier_vasp_electronic_skeleton",
    "extract_idf_hyperlynx_pcb_skeleton",
    "extract_arch_asm_vec_skeleton",
    "extract_libtool_autoinstall_skeleton",
    "extract_nbo_vasp_density_skeleton",
    "extract_formatter_linter_rc_skeleton",
    "extract_zephyr_asdl_skeleton",
    "extract_ahk2_kix_script_skeleton",
    "extract_man_spec_sec_skeleton",
    "extract_qchem_basis_orca_skeleton",
    "extract_gsea_phylo_bio_skeleton",
    "extract_clixml_aip_xml_skeleton",
    "extract_dwt_lbi_edml_skeleton",
    "extract_latex_glg_brf_lai_skeleton",
    "extract_chem_can_inchikey_skeleton",
    "extract_axd_legend_cnv_skeleton",
    "extract_sanitizer_supp_skeleton",
    "extract_sysv_manpage_skeleton",
    "extract_debian_aux_rc_skeleton",
    "extract_miranda_hope_ick_skeleton",
    "extract_xindy_ipset_boot_lang_skeleton",
    "extract_fltk_form_cas_skeleton",
    "extract_net_tc_routing_cloudinit_skeleton",
    "extract_clangd_re_wmi_skeleton",
    "extract_menu_res_parslet_skeleton",
    "extract_py_env_pkg_spec_skeleton",
    "extract_wm_rofi_dunst_skeleton",
    "extract_hb_sparse_medit_skeleton",
    "extract_lut_sxml_bencode_skeleton",
    "extract_tinker_hin_rsmi_skeleton",
    "extract_cdxj_mail_rsync_skeleton",
    "extract_bazel_puppet_sys_skeleton",
    "extract_unix_svc_desktop_skeleton",
    "extract_isi_ciw_vcal_skeleton",
    "extract_iscas_tek_rinex_skeleton",
    "extract_fontforge_pe_earley_skeleton",
    "extract_knuth_cweb_skeleton",
    "extract_cubical_hott_skeleton",
    "extract_kbuild_plist_quilt_skeleton",
    "extract_amber_namd_md_skeleton",
    "extract_crystal_xrd_shelx_skeleton",
    "extract_asic_sta_magic_skeleton",
    "extract_seismo_iris_resp_skeleton",
    "extract_hspice_meas_tbl_skeleton",
    "extract_doku_trac_weave_skeleton",
    "extract_jtl_f4m_abidiff_skeleton",
    "extract_yocto_wic_groff_skeleton",
    "extract_octo_retro_asm_skeleton",
    "extract_bio_fofn_pileup_skeleton",
    "extract_luametatex_glyph_mus_skeleton",
    "extract_emacs_data_ghostty_skeleton",
    "extract_zope_dtml_thyme_skeleton",
    "extract_storm_cafeobj_formal_skeleton",
    "extract_cfx_nastran_cfd_skeleton",
    "extract_compiler_ir_text_skeleton",
    "extract_ahdl_netplan_bake_skeleton",
    "extract_debian_init_logcheck_skeleton",
    "extract_coverage_test_report_skeleton",
    "extract_sqlfluff_asdf_cfg_skeleton",
    "extract_comppascal_mod2_clu_skeleton",
    "extract_ibm_s370_ispf_skeleton",
    "extract_term_mux_shell_cfg_skeleton",
    "extract_nbo_archive_pyscf_skeleton",
    "extract_golf_esolang_array_skeleton",
    "extract_cicd_pipeline_tool_skeleton",
    "extract_nzb_synctex_policy_skeleton",
    "extract_rhythm_chart_step_skeleton",
    "extract_finance_xhb_peppol_skeleton",
    "extract_linux_autofs_boot_skeleton",
    "extract_dns_route_daemon_skeleton",
    "extract_soap_physics_input_skeleton",
    "extract_ldjson_struct_log_skeleton",
    "extract_eda_erc_spice3_skeleton",
    "extract_js_bundler_linter_cfg_skeleton",
    "extract_mol_elec_sim_deck_skeleton",
    "extract_lsys_packrat_tracker_skeleton",
    "extract_kde_konsole_kate_skeleton",
    "extract_dotnet_wpr_config_skeleton",
    "extract_sublime_sbnf_b4_skeleton",
    "extract_cito_coreimage_skeleton",
    "extract_linter_ignore_policy_skeleton",
    "extract_proof_proj_elpi_skeleton",
    "extract_fp_repl_fmt_cfg_skeleton",
    "extract_prolog_dialect_skeleton",
    "extract_tool_ignore_shell_policy_skeleton",
    "extract_nek_cfd_dft_deck_skeleton",
    "extract_graph_semantic_db_skeleton",
    "extract_privacy_edge_proxy_skeleton",
    "extract_ci_merge_quality_skeleton",
    "extract_astro_sci_plot_skeleton",
    "extract_tiling_wm_proto_skeleton",
    "extract_zephyr_arm_scatter_skeleton",
    "extract_shell_editor_login_rc_skeleton",
    "extract_hpc_modulefile_pkg_skeleton",
    "extract_please_podman_pure_skeleton",
    "extract_pdl_muse_scroll_tex_skeleton",
    "extract_slam_pose_graph_skeleton",
    "extract_kaldi_thrax_darknet_skeleton",
    "extract_infra_audit_openocd_skeleton",
    "extract_compiler_ir_lambda_essl_skeleton",
    "extract_zenscript_xbase_qef_skeleton",
    "extract_pedagogical_isa_asm_skeleton",
    "extract_funge_subleq_int_skeleton",
    "extract_ccda_eastadl_mxsd_skeleton",
    "extract_dagman_task_runner_skeleton",
    "extract_carto_ysld_proj4_skeleton",
    "extract_bio_phred_sequin_skeleton",
    "extract_supply_chain_swid_skeleton",
    "extract_systemd_repart_rpc_skeleton",
    "extract_hls_dahlia_kicadfp_skeleton",
    "extract_scene_ascii_art_skeleton",
    "extract_vql_forensics_query_skeleton",
    "extract_idtech_decl_adventure_skeleton",
    "extract_jbeam_sim_flight_skeleton",
    "extract_craft_knit_pattern_skeleton",
    "extract_puzzle_board_notation_skeleton",
    "extract_alan_if_skeleton",
    "extract_marc_uslm_legal_skeleton",
    "extract_mmana_oslo_optics_skeleton",
    "extract_ptp_dbus_appliance_skeleton",
    "extract_workspace_linter_rc_skeleton",
    "extract_canvas_wiki_archive_skeleton",
    "extract_cc65_linker_retro_skeleton",
    "extract_geojsonl_spatial_skeleton",
    "extract_cdisc_odm_proto2_skeleton",
    "extract_esac_chord_music_skeleton",
    "extract_cubit_aprepro_smarts_skeleton",
    "extract_opensim_charmm_bio_skeleton",
    "extract_monorepo_workspace_cfg_skeleton",
    "extract_lammps_dump_dosage_skeleton",
    "extract_legacy_task_brew_spec_skeleton",
    "extract_denizen_mythic_wtf_skeleton",
    "extract_step_ap_cadquery_skeleton",
    "extract_spice_lsk_bsx_skeleton",
    "extract_xrechnung_hl7v2_mt942_skeleton",
    "extract_mitre_capec_tuf_skeleton",
    "extract_nuke_vfx_nle_skeleton",
    "extract_ensight_pvti_vtkjs_skeleton",
    "extract_textx_parser_comb_skeleton",
    "extract_xcix_xcassets_snap_skeleton",
    "extract_neuron_hoc_neuroml_skeleton",
    "extract_nmodl_wfdb_biosignal_skeleton",
    "extract_sil_flextext_lift_sfm_skeleton",
    "extract_flight_aero_sim_skeleton",
    "extract_seismo_climate_model_skeleton",
    "extract_optics_openrpc_hol_skeleton",
    "extract_sygus_smtlib_xcsp3_skeleton",
    "extract_systemrdl_cheby_xnf_skeleton",
    "extract_nuclear_phits_apbs_skeleton",
    "extract_bioc_pubtator_clinical_skeleton",
    "extract_gnss_bia_irr_maec_skeleton",
    "extract_qps_osol_gretl_opt_skeleton",
    "extract_ms2_qtaim_vasp_chg_skeleton",
    "extract_gib_sudoku_puzzle_skeleton",
    "extract_xer_dwarf_din_cnc_skeleton",
    "extract_show_knx_esf_gen_skeleton",
    "extract_pulsar_tim_toa_eph_skeleton",
    "extract_reservoir_grdecl_hydro_skeleton",
    "extract_pcsx2_pnach_watch_skeleton",
    "extract_visualsfm_nvm_colmap_skeleton",
    "extract_stardict_ifo_awp_met_skeleton",
    "extract_nqp_raku_ir_skeleton",
    "extract_energyplus_hbjson_wea_skeleton",
    "extract_seismo_isf_gse2_skeleton",
    "extract_nastran_vlg_nvvm_skeleton",
    "extract_cartocss_pica_accurip_skeleton",
    "extract_wai_wasi_spec_skeleton",
    "extract_perl_typemap_darcs_skeleton",
    "extract_picard_interval_fai_skeleton",
    "extract_nrrd_nhdr_hecras_skeleton",
    "extract_swift_mt103_eleventy_skeleton",
    "extract_beam_caramel_hamler_skeleton",
    "extract_blastxml_bnx_pdbml_skeleton",
    "extract_pvtr_crx_mdl_sd_skeleton",
    "extract_polyglot_linter_rc_skeleton",
    "extract_forth83_parrot_projectile_skeleton",
    "extract_cityjson_railml_3d_skeleton",
    "extract_gaussian_gjc_cjson_skeleton",
    "extract_genpept_mzidentml_bio_skeleton",
    "extract_praat_penman_pfsx_skeleton",
    "extract_veripb_uppaal_zshenv_skeleton",
    "extract_lustre_sync_dataflow_skeleton",
    "extract_interlis_sosi_geo_skeleton",
    "extract_speech_rttm_align_skeleton",
    "extract_apertium_umr_ling_skeleton",
    "extract_bmethod_hsail_ir_skeleton",
    "extract_nmr_cyana_bruker_skeleton",
    "extract_witsml_gslib_geo_skeleton",
    "extract_mpc_ades_astro_skeleton",
    "extract_gnss_cdo_xrd_skeleton",
    "extract_cli_sci_tool_rc_skeleton",
    "extract_impute_beagle_geno_skeleton",
    "extract_sally_mcmt_formal_skeleton",
    "extract_conll12_ccg_nlp_skeleton",
    "extract_debian_renv_rc_skeleton",
    "extract_metricsql_vax_asm_skeleton",
    "extract_ccls_ctags_dev_rc_skeleton",
    "extract_gbf_emblxml_bio_skeleton",
    "extract_nek5000_pvtm_cfd_skeleton",
    "extract_citifile_bap_rf_ir_skeleton",
    "extract_vowpal_conll_ml_skeleton",
    "extract_freesurfer_afni_neuro_skeleton",
    "extract_aas_mrt_xspec_astro_skeleton",
    "extract_ignore_ver_pin_rc_skeleton",
    "extract_metagenomics_tax_formal_skeleton",
    "extract_cscope_rubocop_dev_skeleton",
    "extract_whitepaper_skeleton",
    "extract_call_edges",
    "assign_relative_tiers",
    "score_task_relevance",
    "compress_skeleton",
    "render_skeleton",
    "collapse_elided_gap_runs",
    "hydrate_spans",
    "main",
]

SUPPORTED_SKELETON_SUFFIXES: frozenset[str] = frozenset(
    {
        # Tier 1-4 (Original 9 languages)
        ".py", ".md", ".markdown", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".sql",
        ".h", ".hpp", ".cpp", ".cc", ".c", ".cxx", ".hxx", ".hh", ".inl", ".c++", ".cu", ".cuh",
        ".go", ".zig",
        # Tier 5 (Prism v5 — 10 new universal OSS languages = 19 total!)
        ".java", ".cs", ".kt", ".kts", ".swift",
        ".php", ".rb", ".rake", ".gemspec",
        ".sh", ".bash", ".zsh",
        ".f", ".for", ".f77", ".f90", ".f95", ".f03", ".f08",
        ".m",
        ".pl", ".pm", ".t",
        # Tier 6-7 (Prism v5.1-v5.2 — 8 new universal OSS languages = 27 total!)
        ".scala", ".sc", ".dart", ".lua", ".ex", ".exs", ".jl", ".r",
        ".hs", ".ml", ".mli",
        # Tier 8-25 (Whitepaper..Standard ML = 111 universal OSS languages!)
        ".tex", ".latex", ".bib", ".wp",
        ".erl", ".hrl", ".clj", ".cljc", ".cljs",
        ".sol", ".sv", ".svh", ".v", ".nim", ".nims",
        ".lisp", ".scm", ".ss", ".el", ".rkt",
        ".groovy", ".gradle", ".fs", ".fsi",
        ".vhd", ".vhdl", ".cr", ".adb", ".ads", ".gleam",
        ".d", ".odin", ".wgsl", ".glsl", ".comp", ".vert", ".frag", ".nix", ".tf", ".hcl",
        ".proto", ".ps1", ".psm1", ".lean", ".cmake",
        ".graphql", ".gql", ".typ", ".vy", ".move", ".cairo",
        ".awk", ".tcl", ".mk", ".svelte", ".vue", ".pas", ".pp",
        ".css", ".scss", ".elm", ".vala", ".wat", ".mm",
        ".rego", ".cue", ".fbs", ".thrift", ".purs",
        ".ll", ".capnp", ".tla", ".bzl", ".star", ".jsonnet", ".libsonnet",
        ".idr", ".agda", ".dhall", ".hx", ".s", ".asm",
        ".dfy", ".kk", ".bicep", ".dockerfile", ".meson",
        ".g4", ".scad", ".just", ".mlir", ".td",
        ".y", ".yy", ".l", ".raku", ".rakumod", ".cob", ".cbl", ".cpy", ".st", ".fth", ".4th",
        ".wit", ".hlsl", ".hlsli", ".webidl", ".idl", ".pony", ".pro", ".prolog", ".thy",
        ".gd", ".qml", ".res", ".resi", ".fst", ".fsti", ".p4",
        ".mojo", ".chpl", ".mo", ".nu", ".sml", ".sig",
        ".als", ".pml", ".fish", ".nut", ".cl",
        ".metal", ".janet", ".wren", ".as", ".factor",
        ".wl", ".wls", ".feature", ".bqn", ".red", ".reds", ".dot", ".gv",
        ".ua", ".ijs", ".pike", ".pmod", ".e", ".io",
        ".fnl", ".bsv", ".bal", ".qs", ".hy",
        ".coffee", ".moon", ".xq", ".xqy", ".xquery", ".xqm", ".xql", ".dats", ".sats", ".ceylon",
        ".slang", ".ncl", ".smithy", ".flix", ".astro",
        ".ls", ".gr", ".gp", ".gnuplot", ".rex", ".rexx", ".d2",
        ".puml", ".plantuml", ".shader", ".cginc", ".compute", ".lgt", ".logtalk", ".icl", ".dcl", ".imba",
        ".ahk", ".clar", ".abap", ".ptx", ".xsl", ".xslt",
        ".less", ".pde", ".gml", ".ink", ".tact",
        ".bb", ".bbclass", ".asn", ".asn1", ".styl", ".pug", ".jade", ".twig", ".njk",
        ".qasm", ".dl", ".mzn", ".dzn", ".osl", ".ld", ".lds",
        ".hbs", ".mustache", ".haml", ".liquid", ".ejs", ".j2", ".jinja", ".jinja2",
        ".erb", ".spec", ".kdl", ".mlw", ".mmd",
        ".spvasm", ".vpr", ".ob2", ".obn", ".dylan", ".lobster",
        ".pyx", ".pxd", ".pxi", ".circom", ".stan", ".dsp", ".yang",
        ".nr", ".scd", ".gdshader", ".nsi", ".nsh", ".jq",
        ".m4", ".ac", ".peg", ".pegjs", ".peggy", ".avdl", ".cddl", ".iss",
        ".rst", ".adoc", ".asciidoc", ".bat", ".cmd", ".yul", ".smt2",
        ".org", ".sw", ".usf", ".ush", ".sdc", ".xdc", ".ron",
        ".vbs", ".au3", ".leo", ".huff", ".ebnf", ".abnf",
        ".re", ".rei", ".gcode", ".ngc", ".sed", ".texi", ".bc",
        ".ispc", ".fut", ".vcl", ".gn", ".gni", ".bpl",
        ".cdc", ".rpy", ".pddl", ".bt", ".sail",
        ".applescript", ".fir", ".smv", ".stap", ".stp", ".lp",
        ".sas", ".ado", ".ps", ".ninja", ".pov",
        ".sp", ".cir", ".te", ".asl", ".cf", ".man", ".roff",
        ".sls", ".kicad_sch", ".kicad_pcb", ".xcconfig", ".zon", ".mch", ".ref", ".imp",
        ".rq", ".sparql", ".ttl", ".cypher", ".cql", ".prql", ".service", ".timer", ".socket",
        ".vim", ".prisma", ".pkl", ".am", ".usda",
        ".po", ".pot", ".ftl", ".ini", ".cfg", ".plist", ".pbxproj", ".nginx",
        ".desktop", ".reg", ".bazel", ".hxml", ".csproj", ".props", ".targets",
        ".svg", ".patch", ".diff", ".sln", ".csh", ".tcsh", ".ksh", ".pri", ".qmake",
        ".podspec", ".vtt", ".srt", ".pod", ".sty", ".cls", ".tptp", ".ax",
        ".lef", ".def", ".sdf", ".haproxy", ".caddy", ".razor", ".cshtml", ".xliff", ".avsc",
        ".owl", ".rdf", ".n3", ".ass", ".tmux", ".nuspec",
        ".tfvars", ".strings", ".vcxproj", ".fsproj", ".vbproj", ".iuml", ".yacc", ".lex", ".bnf",
        ".vm", ".vtl", ".lib", ".upf", ".dtx", ".ins", ".jsp",
        ".xaml", ".axaml", ".textproto", ".prototxt", ".rl", ".fea", ".vb", ".bas",
        ".q", ".k", ".apl", ".dyalog", ".jcl", ".rpgle", ".rpg", ".qss",
        ".conf", ".htaccess", ".editorconfig", ".resx", ".xib", ".storyboard", ".ucf", ".qsf", ".lpf",
        ".aspx", ".asp", ".gsp", ".slim", ".inf", ".sfd", ".bdf",
        ".kicad_mod", ".kicad_sym", ".gbr", ".drl", ".vcd", ".arb", ".prg", ".ch",
        ".properties", ".bp", ".ebuild", ".obj", ".mtl", ".nasm",
        ".gitignore", ".gitattributes", ".dockerignore", ".vba", ".frm", ".ctl",
        ".dae", ".wrl", ".x3d", ".ics", ".vcf", ".ldif", ".psd1",
        ".xlf", ".tmx", ".latte", ".rhtml", ".ply", ".stl", ".m3u", ".m3u8", ".pls", ".cnf",
        ".xsd", ".dtd", ".rng", ".mib", ".cedar", ".wxs", ".wxi", ".nomad",
        ".fx", ".cg", ".wsdl", ".wadl", ".gdb", ".lldb", ".ohm", ".raml", ".apib",
        ".pom", ".ivy", ".ant", ".g", ".g3", ".lemon", ".mediawiki", ".wiki", ".textile",
        ".clang-format", ".clang-tidy", ".flake8", ".pylintrc", ".vh", ".do",
        ".dsc", ".sbt", ".nc", ".tap", ".npmrc", ".yarnrc", ".mailmap",
        ".mojom", ".fidl", ".aidl", ".modulemap", ".apinotes",
        ".jj", ".jjt", ".jflex", ".cup", ".gyp", ".gypi", ".qbs",
        ".edn", ".hocon", ".neon",
        ".mak", ".entitlements", ".xcent", ".wast", ".midl", ".odl",
        ".eslintrc", ".prettierrc", ".babelrc", ".coveragerc",
        ".sch", ".brd", ".pcf", ".wcfg", ".spef", ".glyphs", ".r2",
        ".cabal", ".ly", ".ily", ".rbs", ".rbi", ".nft", ".pf", ".heex", ".eex", ".leex",
        ".tsp", ".cadl", ".tscn", ".tres", ".rtlil", ".blif", ".bench", ".rc", ".manifest",
        ".mll", ".mly", ".flex", ".bison",
        ".asd", ".gpr", ".gff", ".gff3", ".gtf", ".pgn", ".sgf", ".qmd", ".rmd",
        ".rules", ".vimrc", ".bashrc", ".zshrc", ".gitconfig",
        ".pdb", ".cif", ".veryl", ".spade", ".kcl", ".surql", ".esdl", ".edgeql",
        ".ak", ".ha", ".c3", ".c3i", ".dpr", ".lpr", ".dfm", ".lfm",
        ".sld", ".mlb", ".xsh", ".elv", ".xcstrings",
        ".bond", ".bebop", ".il", ".aj", ".xtend",
        ".cel", ".polar", ".mcfunction", ".yarn", ".twee",
        ".lfe", ".u", ".roc", ".mint", ".lhs", ".hsc", ".chs",
        ".di", ".nimble", ".mxml", ".vapi",
        ".ixx", ".cppm", ".hack", ".hhi",
        ".mligo", ".jsligo", ".tz", ".teal",
        ".nelua", ".terra", ".carp",
        ".malloy", ".hql", ".plsql",
        ".pyi", ".mts", ".cts", ".hip", ".sycl",
        ".why", ".boogie", ".smt", ".gms", ".ampl", ".zpl",
        ".firrtl", ".edif", ".aag",
        ".gap", ".sage", ".wxm", ".mac",
        ".curry", ".mercury", ".clingo",
        ".step", ".iges", ".igs", ".dxf",
        ".fasta", ".bed", ".xyz", ".mol",
        ".pcss", ".postcss", ".ecr", ".uproject", ".uplugin",
        ".abc", ".mei", ".musicxml",
        ".pact", ".ride", ".fe", ".scilla", ".tolk",
        ".gltf", ".off", ".kicad_pro",
        ".jags", ".bugs", ".mata", ".codon", ".coco",
        ".nq", ".trig", ".xproc", ".xpl", ".ion",
        ".kml", ".gpx", ".geojson", ".topojson",
        ".re2c", ".sexp", ".skylark",
        ".troff", ".1", ".3", ".5",
        ".mount", ".target", ".gdbinit", ".lldbinit",
        ".mumps", ".pli", ".jai", ".flx", ".eff",
        ".rnc", ".sentinel", ".hcl2", ".pkr",
        ".slurm", ".sbatch", ".pbs", ".condor",
        ".spi", ".scs", ".ngspice", ".bvh", ".vrml",
        ".sam", ".fastq", ".fq", ".jsonl", ".ndjson", ".tfstate",
        ".ssa", ".xspf", ".ical", ".wixproj", ".vcproj", ".sps", ".dc", ".joy",
        ".smk", ".snakemake", ".wdl", ".cwl", ".opam", ".rockspec",
        ".asy", ".mp", ".mdp", ".itp", ".gro", ".nex", ".nwk",
        ".csl", ".glade", ".ged", ".opml",
        ".bst", ".ris", ".enw", ".exp", ".wsf", ".hta",
        ".fxh", ".mdl", ".texinfo", ".rdoc", ".creole", ".bbcode",
        ".dpk", ".fmx", ".4gl", ".hlasm", ".clle",
        ".wig", ".bedgraph", ".maf", ".phy", ".rss", ".atom",
        ".pdc", ".ibs", ".cpf", ".dsn", ".ses",
        ".wkt", ".prj", ".qgs", ".osm", ".cho", ".chopro", ".crd", ".fen", ".kif",
        ".urdf", ".xacro", ".mjcf", ".launch", ".world", ".slint",
        ".pest", ".lark", ".csd", ".orc", ".sco", ".ck", ".sfz", ".ipdl", ".xdr",
        ".fc", ".func", ".zok", ".aum", ".aui", ".vale", ".carbon",
        ".al", ".apex", ".trigger", ".sci", ".sce", ".scl", ".awl", ".pou",
        ".tikz", ".pgf", ".pikchr", ".marko", ".riot",
        ".gjf", ".nw", ".cml", ".mmcif", ".inp",
        ".gtl", ".gbl", ".gts", ".gbs", ".lbr", ".xln",
        ".sto", ".stockholm", ".aln", ".clustal", ".narrowpeak",
        ".gotmpl", ".smarty", ".blade", ".sass", ".stylus",
        ".ttml", ".dfxp", ".lrc", ".vcard", ".eml",
        ".unity", ".prefab", ".godot", ".uss",
        ".rgen", ".rmiss", ".rchit", ".rahit", ".tesc", ".tese", ".geom",
        ".pc", ".stringsdict", ".appxmanifest", ".dlg",
        ".hs-boot", ".mir", ".chisel", ".spinal",
        ".json5", ".jsonc", ".hjson", ".jsonld",
        ".control", ".changes",
        ".ihex", ".s19", ".map",
        ".fa", ".faa", ".fna", ".mol2", ".smi", ".smiles",
        ".pd", ".maxpat", ".rib",
        ".graphqls", ".mdx", ".mermaid", ".wsd",
        ".luau", ".yue", ".tl",
        ".blp", ".fxml", ".jrxml", ".ui", ".qrc",
        ".nf", ".msg", ".srv", ".action", ".srdf",
        ".vdf", ".vmt", ".vmf", ".qc", ".smd",
        ".promql", ".logql", ".kql", ".flux", ".soql", ".sosl",
        ".reb", ".rebol", ".dm", ".dme", ".gs", ".golo",
        ".admx", ".adml", ".network", ".netdev", ".link", ".slice", ".path",
        ".gb", ".gbk", ".embl", ".msf", ".pir",
        ".zone", ".rpz", ".squid", ".htpasswd",
        ".fountain", ".fdx", ".smil", ".sbv", ".ny", ".tidal",
        ".cj", ".mod", ".ada", ".self",
        ".phtml", ".jspx", ".vbhtml", ".eta",
        ".ddl", ".dml", ".pks", ".pkb", ".trg", ".vw", ".prc", ".fnc", ".n1ql", ".cyp",
        ".coe", ".mif", ".mem", ".srec", ".saif", ".qpf", ".ccf",
        ".3mf", ".amf", ".hpgl", ".plt", ".csg", ".openscad", ".brep",
        ".page", ".component", ".cmp", ".evt", ".intf", ".app",
        ".ash", ".dash", ".oil", ".ysh", ".earthfile", ".buck", ".mill",
        ".mxl", ".tab", ".ptb", ".tg", ".strudel", ".faust",
        ".mbox", ".mime", ".mdoc", ".me", ".ms", ".2", ".7", ".8",
        ".mcmeta", ".tw", ".ks", ".celtx", ".nfo", ".ase",
        ".vasp", ".poscar", ".incar", ".kpoints", ".orca", ".gamess", ".qchem", ".prm",
        ".hidl", ".xpcom", ".casbin", ".oscal", ".polkit", ".rev", ".la",
        ".shadergraph", ".hlslinc", ".mat", ".anim", ".asset", ".meta",
        ".forth", ".lsp", ".gst", ".objc", ".eiffel",
        ".apkbuild", ".pkgbuild", ".pkgproj", ".containerfile", ".jenkinsfile", ".justfile", ".vagrantfile", ".packer",
        ".masm", ".gas", ".yasm", ".arm", ".riscv", ".inc",
        ".spl", ".yq", ".directory", ".menu", ".net", ".ent",
        ".bom", ".cpl", ".pos", ".ncd", ".gerber", ".gto", ".gbo", ".gko", ".gm1",
        ".newick", ".nexus", ".tre", ".tree", ".broadpeak", ".sth", ".genbank", ".nbib", ".medline", ".endnote",
        ".p6", ".pm6", ".ru", ".tk", ".itcl", ".expect", ".ltx", ".fsx", ".lidr", ".fzn",
        ".dts", ".dtsi", ".dtso", ".its",
        ".kconfig", ".defconfig", ".bbappend", ".scc",
        ".vtk", ".vtu", ".vtp", ".vti", ".vtr", ".vts", ".pvd", ".xdmf", ".xmf", ".geo", ".msh",
        ".va", ".vams", ".ckt",
        ".cil", ".if", ".policy", ".pkla", ".vtc", ".ferm",
        ".gfa", ".gfa2", ".paf", ".gvcf", ".bedpe", ".xvg", ".ndx",
        ".pig", ".aql", ".gremlin", ".shacl", ".shex", ".nt", ".rdfs",
        ".mesh", ".task", ".rint", ".rcall",
        ".sct", ".icf", ".lkr", ".s28", ".s37", ".ihx", ".hex",
        ".mscx", ".epd", ".ki2", ".mf", ".mom",
        ".zeek", ".bro", ".bird", ".frr", ".ipf", ".unbound", ".acl",
        ".tle", ".sp3", ".vot", ".ssc", ".stc", ".las",
        ".sqf", ".pwn", ".zsc", ".acs", ".decorate", ".lsl", ".wml",
        ".graphml", ".gexf", ".pajek", ".tgf", ".ncol", ".sif",
        ".pvs", ".acl2", ".mizar", ".miz", ".lf", ".twelf", ".hal",
        ".grc", ".s1p", ".s2p", ".s4p", ".snp", ".nec", ".ez", ".sub",
        ".rpp", ".ardour", ".mmp", ".kbm", ".pat",
        ".mapcss", ".osc", ".nmea", ".igc", ".proj",
        ".z80", ".6502", ".68k", ".s65", ".a65", ".ca65", ".rgbds", ".dasm", ".fasm", ".qb",
        ".docbook", ".dbk", ".tei", ".jats", ".nxml", ".fb2",
        ".top", ".lmp", ".lammps", ".pw", ".zmat", ".car", ".mdf", ".amber", ".charmm", ".namd",
        ".glif", ".ufo", ".afm", ".vpl",
        ".gtkw", ".flist", ".bluespec", ".jam", ".slackbuild",
        ".tmpl", ".sss", ".avro",
        ".j", ".b", ".bf",
        ".sbml", ".cellml", ".sedml", ".obo", ".gaf", ".mzml", ".cdxml",
        ".pbrt", ".rad", ".mi", ".usd",
        ".ibis", ".spf", ".ragel", ".cartfile",
        ".ovpn", ".wg", ".ipsec", ".hosts", ".resolv", ".fstab",
        ".apparmor", ".aa", ".sudoers", ".crontab", ".logrotate", ".rsyslog", ".audit",
        ".prism", ".maude", ".uppaal", ".xta", ".promela", ".nusmv", ".casl", ".zed",
        ".clif", ".qbe", ".sil", ".hir", ".tir", ".bir", ".gimple", ".rtl",
        ".arff", ".pcd", ".pts", ".grd", ".hdr", ".ewkt", ".libsvm",
        ".clp", ".jess", ".icn", ".icon", ".sno", ".snobol", ".sim", ".simula", ".alg", ".pl1",
        ".dj", ".djot", ".markdoc", ".tid", ".t2t", ".krn", ".mml",
        ".beancount", ".ledger", ".hledger", ".journal", ".hl7", ".x12", ".edi", ".ofx", ".qif", ".xbrl",
        ".baml", ".prompty", ".prompt", ".lmql", ".pbtxt",
        ".hurl", ".bru", ".http", ".rest", ".robot", ".jmx", ".gherkin", ".story",
        ".caddyfile", ".sieve", ".dovecot", ".exim", ".postfix", ".dhcpd", ".named", ".tinydns",
        ".sk", ".snbt", ".agr", ".xmgr", ".cnc", ".mpf", ".apt",
        ".bazelrc", ".buckconfig", ".dune", ".brewfile", ".work", ".esy", ".pants", ".stack",
        ".spice", ".edf", ".pla", ".qdimacs", ".wcnf", ".mps", ".opb",
        ".bpmn", ".dmn", ".cmmn", ".uml", ".xmi", ".ecore", ".genmodel", ".emf", ".fo",
        ".cdl", ".rinex", ".rnx", ".ionex", ".antex", ".sinex", ".snx", ".votable",
        ".bend", ".hvm", ".koka", ".unison", ".austral", ".grain", ".fennel", ".coconut", ".\U0001f525",
        ".sby", ".cst", ".fdc", ".viper", ".dafny",
        ".jdx", ".jcamp", ".pdbqt", ".psf", ".fchk", ".molden", ".wfn", ".wfx", ".cube",
        ".eclass", ".automount", ".swap", ".nspawn", ".preset", ".tmpfiles", ".sysusers", ".udev", ".flatpakref",
        ".sm", ".bms", ".bme", ".bml", ".osu", ".chart", ".tun", ".pae",
        ".m3", ".i3", ".ig", ".mg", ".sd7", ".s7i", ".lagda", ".txr", ".shen", ".lil", ".r3", ".bel", ".lid", ".hats",
        ".yar", ".yara", ".snort", ".suricata", ".oval", ".xccdf", ".iptables",
        ".hmm", ".meme", ".jaspar", ".pfm", ".pwm", ".phylip", ".axt", ".chain",
        ".mss", ".vrt", ".qlr", ".mapfile", ".nas", ".fem", ".dyn", ".unv",
        ".mtlx", ".sl", ".fgd", ".asf", ".amc",
        ".i7x", ".ni", ".t3m", ".tjs", ".dds", ".dspf", ".prtf", ".clist",
        ".arxml", ".a2l", ".kcd", ".ldf", ".eds", ".xdd", ".esi", ".gsd", ".gsdml", ".odx", ".dcm",
        ".ttx", ".designspace", ".ppd", ".cmap", ".enc", ".pfa",
        ".ttcn", ".ttcn3", ".yin", ".sdl", ".msc", ".sipp", ".radius",
        ".ecsv", ".ipac", ".ds9", ".wcs", ".tls", ".tpc", ".fk", ".ik", ".mtx", ".phyloxml", ".nxs",
        ".vmat", ".vmdl", ".dmx", ".gsc", ".csc", ".acf", ".submit", ".dag", ".lsf", ".dvc", ".bpipe",
        ".ipxe", ".pxe", ".grub", ".syslinux", ".preseed", ".autoyast", ".bu", ".fcc", ".rsc", ".junos", ".vyos", ".slapd", ".sysctl",
        ".ne", ".nearley", ".treetop", ".happy", ".alex", ".sexpr", ".ttir",
        ".mgf", ".msp", ".pqr", ".prmtop", ".frcmod", ".rtf", ".rxn", ".gbff", ".ffn", ".ped", ".bim", ".fam",
        ".blackbird", ".jaqal", ".xir", ".mcnp", ".serpent", ".tec", ".neu", ".mae",
        ".hba", ".bind", ".shorewall", ".eos", ".nxos", ".modprobe", ".plb",
        ".zs", ".zscript", ".psc", ".uc", ".uci", ".mapinfo", ".sndinfo", ".animdefs", ".modeldef", ".deh", ".bex", ".rvmat", ".bikb", ".rbxmx", ".rbxlx",
        ".rdl", ".sysrdl", ".ipxact", ".spirit", ".xci", ".bd", ".mag", ".ocn", ".ils", ".evcd",
        ".l5x", ".l5k", ".fbt", ".fboot", ".gvl", ".dut", ".plcopen", ".stx", ".dcf", ".knxprod", ".twincat",
        ".nam", ".dis", ".sfr", ".wel", ".rch", ".upw", ".tcf", ".tgc", ".tbc", ".swmm", ".ga", ".gxformat2", ".sge", ".bsub", ".qsub", ".jdl", ".rsl",
        ".bpftrace", ".schema", ".pam", ".krb5", ".kdc", ".nftables", ".pfconf", ".ip6tables", ".ebtables", ".seccomp", ".fw", ".pib",
        ".smali", ".jasmin", ".msil", ".chirrtl", ".gir", ".pil", ".witx",
        ".gdml", ".xtce", ".ccsds", ".oem", ".opm", ".omm", ".cdm", ".apdl", ".ans", ".cdb", ".abq", ".sigmf-meta",
        ".dita", ".ditamap", ".sdoc", ".mets", ".mods", ".omdoc", ".fodt", ".fods", ".fodp", ".fodg", ".tbx",
        ".ifc", ".poly", ".eagle", ".bzlmod", ".p4i",
        ".chai", ".ahk2", ".lpc", ".eql", ".ppl", ".esql", ".sqlrpgle", ".nat", ".nsp", ".nsn", ".rtn",
        ".srcinfo", ".pkginfo", ".mtree", ".postinst", ".prerm", ".triggers", ".buildinfo", ".vmx", ".ovf", ".vbox", ".kickstart", ".mock", ".rpmlintrc", ".xbps",
        ".chordpro", ".sng", ".bww", ".vital", ".vcv", ".lv2", ".lmms", ".xrns", ".amxd",
        ".edifact", ".fix", ".mt940", ".camt", ".pain", ".qfx", ".qbo", ".iif", ".gnucash", ".kmymoney", ".blueprint",
        ".atx", ".tro", ".clk", ".erp", ".bias", ".orb", ".bsb", ".kap", ".s57", ".exo", ".cgns", ".med",
        ".bi", ".gawk", ".mawk", ".wsn", ".btm", ".arexx", ".gpad", ".gpi", ".xgmml", ".gdf", ".cytoscape",
        ".idxml", ".featurexml", ".consensusxml", ".trafoxml", ".pepxml", ".protxml", ".mzxml", ".qcml", ".imzml", ".biopax", ".nhx", ".omex",
        ".hoa", ".ltl", ".ba", ".fof", ".aut", ".stil", ".wgl", ".isc", ".kiss", ".kiss2", ".spf2",
        ".m68k", ".mips", ".avr", ".pic", ".sparc", ".ppc", ".thumb", ".8051", ".tasm", ".x86", ".mot",
        ".muttrc", ".screenrc", ".nanorc", ".inputrc", ".gvimrc", ".xinitrc", ".xresources", ".xdefaults", ".mailcap", ".crypttab", ".anacrontab",
        ".schematron", ".mathml", ".tcx", ".gmsh", ".collada",
        ".templ", ".mako", ".cheetah", ".chameleon", ".pt", ".tal", ".nunjucks", ".handlebars", ".ascx", ".ashx", ".asmx", ".etlua", ".slime", ".imba2", ".htmx",
        ".souffle", ".datalog", ".jsonata", ".jmespath", ".feel", ".chr",
        ".xcscheme", ".xcworkspacedata",
        ".rviz", ".gazebo", ".vsh", ".fsh", ".gsh",
        ".qcin", ".dal", ".molcas", ".qe", ".cp2k", ".potcar",
        ".lkml", ".lookml", ".dbml", ".tsql", ".pgsql", ".mysql", ".dql",
        ".hlo", ".mhlo", ".stablehlo", ".tosa", ".linalg", ".amdgcn", ".nvptx", ".gcn", ".dxil", ".tblgen", ".llir",
        ".asmdef", ".asmref", ".gdextension", ".raytrace", ".rsp", ".scene",
        ".a3m", ".a2m", ".hhr", ".hhm", ".pssm", ".clustalw", ".selex", ".swiss", ".uniprot", ".ena",
        ".appdata", ".metainfo", ".flatpakrepo", ".snapcraft", ".scope", ".dnssd", ".lin", ".wld", ".tfw", ".lyrx",
        ".dbc", ".param", ".parm", ".waypoints", ".px4", ".rosinstall", ".repos", ".mavlink", ".blf",
        ".tofu", ".tftest", ".vault", ".consul", ".helmfile", ".kustomize", ".tiltfile", ".skaffold", ".werf", ".dagger",
        ".conllu", ".conll", ".conllx", ".textgrid", ".eaf", ".cha", ".ann", ".usfm", ".usx", ".osis", ".folia", ".naf",
        ".nef", ".bmrb", ".tbl", ".mr", ".xye", ".gsa", ".dx", ".sparky",
        ".ipkg", ".merlin", ".drat", ".lrat", ".grat", ".glob", ".coq", ".isabelle",
        ".spdx", ".sarif", ".cdx", ".cyclonedx", ".vex", ".csaf", ".slsa", ".intoto", ".falco", ".semgrep", ".gitleaks",
        ".bsdl", ".svf", ".ami", ".s3p", ".touchstone", ".citi", ".mdif", ".mcs",
        ".pac", ".wpad", ".usercss", ".abp", ".ublock", ".adblock", ".har", ".warc", ".mhtml", ".mht", ".vcs",
        ".node", ".ele", ".face", ".edge", ".neigh", ".smf", ".ply2", ".tri", ".tet", ".eps",
        ".gift", ".aiken", ".qti", ".tiddly", ".mw", ".groff", ".nroff",
        ".sigma", ".osquery", ".ndb", ".ldb", ".hdb", ".ioc", ".stix", ".misp", ".openioc", ".ftm", ".attck",
        ".su2", ".rea", ".nek", ".foam", ".cti", ".chem", ".mech", ".therm", ".trans", ".pqi", ".phrq", ".phreeqc", ".mfix", ".nml", ".namelist",
        ".gbrjob", ".ulp", ".sym", ".footprint", ".netlist", ".bxl", ".ipc", ".odb", ".pnp", ".kicad_wks", ".kicad_dru",
        ".vl", ".vg", ".vegalite", ".graphviz", ".nomnoml", ".ditaa", ".mscgen", ".seqdiag", ".blockdiag", ".nwdiag", ".actdiag",
        ".scxml", ".btproj", ".archimate", ".xpdl", ".atl", ".qvto", ".eol", ".etl", ".evl",
        ".eb", ".spack", ".conanfile", ".guix", ".vcpkg", ".rebar", ".flake", ".shard",
        ".fcmacro", ".jscad",
        ".dimacs", ".gmpl", ".gams", ".dat", ".hdd", ".nm", ".pct",
        ".ctx", ".mkiv", ".mkxl", ".eqn", ".refer",
        ".plan", ".mission", ".fence", ".rally", ".ardupilot", ".aem", ".tdm", ".ephem",
        ".aplf", ".apln", ".aplc", ".apli", ".aplo", ".apla",
        ".a68", ".bcpl", ".bli", ".b32", ".r32", ".m2", ".sather", ".clu", ".mesa", ".setl",
        ".mtr", ".sndshd", ".compositor", ".overlay", ".fontdef", ".sqm", ".pu", ".program",
        ".gel", ".cypherl", ".partiql", ".yql", ".sqlpp", ".uql", ".oql", ".epl",
        ".sdp", ".siv", ".radvd", ".hostapd", ".swanctl", ".vtysh", ".chrony", ".keepalived",
        ".jsfx", ".eel", ".eel2", ".dspreset", ".txprog", ".reabank", ".reascale", ".sfz2",
        ".xul", ".xbl", ".xrc", ".rc2", ".wxl", ".rxml",
        ".resource", ".karate", ".bdd", ".specflow", ".gatling", ".locust",
        ".buildkite", ".circleci", ".travis", ".appveyor", ".drone", ".woodpecker", ".concourse", ".earthly",
        ".spirv", ".ptxas", ".onnxtxt", ".torchscript", ".wgsl_ir", ".mlmodel_spec",
        ".rgbasm", ".rgbinc", ".gbz80", ".nesasm", ".asm6", ".65c02", ".65816", ".armasm",
        ".bean", ".fpml", ".bai2", ".nacha", ".ach",
        ".hwh", ".qsys", ".sopcinfo", ".ipx", ".ldc", ".prf", ".gao",
        ".extxyz", ".rtp", ".ff", ".hdb_gmx",
        ".ead", ".onix", ".nitf", ".newsml", ".ubl", ".sitemap",
        ".container", ".kube", ".butane", ".ignition", ".cloudinit", ".uenv",
        ".jte", ".peb", ".volt", ".tpl", ".eta_html", ".eta_js",
        ".gabc", ".pmx", ".mup", ".humdrum", ".lytex",
        ".ncml", ".citygml", ".landxml", ".ifcxml", ".fgdc", ".grads",
        ".gim", ".core_hs", ".stg", ".s_expr", ".wat2", ".bc_ll",
        ".psql", ".duckdb", ".clickhouse", ".trino", ".presto", ".snowflake", ".bigquery", ".redshift", ".vw_sql",
        ".iv", ".x3dv", ".vrml2", ".ac3d", ".oogl", ".inc_pov",
        ".csp", ".openssl", ".acme", ".extfile", ".ca_cnf", ".hsts", ".robots", ".humans",
        ".iob", ".iob2", ".conll03", ".brat", ".standoff", ".fasttext", ".svmlight", ".bio_ner",
        ".gff2", ".gtf2", ".bed12", ".gcg", ".frn", ".menhir", ".bnfc",
        ".nk", ".gizmo", ".mlt", ".kdenlive", ".fcpxml", ".edl", ".xges", ".aepx", ".ntp",
        ".stim", ".dem", ".qasm2", ".qasm3", ".openqasm", ".cq", ".cqasm", ".quil", ".qir",
        ".capl", ".cin", ".odx-d", ".odx-c", ".odx-e", ".odx-f", ".odx-v", ".fibex", ".cdd", ".ecuc", ".ncf",
        ".lexc", ".twolc", ".xfst", ".foma", ".praat", ".aff", ".dic",
        ".neuroml", ".lems", ".bngl", ".bnl", ".kappa", ".ka", ".antimony", ".copasi", ".cps",
        ".adif", ".adi", ".cabrillo", ".cbr", ".quakeml", ".stationxml", ".fdsn", ".epanet",
        ".s68", ".x68", ".m68", ".a80", ".i80", ".asm68k", ".vasm", ".ppmck", ".tic",
        ".mcrl2", ".lnt", ".svl", ".fm", ".hol", ".z3", ".sygus",
        ".zil", ".t3", ".tw2", ".cscript", ".chscript", ".quest", ".qsp", ".inform", ".mud",
        ".ios", ".quagga", ".mikrotik", ".p4info", ".rpki", ".roa",
        ".rle", ".mc", ".cells", ".lif", ".life", ".lsys", ".rule", ".apg",
        ".openrc", ".runit", ".ufw", ".ipfw", ".upstart", ".dinit", ".s6", ".shepherd", ".confd",
        ".openair", ".fpl", ".lnmpln", ".aixm", ".iwxxm", ".nmea0183", ".arinc",
        ".genexpr", ".rnbo", ".nyq", ".xiz", ".alga", ".orc2", ".sco2",
        ".mpost", ".excellon", ".ipc356", ".kicad_jobset", ".gbr2", ".drl2",
        ".zmx", ".seq", ".len", ".ray", ".cgm",
        ".gldefs", ".sbarinfo", ".dehacked", ".wadinfo", ".fmf",
        ".iso20022", ".pacs", ".fixml", ".fpml2",
        ".dbd", ".psb", ".mfs", ".cob2", ".cbl2",
        ".modsec", ".seclang", ".selinux", ".cpe", ".cve", ".yara2", ".yar2",
        ".dec", ".fdf", ".vfr", ".uni", ".edk2", ".ldscript", ".xcl",
        ".gi", ".mpl", ".magma", ".pari", ".reduce", ".sing", ".spyx", ".nb",
        ".overpassql", ".carto", ".style", ".qml2", ".mxs",
        ".uiua", ".lol", ".lci", ".b93", ".b98", ".frt", ".cat", ".chef",
        ".lpi", ".oberon", ".pas2", ".ada2", ".adb2", ".ads2",
        ".svd", ".atdf", ".pdsc", ".uvprojx", ".ewp", ".cproject", ".syscfg",
        ".krl", ".rapid", ".urscript", ".urp", ".jbi", ".tp", ".cldata",
        ".hddl", ".strips", ".xcsp", ".pb", ".gringo", ".lp2", ".cnf2",
        ".qtr", ".song", ".otd", ".cid", ".metrics", ".mml2",
        ".tagx", ".facelet", ".freemarker", ".jsp2", ".xhtml2", ".twig2", ".njk2",
        ".ice", ".fdepl", ".franca", ".rpcl", ".someip", ".fidl2", ".aidl2",
        ".opf", ".ncx", ".alto", ".pagexml", ".marcxml", ".opds", ".webvtt",
        ".cgfx", ".glsli", ".glslv", ".glslf", ".hlsl2",
        ".xpr", ".vqm", ".cbp", ".sdc2", ".xdc2",
        ".dict", ".cas", ".blockmesh", ".msh2", ".inp2", ".mac2",
        ".dedukti", ".dk", ".lambdapi", ".lprolog", ".abella", ".beluga", ".ott", ".thm", ".metamath", ".mm2",
        ".md5mesh", ".md5anim", ".md5camera", ".ldtk", ".ogmo",
        ".dpf", ".gpf", ".inchi", ".ctab",
        ".aupreset", ".h2p", ".decentsampler", ".xpm",
        ".stapl", ".bsd", ".jed", ".jedec", ".cupl", ".pld", ".abel", ".abl", ".tt2",
        ".ned", ".omnet", ".ini2",
        ".spad", ".aldor", ".axiom", ".fri",
        ".vxml", ".ccxml", ".grxml", ".srgs", ".ssml",
        ".exsd", ".product", ".classpath", ".epf", ".p2f",
        ".xslfo", ".nvdl", ".ditaval", ".pdp11", ".hc11", ".tms",
        ".tmdl", ".dax", ".pq", ".rdlc", ".bim2",
        ".fga", ".openfga", ".cedarschema", ".xacml", ".zanzibar",
        ".pubxml", ".settings", ".xaml2",
        ".proguard", ".renderscript",
        ".abinit", ".siesta", ".fdf2", ".psf2", ".papyrus", ".skript",
        ".tld", ".xjb", ".jnlp", ".hbm", ".orm", ".persistence",
        ".a51", ".6809", ".6800", ".8085", ".z8a", ".snes",
        ".eqasm", ".xbb", ".qobj", ".qsharp", ".braket", ".ionq",
        ".tool-versions", ".mise", ".goreleaser", ".yamllint", ".rubocop",
        ".lsdyna", ".key2", ".dat2", ".inp3", ".gmapping",
        ".soy", ".dust",
        ".slnx", ".sqlproj", ".runsettings", ".shfbproj", ".vdproj",
        ".pvl", ".adql", ".ncdump", ".iraf", ".ucd",
        ".bpmn2", ".dmn2", ".aird",
        ".i", ".rock", ".lolcode", ".befunge", ".intercal",
        ".ipp", ".tpp", ".tcc", ".icc", ".tlh", ".tli",
        ".bnd", ".bndrun", ".tpd", ".e4xmi", ".category",
        ".rnw", ".ox", ".dynare", ".gretl",
        ".rgs", ".controller",
        ".arc", ".picolisp", ".newlisp", ".qi",
        ".ypp", ".lpp", ".jison", ".sablecc",
        ".vdmsl", ".vdmpp", ".vdmrt", ".vdm", ".bum", ".buc", ".kore",
        ".ocio", ".clf", ".spi1d", ".spi3d", ".3dl", ".osim",
        ".mof", ".ps1xml", ".resw", ".wsc",
        ".ftlh", ".ftlx", ".tag", ".xhtml", ".zpt", ".sface", ".qweb", ".genshi",
        ".shexc", ".shexj", ".r2rml", ".rml", ".obda", ".doap", ".foaf", ".earl",
        ".x10", ".upc", ".sac", ".dex", ".coarray", ".futhark",
        ".rddl", ".smc", ".jani", ".fsm", ".alloy", ".pluscal",
        ".dox", ".doxyfile", ".doxygen", ".alda", ".kern", ".hum", ".sonicpi",
        ".scons", ".wscript", ".taskfile", ".nant", ".cake", ".ldr", ".mpd", ".bsh",
        ".cds", ".bdef", ".ddls", ".dcls", ".ddlx", ".srvd",
        ".cspm", ".fdr", ".fsp", ".lts", ".lotos", ".cadp",
        ".ecf", ".lpk", ".vbp", ".vbg", ".pbp", ".pbf",
        ".litcoffee", ".cjsx", ".iced", ".gren", ".effekt", ".lsc",
        ".bmx", ".pbi", ".mx2", ".cxs", ".oz",
        ".nrx", ".netrexx", ".oorexx", ".fgl", ".per", ".proc", ".cntl", ".alc",
        ".cm", ".fun", ".cakeml", ".mlton", ".polyml", ".nir", ".vho", ".vht",
        ".nuxmv", ".fstar", ".idris", ".dtmc", ".ctmc", ".pta", ".ta", ".castep", ".cell", ".vcml",
        ".otio", ".ale", ".ccc", ".sbe", ".csa", ".usi", ".jgf", ".gedcom", ".gramps",
        ".fp-lib-table", ".sym-lib-table", ".quadlet", ".volume", ".procmailrc", ".psqlrc", ".curlrc", ".wgetrc", ".gemrc", ".pypirc", ".meta4", ".metalink",
        ".amaranth", ".nmigen", ".migen", ".myhdl", ".clash", ".lava", ".hardcaml", ".spark",
        ".ur", ".urs", ".ecl", ".dlv", ".links", ".pakcs", ".frank", ".alice",
        ".gdnlib", ".gdns", ".escn", ".yyp", ".hxsl", ".as3", ".monkey", ".monkey2", ".cerberus",
        ".ridl", ".widl", ".xidl", ".cda", ".fhir", ".ocil", ".oas", ".edql", ".cyjs", ".sioc", ".xpath",
        ".mkfile", ".gnumakefile", ".amm", ".jake", ".fake", ".mage", ".xstate", ".nickel", ".hare", ".ponyc", ".cone", ".c3t",
        ".pyproj", ".njsproj", ".esproj", ".shproj", ".dcproj", ".dtproj", ".rptproj", ".dbproj", ".ccproj", ".nfproj", ".ilproj",
        ".atg", ".g2", ".ocamllex", ".ocamlyacc", ".tablegen", ".citrus",
        ".hsp", ".hspice", ".spectre", ".ltspice", ".liberty", ".silice", ".balsa", ".handelc", ".xsvf",
        ".tbd", ".msl", ".pkrvars", ".blazerc", ".eslintignore", ".prettierignore", ".helmignore",
        ".eam", ".meam", ".reax", ".tersoff", ".nwchem", ".psi4", ".molpro", ".gau", ".dalton", ".adf", ".fleur",
        ".master", ".jsf", ".lzx", ".inx", ".isl", ".isp", ".osascript", ".jxa", ".osa",
        ".ntriples", ".nquads", ".rdfxml", ".turtle", ".owl2", ".pddl2",
        ".isa", ".aarch64", ".msp430", ".baksmali", ".systemc", ".vla", ".ger",
        ".dtrace", ".kprobe", ".bpf", ".trc", ".vtm", ".elk", ".exciting", ".wien2k", ".vcell",
        ".spin", ".gdmo", ".postscript", ".metapost", ".reason", ".fsharp", ".hylang", ".fortress", ".halide", ".taco",
        ".tt", ".ttinclude", ".t4", ".edmx", ".xamlx", ".ruleset", ".globalconfig", ".dotsettings", ".svc",
        ".bbx", ".cbx", ".lbx", ".dbx", ".ist",
        ".aura", ".vf", ".design", ".tokens", ".wsdl2", ".xsd2", ".xsl2", ".relaxng",
        ".drawio", ".excalidraw", ".dia", ".fig", ".xfig", ".vrscene", ".mitsuba", ".xbm",
        ".dmm", ".craft", ".sfs", ".menudef", ".kos", ".pawn", ".denizen", ".uncrustify", ".astylerc", ".gitmodules", ".codeowners",
        ".mos", ".om", ".aadl", ".emv2", ".ssd", ".ssp", ".eif", ".ace",
        ".lalrpop", ".parol", ".x", ".grm", ".syn", ".fspec",
        ".thf", ".tff", ".dfg", ".spass", ".zimpl", ".osil", ".flatzinc", ".qbf", ".wbo", ".elf", ".gobra", ".acsl", ".jml", ".run",
        ".kick", ".kickasm", ".sjasm", ".wla", ".tass", ".pasmo", ".xa", ".zasm", ".65s", ".a86", ".uxntal",
        ".gforth", ".pforth", ".mecrisp", ".amforth", ".cforth", ".eforth", ".retro",
        ".symbols", ".shlibs", ".maintscript", ".lintian-overrides", ".postrm", ".preinst",
        ".gschema", ".gresource", ".gtkrc", ".copyright", ".watch", ".templates", ".conffiles", ".manpages",
        ".eblif", ".irsim", ".dru", ".cam", ".scr", ".ext", ".x_t", ".sat", ".exc", ".gtp", ".gbp",
        ".stk", ".str", ".gam", ".mop", ".mopac", ".pwscf",
        ".rfxchain", ".reapermenu", ".reapertheme", ".sal", ".grap", ".soelim", ".info",
        ".xinetd", ".inetd", ".inittab", ".exports", ".syslog", ".mbsyncrc", ".offlineimaprc",
        ".fetchmailrc", ".irbrc", ".pryrc", ".rspec", ".stylelintrc", ".profile",
        ".tads", ".moo", ".mush", ".angelscript", ".squirrel", ".renpy",
        ".why3", ".lean4", ".verus", ".creusot", ".prusti", ".kani", ".daf",
        ".kv", ".kv3", ".qci", ".vdata", ".vpost", ".vtex", ".cvarinfo", ".keyconf", ".lockdefs", ".terrain", ".voxeldef", ".trnslate",
        ".jasm", ".jcod", ".krakatau", ".pasm", ".imc", ".nxc", ".nqc", ".nbc",
        ".bgpd", ".ospfd", ".knot", ".lighttpd", ".httpd", ".apache", ".varnish", ".rspamd", ".clamd", ".freshclam", ".opendkim", ".amavis", ".sendmail", ".spamassassin",
        ".rpmmacros", ".specfile", ".copr", ".cloud-config", ".autoinst", ".webmanifest", ".appcache", ".asx", ".wpl", ".idx",
        ".obs", ".nav", ".metar", ".taf", ".synop", ".ros",
        ".pine", ".mq4", ".mq5", ".mqh", ".mql", ".afl", ".easylanguage", ".ela", ".els", ".thinkscript",
        ".kmn", ".kps", ".kvks", ".keylayout", ".klc", ".kbd", ".xkb", ".xmodmap", ".xcompose", ".kmap", ".terminfo", ".termcap", ".ti", ".dircolors", ".itermcolors",
        ".conky", ".conkyrc", ".fvwm", ".fvwm2rc", ".jwm", ".jwmrc", ".hyprland", ".sway", ".niri", ".sxhkd", ".polybar", ".rofi", ".wofi", ".waybar", ".dunst", ".kitty", ".alacritty", ".wezterm",
        ".xpp", ".xpo", ".axpp", ".cal", ".timedot", ".timeclock", ".prices", ".price", ".gld", ".lcf", ".dld", ".gal", ".pal",
        ".vhdr", ".vmrk", ".agp", ".psl", ".lav", ".domtbl", ".afg", ".srx", ".gdl", ".sex", ".swarp", ".scamp", ".psfex",
        ".vsixmanifest", ".vstemplate", ".snippet", ".dgml", ".cd", ".asax", ".asa", ".skin", ".browser", ".htc",
        ".fbd", ".frd", ".pvtu", ".pvtp", ".pvts", ".smesh", ".case", ".nastran", ".abaqus", ".dyna", ".pch",
        ".blockmeshdict", ".snappyhexmeshdict", ".controldict", ".fvschemes", ".fvsolution",
        ".tick", ".kapacitor", ".painless", ".kusto", ".xmla", ".malloynb", ".rel", ".pbip", ".pbir", ".elastic", ".solr",
        ".sva", ".twr", ".twx", ".ddf", ".cdf", ".wsh", ".rbt",
        ".chuck", ".supercollider", ".lilypond", ".dsr", ".dob", ".pag", ".dca", ".vbe",
        ".ma", ".ies", ".ldt", ".eulumdat", ".vta", ".iqe", ".nff", ".vismat", ".vrmat", ".lws",
        ".maxima", ".maple", ".mathematica", ".singular", ".fricas", ".cadabra", ".gss", ".gauss", ".spss", ".stata", ".eviews", ".sagews", ".mws",
        ".sgml", ".sgm", ".s1000d", ".bits", ".avpr", ".netconf", ".restconf", ".gnmi",
        ".podfile", ".berksfile", ".cheffile", ".puppetfile", ".eyaml", ".hiera", ".inspec", ".kitchen", ".molecule", ".playbook", ".inventory", ".waypoint", ".vsconfig",
        ".xcbkptlist", ".xccheckout", ".xcworkspace", ".pbxuser",
        ".npmignore", ".hgignore", ".cvsignore", ".bzrignore", ".p4ignore", ".rgignore", ".fdignore", ".agignore", ".stignore",
        ".natural", ".nsl", ".nsd", ".focus", ".focexec", ".ispf", ".pco", ".sqb", ".exec", ".tspl", ".cpcl", ".lftp", ".rclone",
        ".nlogo", ".nlogo3d", ".netlogo", ".gaml", ".gama", ".idf", ".epw", ".ddy", ".gbxml", ".xcos",
        ".sb", ".sandbox", ".mobileconfig", ".entitlement", ".coraza", ".crs", ".waf", ".tomoyo", ".smack", ".arptables",
        ".jakt", ".ante", ".zir", ".gle", ".yorick", ".logo", ".lgo", ".bds", ".asymptote", ".pstricks",
        ".fastfile", ".appfile", ".matchfile", ".gymfile", ".scanfile", ".deliverfile", ".snapfile", ".pluginfile",
        ".rakefile", ".gemfile", ".guardfile", ".capfile", ".thorfile", ".snakefile", ".nextflow", ".mlproject", ".pipfile", ".buildfile", ".composefile",
        ".xmp", ".tm", ".metakernel", ".kvn", ".ndm", ".skos", ".xcal", ".xcard", ".icalendar", ".ifb",
        ".collection", ".atlas", ".gui", ".gui_script", ".render_script", ".script_api",
        ".fp", ".vp", ".tilemap", ".tilesource", ".display_profiles", ".gamepads",
        ".input_binding", ".render", ".sprite", ".particlefx", ".collisionobject",
        ".factory", ".collectionfactory", ".collectionproxy",
        ".ard", ".lem", ".essence", ".eprime", ".btor", ".btor2", ".ttgir", ".ced", ".drn", ".jprf",
        ".uxml", ".tss", ".shadersubgraph", ".playable", ".spriteatlas", ".shadervariants",
        ".lighting", ".rendertexture", ".physicmaterial", ".physicsmaterial2d", ".mixer",
        ".overridecontroller", ".guiskin", ".fontsettings", ".terrainlayer", ".signal",
        ".timeline", ".vfx", ".gdshaderinc", ".glslinc",
        ".rmf", ".prt", ".pda", ".af", ".xr", ".s6p", ".s8p", ".sgdc", ".ldac", ".elmer",
        ".procfile", ".snyk", ".coredns", ".dnsmasq", ".ntpd", ".ptp4l", ".gpsd", ".limits",
        ".nsswitch", ".dracut", ".refind", ".multipath", ".sepa", ".bazelignore",
        ".stylelintignore", ".cfignore", ".gcloudignore", ".vercelignore", ".slugignore", ".ebignore",
        ".xodr", ".xosc", ".wbt", ".argos", ".htr", ".vsk",
        ".sublime-syntax", ".sublime-build", ".sublime-project", ".sublime-keymap",
        ".sublime-settings", ".sublime-snippet", ".sublime-completions",
        ".tmlanguage", ".tmtheme", ".tmpreferences", ".tmsnippet",
        ".vscodeignore", ".code-workspace", ".code-snippets",
        ".iml", ".ipr", ".iws", ".project", ".factorypath", ".prefs",
        ".xcsettings", ".xccolortheme", ".dvtcolortheme", ".idekeybindings",
        ".webloc", ".hocr", ".bookmap",
        ".xise", ".cprj", ".csolution", ".uvoptx", ".eww", ".lht", ".qsch", ".kicad_prl", ".titxt",
        ".gendsp", ".maxhelp", ".carxp", ".aup", ".h2song", ".h2drumkit", ".h2pattern", ".xmz", ".kx",
        ".natvis", ".natstepfilter", ".idc", ".rz", ".wds", ".yaral", ".tm7", ".wazuh",
        ".ktr", ".kjb", ".dtsx", ".twb", ".tds", ".bpel", ".wsbpel", ".traceql",
        ".qpt", ".tldraw", ".tilejson", ".osp", ".3dtiles", ".bgeo", ".hda",
        ".icd", ".fom", ".omd", ".uorb", ".pdx",
        ".xasm", ".meep", ".mpb",
        ".mjml", ".browserslistrc", ".browserslist", ".swcrc", ".postcssrc", ".importmap",
        ".pnpmfile", ".nvmrc", ".node-version", ".ruby-version", ".python-version", ".java-version", ".go-version",
        ".xcprivacy", ".xctestplan", ".intentdefinition", ".xcdatamodel", ".xcmappingmodel", ".xctemplate", ".r8", ".rsh",
        ".gpml", ".kgml", ".ucinet", ".vna", ".eda", ".noa", ".rsf",
        ".wapproj", ".trx", ".testsettings", ".rproj", ".xproj", ".kproj", ".stylecop", ".msbuildproj", ".deployproj", ".smproj", ".ghostdoc",
        ".curaprofile", ".fff", ".prusa", ".bambu", ".build123d", ".fas",
        ".xtext", ".mwe2", ".xcore", ".sysml", ".reqif", ".egl", ".emg", ".flock", ".odesign", ".sirius", ".oml", ".ssv", ".xforms",
        ".kcfg", ".kcfgc", ".knsrc", ".notifyrc", ".hwdb", ".binfmt", ".modules-load",
        ".jspf", ".kte", ".qute", ".pebble", ".facelets", ".jpql", ".jad",
        ".lyx", ".jmd", ".snw", ".pweave", ".dokuwiki", ".twiki", ".tiki", ".csljson", ".biblatex", ".xmcd",
        ".qh", ".con", ".fomod", ".modinfo", ".decaldef", ".vscript", ".lscripts",
        ".pnml", ".lola", ".tpn", ".ndr", ".tina", ".epml",
        ".rptdesign", ".rptlibrary", ".fop", ".jdo", ".item",
        ".fnt", ".bmfont", ".gpl", ".soc", ".ctf", ".kpl",
        ".bmm", ".mmi", ".jlink", ".jflash", ".mxproject", ".fragment", ".ti-txt",
        ".nycrc", ".mocharc", ".jestrc", ".phpcs", ".checkstyle", ".pmd", ".spotbugs", ".findbugs",
        ".sonar-project", ".cirrus", ".bitrise", ".codemagic", ".renovate", ".dependabot", ".codecov",
        ".url", ".mfl", ".adm",
        ".cfm", ".cfc", ".cfml", ".cfs", ".lucee", ".cfscript", ".cfconfig",
        ".mel", ".mcr", ".msx", ".maxscript", ".shelves",
        ".gmi", ".gemtext", ".txi", ".tiddlywiki", ".twee3", ".owlx",
        ".gohtml", ".gotext", ".blazor", ".shtml", ".dhtml", ".jhtml",
        ".thtml", ".vsl", ".ftl2", ".fsscript", ".install", ".hpack",
        ".mcf", ".pctl", ".rodin", ".bpo", ".bpr", ".gxl", ".eqntott",
        ".ipe", ".asyncapi", ".candump", ".ers", ".e00", ".bna",
        ".dio", ".notation", ".uml2", ".sbgn", ".cx", ".cx2",
        ".vcg", ".xgml", ".xu", ".emx", ".epx",
        ".clo", ".fd", ".lco", ".mkii", ".tkz", ".gplt", ".grace",
        ".dialogue", ".aslx", ".import", ".rpym", ".i6",
        ".overrideController", ".physicMaterial",
        ".mar", ".m32", ".bliss", ".mms", ".cld", ".apls", ".ijt",
        ".vhost", ".aliases", ".firewalld", ".envoy", ".traefik",
        ".qmail", ".xrdml", ".fcf",
        ".scrbl", ".rhombus", ".sxp",
        ".sdf3", ".str2", ".statix", ".nabl2", ".nabl", ".spt", ".esv", ".rascal",
        ".bicepparam", ".vsct", ".pkgdef", ".dproj", ".cbproj", ".groupproj", ".bdsproj", ".dsw",
        ".wesl", ".bh", ".modest", ".pgcl", ".pbes", ".lps", ".pnpro", ".gspn",
        ".pmml", ".xrff", ".exb", ".trs", ".kaf", ".wkt2", ".ecql",
        ".rust-toolchain", ".sdkmanrc", ".resolved",
        ".asddls", ".asbdef", ".acds", ".hdbtable", ".hdbview", ".hdbprocedure",
        ".hdbcalculationview", ".xsjs", ".xsjslib", ".xsodata", ".hdiconfig", ".hdinamespace",
        ".xcu", ".xcs", ".xcd", ".xba", ".xdl", ".sla", ".abw", ".icml", ".xliff2",
        ".xsf", ".axsf", ".bxsf", ".hsd", ".g09", ".g16", ".mzid", ".mztab",
        ".ipc2581", ".d356", ".meas", ".tran", ".noise", ".stat",
        ".journald", ".logind", ".timesyncd", ".coredump", ".strongswan",
        ".wireguard", ".kyverno", ".trivy", ".checkov", ".xoml", ".obojson",
        ".xrl", ".yrl", ".dtl",
        ".ats", ".cats", ".clean", ".ob", ".i2", ".lcurry", ".fcurry", ".alp", ".fss", ".sa",
        ".lxs", ".lxm", ".lxo", ".lux", ".ocs", ".kig", ".drgeo", ".fgeo", ".cdy",
        ".mrbayes", ".paml", ".bpp", ".beast", ".iqtree", ".hmmer", ".tblout", ".domtblout", ".nbrf",
        ".icls", ".sublime-menu", ".sublime-commands", ".sublime-theme",
        ".sublime-macro", ".sublime-mousemap", ".jpdl", ".jbpm", ".emma", ".imsc", ".wmls",
        ".qmltypes", ".qmlproject", ".qmlmodule", ".qmldir", ".fbp", ".jxb", ".jaxws",
        ".repo", ".ign", ".comps", ".mirrorlist", ".sources", ".list", ".thumbnailer",
        ".pi", ".picat", ".bsq", ".bosque", ".c2", ".c2i", ".jdn",
        ".ns", ".newspeak", ".chaiscript", ".gravity", ".ioke", ".tonel", ".mrb",
        ".sconstruct", ".sconscript", ".bjam", ".tup", ".shellcheckrc", ".hadolint",
        ".commitlintrc", ".lintstagedrc", ".releaserc", ".markdownlint", ".bandit", ".pydocstyle",
        ".das", ".dmr", ".thredds", ".premis", ".eac", ".nlm", ".pubmed", ".blq", ".otl",
        ".xmap", ".xconf", ".xsp", ".wsdd", ".wddx", ".faces", ".taglib", ".struts", ".portlet", ".xreg",
        ".vrl", ".logstash", ".fluentbit", ".supervisord", ".nagios", ".icinga",
        ".zabbix", ".alfa", ".scap", ".sbom", ".taxii",
        ".saty", ".satyh", ".sile", ".myst", ".zim", ".kdev4", ".mrss", ".aria2", ".sfv", ".diz",
        ".unicon", ".plm", ".algol", ".urbi", ".kona", ".ngn", ".false", ".fractran",
        ".thue", ".shakespeare", ".lols", ".unlambda", ".ook", ".malbolge",
        ".synth", ".rack", ".fms", ".tfi", ".sunvox", ".vstpreset", ".fxp",
        ".qpj", ".epsg", ".tm2", ".lyr", ".cpg", ".o5m",
        ".wxml", ".wxss", ".axml", ".acss", ".swan",
        ".sru", ".srw", ".srd", ".srf", ".srm", ".sra", ".4fd",
        ".axclass", ".easytrieve", ".ezt", ".fob", ".fugr", ".clas", ".prog", ".skl",
        ".nss", ".nwscript", ".lslp", ".adv3", ".rgss", ".bisurf",
        ".akn", ".akomantoso", ".legalxml", ".ruleml", ".swrl", ".rif",
        ".dxl", ".doors", ".eastadl", ".ixbrl", ".txf",
        ".kl", ".tc6", ".udt", ".fb", ".sfc", ".vcstool", ".eco", ".ect", ".etajs", ".velocity",
        ".ksy", ".kaitai", ".txtpb", ".prototext", ".proto3", ".flatbuffers",
        ".hive", ".piglatin", ".pql", ".splunk",
        ".swiftinterface", ".pssc", ".dconf", ".nsis", ".pol", ".mobileprovision", ".appimage",
        ".jimple", ".shimple", ".grimp", ".baf", ".thir", ".stratego", ".sdf2",
        ".kak", ".rpmspec", ".cshrc", ".tcshrc", ".kshrc", ".spacemacs",
        ".formula", ".cask", ".scoop", ".choco", ".drv",
        ".opl", ".mosel", ".modelica", ".scilab", ".octave", ".npl",
        ".svtest", ".dmarc", ".dkim", ".sip", ".rtsp", ".diameter", ".yang-patch",
        ".ino", ".lst", ".atstart", ".mplab", ".modules", ".ethers", ".networks", ".gai",
        ".vfl", ".material", ".particle", ".script", ".scn",
        ".bff", ".fastbuild", ".premake", ".premake5", ".xmake", ".sharpmake",
        ".genie", ".easyconfig", ".sky", ".soong", ".kati", ".tilt", ".earth",
        ".cpt", ".gauge", ".side", ".tavern", ".venom", ".fitnesse",
        ".concordion", ".k6", ".insomnia", ".postman",
        ".latexmkrc", ".chktexrc", ".kilepr", ".bbl", ".glo", ".gls",
        ".ind", ".bcf", ".paj", ".openfoam", ".snappy",
        ".avs", ".avsi", ".vpy", ".dctl", ".fuse", ".jsfx-inc",
        ".reaconfig", ".reapreset", ".rpl", ".toc", ".elrc", ".mcc", ".ism", ".ismc",
        ".inko", ".fan", ".fantom", ".boo", ".cobra", ".nemerle",
        ".gosu", ".gsx", ".felix", ".umka", ".cyber", ".beef", ".cxy", ".frege", ".bl",
        ".win", ".pw2wan", ".plumed", ".colvars", ".madx", ".elegant", ".lte",
        ".lhe", ".slha", ".hepmc", ".ferret", ".jnl", ".fluka", ".geant4", ".warpx", ".smilei",
        ".gerbil", ".guile", ".chez", ".chicken", ".gambit", ".bigloo", ".r5rs", ".r6rs", ".r7rs",
        ".aes", ".sophia", ".aleo", ".clarity", ".cadence", ".ligo", ".religo", ".michelson", ".tealish", ".marlowe", ".plutus",
        ".devfile", ".kustomization", ".buildspec", ".appspec", ".cloudbuild", ".compose",
        ".wrangler", ".serverless", ".kong", ".apisix", ".krakend", ".boundary", ".cfengine",
        ".dix", ".metadix", ".t1x", ".t2x", ".t3x", ".rtx", ".lsx", ".acx", ".cg3", ".rlx",
        ".tdl", ".hpsg", ".lfg", ".amr", ".mrg", ".psd", ".ccg",
        ".conll09", ".conll2003", ".elan", ".chat", ".hfst", ".att",
        ".lime", ".nmml", ".qsrc", ".kag", ".nscripter", ".onscripter",
        ".quickbms", ".uhtmanifest", ".tw3", ".twine", ".ink2", ".yarn2",
        ".a09", ".asm65", ".s51", ".z80a", ".neato", ".circo",
        ".fdp", ".sfdp", ".twopi", ".texmacs", ".freemind", ".swiftmt",
        ".gqls", ".cqlsh", ".liquibase", ".flyway", ".alembic", ".knex",
        ".dbt", ".powerquery", ".bdg", ".tped", ".tfam", ".vcf4", ".xds",
        ".ql", ".qll", ".qls", ".qlref", ".qhelp", ".qlpack", ".osq",
        ".tcpou", ".tcgvl", ".tcdut", ".tcitf", ".tcio", ".tcapp", ".tcproj", ".tsproj",
        ".plcxml", ".tcvis", ".tcmethod", ".tcprop", ".tcact", ".tcglobal", ".tcget", ".tcset", ".tctto",
        ".edp", ".idp", ".comm", ".cpkg5", ".cpkg", ".mgm", ".cgx", ".ccx",
        ".ufl", ".macaulay2", ".tst", ".input", ".freefem", ".calculix", ".aster", ".cocoa",
        ".jass", ".vjass", ".zinc", ".wurst", ".galaxy", ".bolt", ".tdn",
        ".nbtdoc", ".sqs", ".sc2bank", ".trident", ".byond",
        ".cmm", ".kind", ".kind2", ".fr", ".logica", ".malloysql", ".core",
        ".hcr", ".flambda", ".minizinc", ".ballerina", ".kics2",
        ".gmn", ".guido", ".mck", ".mucom", ".amk", ".ald", ".famistudio", ".dnm", ".furnace",
        ".parset", ".skymodel", ".bbs", ".lsm", ".crtf", ".sclk", ".nnw",
        ".kepler", ".aips", ".gildas", ".greg", ".clic", ".miriad", ".parseltongue",
        ".mfsim", ".tdis", ".npf", ".ic", ".chd", ".riv", ".ghb",
        ".rcha", ".evta", ".ims", ".oc", ".swn", ".pcg", ".nwt",
        ".raddict", ".asddlsx", ".asfc", ".auradoc", ".bnddir", ".pnlgrp", ".mnucmd", ".cim", ".lwc",
        ".ws", ".snusp", ".arnoldc", ".cow", ".ski", ".iota", ".jot",
        ".kfd", ".melfa", ".mb4", ".mb5", ".pg",
        ".catala_en", ".catala_fr", ".catala_pl", ".cto", ".ergo", ".tem", ".quickfix",
        ".adl", ".adls", ".adlt", ".oet", ".opt", ".kerml", ".ocl", ".emof", ".mig",
        ".qvs", ".view", ".model", ".explore", ".dashboard", ".rpf", ".oxh",
        ".xs", ".bld", ".rov", ".mex", ".pinmux", ".pincfg", ".cgen", ".mc3",
        ".dg", ".nani", ".hug", ".dendry", ".squiffy", ".ags", ".choicescript", ".dialog", ".lpmud",
        ".setting", ".vcc", ".oso", ".slo",
        ".plpgsql", ".pck", ".mson", ".bop", ".asam",
        ".ctest", ".cpack", ".vloga", ".crg", ".pkg", ".ebd",
        ".flf", ".tlf", ".svgbob", ".spmd",
        ".src", ".flowgraph",
        ".bsl", ".os",
        ".wy", ".wenyan", ".nako3", ".nako", ".kum", ".kumir",
        ".futil", ".calyx", ".llhd", ".bs", ".bvi", ".qdf",
        "._hs", ".hyperscript", ".lasso", ".kitten", ".nls", ".portfile",
        ".pwi", ".pwo", ".abi", ".tdb", ".atp", ".n2t", ".gen", ".klist", ".nnkp",
        ".nse", ".nasl", ".cna", ".malleable",
        ".mlr", ".miller", ".osh", ".xonsh", ".nawk", ".vifm", ".vd", ".vdj",
        ".dsl", ".dslr", ".rf", ".mvel", ".spel", ".ognl", ".jexl", ".flr", ".flora", ".clips",
        ".sparksql", ".impala", ".fql", ".sumo", ".trix", ".pr", ".sua", ".notam", ".a653", ".a429", ".afdx",
        ".nwctxt", ".onsong", ".opensong", ".jcrd", ".bmw", ".helm", ".surge", ".drumkit", ".hydrogen",
        ".strl", ".esterel", ".rebeca", ".jpf", ".ctlspec", ".ltlspec", ".nuv",
        ".snl", ".substitutions", ".stcmd", ".pogo", ".rosmsg", ".rossrv", ".rosaction",
        ".leaprc", ".tleap", ".cpptraj", ".ptraj", ".mdin", ".vmd", ".cxc", ".xplor", ".topol",
        ".qxf", ".qxw", ".qxm", ".gdtf", ".d4",
        ".langium", ".pollen", ".lout",
        ".ael", ".ael2", ".dialplan", ".kamailio", ".opensips",
        ".clw", ".tpw", ".txa", ".txd", ".tpl4gl",
        ".tscript", ".vj", ".dmf", ".g4mac",
        ".mx", ".murex", ".pp3", ".rtprofile", ".dtpreset",
        ".pvsm", ".vms", ".scptd", ".cbmc", ".ozn",
        ".lydrc", ".lylvs", ".lym", ".lyp",
        ".vlt", ".fzp", ".dpl", ".prjpcb", ".schdoc", ".pcbdoc",
        ".supp", ".secrules", ".ftrace",
        ".swc", ".p9", ".mace4",
        ".tracktionedit", ".bsk", ".xrni",
        ".slangp", ".glslp", ".cgp", ".remap", ".cht",
        ".zmapinfo", ".tnz",
        ".dmd", ".gmat", ".ork", ".fgfs",
        ".wps", ".njoy",
        ".lintian", ".firejail",
        ".emproject", ".dofile", ".rdo",
        ".uanodeset", ".ede",
        ".uil",
        ".rul", ".ams",
        ".mira", ".stl_ascii", ".fur",
        ".ucl", ".mog",
        ".rpsl", ".ckl",
        ".fm2", ".bk2", ".dtm", ".dosbox",
        ".vesta", ".nexml", ".3le",
        ".neomuttrc", ".sssd", ".pgbouncer", ".patroni", ".mycnf",
        ".pa", ".asoundrc", ".drm",
        ".gfs", ".moose", ".xcm",
        ".filters", ".uvproj",
        ".arpa", ".mlf",
        ".vrp", ".pdn", ".pbn",
        ".tdf", ".vwf", ".bsf",
        ".mhs", ".xco", ".pao",
        ".svrf", ".drf",
        ".inputactions", ".diag",
        ".monitrc", ".vsprops", ".ggr", ".vbr",
        ".phpt",
        ".gyb", ".mintfile",
        ".rd", ".rprofile", ".namespace",
        ".jbuilder", ".rabl", ".thor",
        ".psgi", ".ep", ".mason",
        ".cns", ".air",
        ".gcov", ".lcov", ".callgrind", ".cachegrind", ".massif", ".helgrind",
        ".jou", ".qucs",
        ".b3d", ".eng", ".wag",
        ".vifmrc", ".exrc", ".getmailrc", ".ocamlinit",
        ".p",
        ".tx", ".antlr", ".spoofax",
        ".cap",
        ".xsession", ".xprofile", ".xbindkeysrc", ".xscreensaver",
        ".snmp", ".mibs", ".smiv2",
        ".mm0", ".mm1",
        ".eliom", ".eliomi", ".ocp", ".ml4",
        ".fypp", ".fpp", ".cuf", ".hpf",
        ".ctp", ".builder", ".rjs",
        ".escript", ".sthlp", ".smcl",
        ".cvc", ".cvc4",
        ".ston", ".slate",
        ".gvy", ".gy", ".bloop",
        ".yap", ".kawa", ".rkts",
        ".nrrd", ".mhd", ".mha", ".dct",
        ".tera", ".askama", ".djhtml",
        ".in", ".make",
        ".pcb", ".drc", ".lvs", ".pex", ".rcx",
        ".rscript", ".rpres",
        ".xbel", ".sami",
        ".cson",
        ".jst",
        ".ali", ".adc",
        ".procmail", ".exim4",
        ".radare2", ".valgrind", ".pprof", ".prof",
        ".sha256", ".sha512", ".sha1", ".md5", ".b2sum",
        ".shotcut", ".openshot", ".zpj",
        ".cfn", ".cdk", ".pulumi", ".drizzle",
        ".eia", ".mpt", ".ncc",
        ".opencl", ".cuda", ".ebpf", ".wolfram", ".purescript",
        ".ppm", ".pgm", ".pbm", ".pnm",
        ".rej", ".orig",
        ".ver", ".abignore", ".expsym", ".syms",
        ".scat", ".cmsis", ".xtensa",
        ".outcar", ".chgcar", ".bands", ".kpts", ".dos",
        ".cron", ".anacron",
        ".hp", ".tix",
        ".gvf", ".m8", ".blast",
        ".ilasm", ".kasm", ".llvm",
        ".bazelversion", ".rust-version", ".version", ".narinfo",
        ".dqdimacs", ".maxsat", ".aiger",
        ".jgw", ".pgw",
        ".conv",
        ".g98", ".g03",
        ".terragrunt", ".paket", ".spago", ".vagrant",
        ".iec",
        ".csound",
        ".itch", ".ouch",
        ".mix", ".swiftpm",
        ".ph",
        ".f18", ".ftn",
        ".csx", ".vbnet",
        ".rktl", ".rktd", ".lpy",
        ".rv32", ".rv64", ".arm64", ".x64",
        ".cvc5", ".byacc",
        ".jsh", ".gant", ".spock", ".geb", ".grails",
        ".pharo", ".squeak",
        ".grbl", ".marlin", ".klipper",
        ".thymeleaf", ".kid", ".rocker",
        ".clc", ".dpcpp",
        ".c--",
        ".max", ".oct", ".pluto",
        ".ldap", ".oid",
        ".vfp", ".pll",
        ".elixir", ".wlt",
        ".pl6", ".rakutest",
        ".epp", ".salt", ".ansible",
        ".borgo", ".myr", ".chapel", ".sisal",
        ".nimcfg", ".foreman", ".systemd",
        ".contcar", ".turbomole",
        ".vhi", ".vha",
        ".pfam",
        ".gold", ".jf",
        ".cobol", ".itk",
        ".aafigure", ".mpx", ".changelog",
        ".cff", ".codemeta", ".bibtex",
        ".openapi", ".swagger", ".osv",
        ".xyce", ".kicad", ".pads",
        ".trelby", ".highland", ".sfen",
        ".aux", ".lof", ".lot", ".blg", ".ilg",
        ".xjc", ".ktm", ".jav",
        ".omp", ".acc", ".kokkos", ".raja",
        ".taichi", ".triton",
        ".kea", ".notmuch",
        ".stylex", ".play", ".rats",
        ".4", ".6", ".9",
        ".pod6", ".rakudoc", ".doxy", ".yard", ".jsdoc",
        ".folded", ".flamegraph", ".objdump", ".readelf", ".perf",
        ".hhp", ".hhc", ".hhk",
        ".i18n", ".l10n", ".bio", ".psv",
        ".theme", ".cursor",
        ".wx", ".altium", ".orcad", ".allegro",
        ".oai", ".marc", ".acn", ".acr",
        ".fwf", ".adv", ".sbx",
        ".plg", ".at", ".acausal", ".simulink",
        ".noir", ".reach", ".lll",
        ".webppl", ".church", ".anglican", ".hakaru", ".dice", ".psi",
        ".cafeobj", ".mozart",
        ".symvers", ".nl", ".osr",
        ".pascal", ".modula", ".smalltalk", ".ocaml", ".crystal", ".vlang", ".spitbol",
        ".mplus", ".limdep", ".nlogit", ".shazam",
        ".ed", ".caf", ".boron", ".iol",
        ".babashka", ".tvm", ".pymc", ".turing",
        ".id", ".singleassignment", ".sepia",
        ".aml", ".vv", ".eft",
        ".mksh", ".yash", ".es", ".elvish", ".nushell",
        ".wrap", ".fdb_latexmk", ".fls", ".biber", ".snm", ".vrb",
        ".cocoa5", ".giac", ".xwas",
        ".vsz", ".veusz", ".gnu",
        ".wannier", ".wout", ".amn", ".mmn", ".eig",
        ".doscar", ".procar", ".eigenval", ".xdatcar", ".oszicar",
        ".emn", ".emp", ".hyp",
        ".i386", ".amd64", ".vec",
        ".lo", ".autoinstall",
        ".nbo", ".elfcar", ".locpot",
        ".rustfmt", ".scalafmt", ".isort", ".mypy", ".ruff", ".condarc",
        ".asdl",
        ".ah2", ".kix",
        ".1p", ".3p", ".3pm", ".3tcl", ".3ssl", ".3curses", ".3x",
        ".basis", ".ecp", ".engrad", ".hess", ".g96",
        ".gmt", ".gmx", ".gct", ".codeml", ".haps",
        ".clixml", ".aip",
        ".dwt", ".lbi", ".edml",
        ".glg", ".brf", ".lai",
        ".can", ".inchikey",
        ".axd", ".legend", ".cnv",
        ".asan", ".tsan", ".ubsan", ".lsan", ".msan", ".memcheck",
        ".1m", ".3c", ".3f", ".3m", ".3n", ".3s", ".3t", ".5m", ".7d", ".7i", ".7m", ".7p", ".8m",
        ".dirs", ".docs", ".maildrop", ".editrc", ".hgrc", ".pdbrc", ".svnignore",
        ".miranda", ".hope", ".hop", ".ick", ".unl", ".blc",
        ".xdy", ".ipset", ".pxelinux", ".isolinux", ".extlinux", ".lang",
        ".fl", ".form", ".sp2",
        ".tc", ".bgp", ".ospf", ".cloud-init",
        ".clangd", ".ghidra", ".idapython", ".wmi",
        ".mnu", ".rh", ".plate", ".parslet",
        ".conda", ".pip", ".poetry", ".uv", ".hatch", ".pdm", ".rye", ".flit",
        ".rasi", ".dunstrc", ".picom", ".compton", ".i3config", ".swayconfig", ".openbox", ".fluxbox", ".icewm",
        ".hb", ".rua", ".psa", ".rsa", ".cua", ".medit",
        ".lut", ".sxml", ".bencode",
        ".txyz", ".hin", ".rsmi", ".nwc", ".qcout", ".gout",
        ".cdxj", ".surt", ".weechat", ".irssi", ".mutt", ".msmtprc", ".isyncrc", ".rsyncd",
        ".build", ".workspace", ".module", ".puppet", ".initramfs",
        ".services", ".protocols", ".applications", ".autostart", ".abook",
        ".isi", ".ciw", ".vcal", ".htgroups",
        ".iscas", ".aig", ".tek", ".rinex2", ".rinex3", ".dcb",
        ".pe", ".earley", ".underload", ".lazy", ".grass",
        ".w", ".web", ".cweb",
        ".redtt", ".cooltt", ".ctt", ".yacctt", ".arend", ".cedille",
        ".kbuild", ".pkg-plist", ".distinfo", ".dpatch", ".quilt", ".series", ".debhelper",
        ".parm7", ".inpcrd", ".rst7", ".prepi", ".prepc", ".mdout", ".mden", ".mdinfo", ".xsc", ".xst",
        ".vasprun", ".hkl", ".pcr", ".shelx", ".uxd", ".gsas", ".chi",
        ".aocv", ".pocv", ".lvf", ".tech", ".rsim", ".tmax", ".atpg", ".fdo", ".udo",
        ".resp", ".pz", ".pha", ".hypo", ".bln", ".vel",
        ".mt0", ".ms0", ".tr0", ".ac0", ".dc0", ".sw0", ".ic0", ".pa0", ".st0", ".lis",
        ".doku", ".trac", ".jlmd", ".texw", ".typst",
        ".jtl", ".f4m", ".krc", ".vermap", ".abidiff",
        ".wks", ".wic", ".tmac", ".tr", ".groffrc",
        ".8o", ".o8", ".octo", ".8080", ".8086", ".68000", ".subleq", ".xa65",
        ".fofn", ".pileup", ".mpileup", ".rfa",
        ".agl", ".lmt", ".xym", ".gtex", ".mus",
        ".eld", ".readline", ".ghostty",
        ".dtml", ".thyme",
        ".cafe", ".eventb", ".tra", ".lab", ".sta", ".rew",
        ".ccl", ".f06", ".f04", ".ensight", ".cse", ".trn",
        ".lir", ".sir", ".vir", ".wir", ".eir",
        ".ahdl", ".qws", ".netplan", ".networkd", ".bake",
        ".init", ".substvars", ".logcheck",
        ".cover", ".cov", ".jacoco", ".clover", ".cobertura", ".junit", ".xunit",
        ".sqlfluff", ".asdf",
        ".cp", ".mod2", ".equ", ".spc",
        ".s370", ".pan", ".skel",
        ".zellij", ".foot", ".screen", ".byobu", ".urxvt", ".pwsh", ".nvim",
        ".47", ".pyscf",
        ".vyxal", ".jelly", ".golfscript", ".cjam", ".05ab1e", ".matl", ".brachylog", ".rockstar",
        ".jenkins", ".tekton", ".argo", ".azure", ".husky", ".commitlint", ".eslint", ".prettier",
        ".nzb", ".synctex", ".forward", ".cyrus", ".security",
        ".tja", ".dwi", ".pms",
        ".xhb", ".peppol", ".bai", ".cii", ".zugferd",
        ".blacklist", ".autofs", ".boot", ".mtab",
        ".dns", ".bind9", ".pdns", ".ripd", ".isisd",
        ".soap", ".wannier90", ".qespresso", ".yambo", ".phonopy", ".cfour",
        ".ldjson", ".log",
        ".erc", ".spice3",
        ".webpack", ".rollup", ".vite", ".esbuild", ".babel", ".stylelint", ".grunt", ".gulp", ".parcel",
        ".gromacs", ".openmm", ".hoomd", ".dlpoly", ".gaussian", ".mrcc", ".bagel", ".octopus",
        ".lindenmayer", ".packrat", ".famitracker", ".magefile", ".whitespace",
        ".colorscheme", ".keytab", ".kateconfig", ".kateschema", ".kdevelop", ".katehlcolor",
        ".config", ".wprp", ".etw",
        ".sbnf", ".b4",
        ".ci",
        ".terraformignore", ".cspell", ".codespellrc", ".taplo", ".biome", ".oxlint", ".pytest", ".black", ".pre-commit",
        ".coqrc", ".agda-lib", ".leanpkg", ".lakefile", ".elpi", ".frama-c", ".hol4",
        ".ghci", ".hlint", ".stylish-haskell", ".fourmolu", ".ormolu",
        ".scalafix", ".metals", ".ocamlformat", ".opam-locked", ".utop",
        ".bprolog", ".swipl", ".ciao", ".xsb", ".sicstus",
        ".gprolog", ".scryer", ".trealla", ".minikanren", ".kanren",
        ".golangci", ".shellcheck", ".commitmsg", ".rvmrc", ".direnv", ".nix-shell",
        ".trivyignore", ".hadolintignore", ".yarnignore", ".netlifyignore", ".darcsignore", ".jjignore",
        ".usr", ".par", ".tecplot", ".ansys", ".fenics", ".dealii",
        ".openmolcas", ".gpaw", ".sprkkr", ".kkr", ".boltztrap", ".shengbte", ".alamode", ".phono3py",
        ".surrealql", ".edgedb", ".typeql", ".tql", ".ngql", ".rql",
        ".torrc", ".privoxy", ".i2pd", ".h2o", ".openresty", ".angie", ".cherokee",
        ".mergify", ".bors", ".coveralls", ".zuul", ".gocd", ".teamcity",
        ".bamboo", ".semaphore", ".hound", ".codacy", ".sonarcloud", ".lgtm",
        ".sextractor", ".galfit", ".fitsheader", ".casa", ".ephemeris",
        ".pyxplot", ".xmgrace", ".paraview", ".visit", ".ensight6",
        ".sxhkdrc", ".bspwmrc", ".twmrc", ".protobuf", ".fast",
        ".zephyr", ".board", ".shield", ".scatter",
        ".emacs", ".nvimrc", ".bash_profile", ".zprofile", ".zlogin", ".zlogout", ".hilbish",
        ".modulefile", ".lua-mod", ".pixi", ".winget", ".flatpak",
        ".plz", ".please", ".kompose", ".podman", ".pure",
        ".pdl", ".muse", ".txt2tags", ".pmwiki", ".moin", ".spartan",
        ".scroll", ".particles", ".luatex", ".xetex", ".metafont",
        ".g2o", ".toro",
        ".kaldi", ".scp", ".thrax", ".names", ".data", ".ud",
        ".openwrt", ".openocd", ".aide", ".ossec", ".opa", ".gatekeeper", ".goss", ".serverspec",
        ".cranelift", ".vcode", ".jbc", ".kir", ".lambda", ".anf", ".tac", ".essl",
        ".zen", ".xbase", ".fant", ".qef", ".tiled", ".tmb",
        ".mmix", ".mixal", ".lc3", ".spim", ".dlx", ".y86", ".ys",
        ".funge", ".sq", ".int",
        ".ccda", ".mismo", ".east-adl", ".mxsd",
        ".dagman", ".torque", ".tox", ".nox", ".invoke", ".doit",
        ".buck2", ".mlflow", ".kedro", ".prefect", ".dagster", ".flyte",
        ".ysld", ".css-sld", ".proj4", ".esri", ".avl", ".mid",
        ".qual", ".phd", ".fsa", ".sqn",
        ".sigstore", ".dsse", ".swid", ".minisig", ".b2",
        ".repart", ".sysupdate", ".oomd", ".homed", ".rpc", ".shells",
        ".dahlia", ".pipelinec", ".pymtl", ".rohd", ".kicad_fp",
        ".art", ".tnd", ".xb",
        ".vql", ".jql", ".zql", ".nql", ".luc", ".cvss",
        ".decl", ".scumm", ".agi",
        ".jbeam", ".fac", ".flt", ".pln",
        ".knitout", ".fold", ".val", ".vit", ".sm2d", ".smis", ".oripa",
        ".xd", ".ipuz", ".jpz", ".slc", ".sok", ".psn", ".xgid",
        ".alan", ".a3c",
        ".mrk", ".uslm", ".legalml", ".hbci",
        ".maa", ".oslo",
        ".ptp", ".dbus", ".routeros", ".pfsense", ".opnsense", ".ddwrt",
        ".czrc",
        ".eleventyignore", ".nowignore", ".ktlint", ".detekt", ".phpstan", ".psalm", ".pyright", ".clippy", ".zigmod",
        ".canvas", ".org_archive", ".wikitext", ".foswiki", ".tiddler",
        ".ld65", ".cfg65", ".i65", ".inc65", ".linker",
        ".geojsonl", ".ndgeojson", ".gpxx", ".geohash",
        ".odm", ".cdisc", ".proto2", ".yanger",
        ".esac", ".chord", ".ug", ".tux",
        ".aprepro", ".cub", ".projwfc", ".smarts",
        ".osimx", ".cor",
        ".lerna", ".nx", ".turbo", ".rush", ".pnpm", ".snowpack", ".dub",
        ".dump", ".emblx", ".dosage",
        ".gruntfile", ".gulpfile", ".jakefile", ".brew", ".mamba",
        ".dscript", ".mythic", ".kubejs", ".wtf",
        ".step21", ".ap203", ".ap214", ".ap242", ".cadquery", ".scad2",
        ".lsk", ".bsx",
        ".xrechnung", ".facturx", ".hl7v2", ".mt942", ".ynab",
        ".capec", ".cwe", ".cybox", ".mitre", ".tuf", ".notary",
        ".nuke", ".prproj", ".drp",
        ".encas", ".pvti", ".vtkjs",
        ".textx", ".javacc", ".parsimonious", ".pyparsing", ".chumsky", ".nom", ".winnow",
        ".xcix", ".xcassets", ".snap",
        ".hoc", ".nml2", ".kegg", ".traml",
        ".nmodl", ".hea", ".wfdb",
        ".flextext", ".lift", ".sfm",
        ".jsbsim", ".yasim", ".airfoil", ".xfoil", ".xfl", ".openrocket",
        ".ndk", ".nordic", ".sfile", ".wrf", ".roms", ".mitgcm", ".cesm", ".nemo",
        ".zemax", ".codev", ".lumerical", ".eznec", ".openrpc", ".legalruleml", ".nuprl", ".lambdaprolog",
        ".sy", ".smtlib", ".xcsp3", ".lp4",
        ".systemrdl", ".cheby", ".airhdl", ".xnf", ".vlib",
        ".endf", ".pendf", ".phits", ".openmc", ".tinker", ".apbs",
        ".bioc", ".pubtator", ".snomed", ".loinc", ".pdbx", ".cif2",
        ".bia", ".geoid", ".irr", ".openconfig", ".maec", ".attack",
        ".qps", ".osol", ".osrl", ".gdt",
        ".ms2", ".aim", ".sum", ".chg", ".cclib",
        ".gib", ".ngf", ".sdk", ".sdm", ".lurd", ".cfp",
        ".xer", ".oer", ".stabs", ".dwarf", ".din",
        ".show", ".esf", ".familyx", ".ahnen",
        ".tim", ".toa", ".eph",
        ".grdecl", ".modflow", ".hms", ".ras", ".tough", ".pqo",
        ".pnach", ".wch",
        ".nvm", ".colmap", ".bpw",
        ".ifo", ".awp", ".met",
        ".nqp", ".t6",
        ".imf", ".hbjson", ".wea", ".rdd", ".mdd", ".eio",
        ".isf", ".gse", ".gse2", ".fdsnxml",
        ".bulk", ".vlg", ".nvvm",
        ".cartocss", ".picaplus", ".unimarc", ".accurip",
        ".wai", ".wasi",
        ".typemap", ".darcspatch",
        ".interval_list", ".fai",
        ".nhdr", ".p01", ".g01", ".u01", ".f01", ".b01", ".c01",
        ".mt103", ".mt950", ".citeproc", ".eleventyignore", ".nowignore",
        ".caramel", ".alpaca", ".hamler", ".efene", ".purserl",
        ".blastxml", ".bnx", ".smap", ".pdbml", ".mcif", ".amos",
        ".pvtr", ".crx", ".sd", ".rgf",
        ".jshintrc", ".jscsrc", ".htmlhintrc", ".bowerrc", ".valgrindrc", ".splintrc", ".reek", ".solargraph",
        ".f83", ".parrot", ".moarvm", ".drd", ".projectile", ".dir-locals",
        ".cityjson", ".railml", ".openrail",
        ".gjc", ".zmt", ".cjson", ".gamout", ".nwout",
        ".gpff", ".mzidentml", ".uniprotxml", ".insd", ".gbwithparts",
        ".pitchtier", ".intensitytier", ".formant", ".penman", ".pfsx", ".vislcg3",
        ".veripb", ".nta", ".aldebaran", ".zshenv", ".bash_logout",
        ".lus", ".lustre", ".ept", ".zls", ".scade",
        ".ili", ".itf", ".xtf", ".sos", ".sosi",
        ".rttm", ".stm", ".ctm", ".uem", ".phn", ".wrd",
        ".lrx", ".t4x", ".pmscript", ".umr", ".drs", ".nif",
        ".bxml", ".ebm", ".hsail", ".sair", ".aterm", ".het",
        ".upl", ".aco", ".xeasy", ".cya", ".acqus", ".procs", ".peaks",
        ".witsml", ".prodml", ".resqml", ".gslib", ".rpt", ".esmf",
        ".ades", ".rwo", ".mpc", ".jpl", ".grf",
        ".trop", ".nme", ".cdo", ".xy", ".mdi", ".cpi",
        ".ackrc", ".sqliterc", ".octaverc", ".bcrc", ".tflint", ".mailrc",
        ".beagle", ".impute", ".phased", ".lgen", ".sample",
        ".sally", ".mcmt", ".larch", ".lcl", ".electrum", ".obj3", ".ab",
        ".conll12", ".ontonotes", ".auto", ".parg", ".arpabet", ".cex",
        ".quiltrc", ".lintianrc", ".sbuildrc", ".pbuilderrc", ".devscripts", ".dput", ".renviron",
        ".metricql", ".nrql", ".vax", ".spc700", ".cigar", ".hgvs",
        ".ccls", ".ctags", ".radare2rc", ".cgdbrc", ".globalrc", ".railsrc", ".aprc", ".verible",
        ".gbf", ".emblxml", ".interpro",
        ".nek5000", ".box", ".pvtm", ".fluent",
        ".citifile", ".bap", ".qsopt",
        ".vowpal", ".conll2000", ".conll2002", ".daisy",
        ".label", ".head", ".gii", ".gifti", ".afni",
        ".mrt", ".xspec", ".lc", ".gti", ".simbad",
        ".ignore", ".pyenv-version", ".rbenv-version", ".tfenv-version",
        ".tax", ".frama", ".isasl", ".kompile", ".raise",
        ".cscope", ".etags", ".simplecov", ".rubocop_todo", ".compile_flags",
    }
)
SUPPORTED_SKELETON_FILENAMES: frozenset[str] = frozenset(
    {
        "Makefile", "GNUmakefile", "makefile",
        "Dockerfile", "Containerfile",
        "meson.build", "meson_options.txt",
        "justfile", "Justfile",
        ".editorconfig", ".htaccess",
        "PKGBUILD",
        ".gitignore", ".gitattributes", ".dockerignore",
        ".terraformignore", ".codespellrc",
        ".ghci", ".ocamlformat", ".trivyignore", ".hadolintignore", ".yarnignore", ".netlifyignore", ".darcsignore", ".jjignore",
        ".torrc", ".sxhkdrc", ".bspwmrc", ".twmrc",
        ".emacs", ".nvimrc", ".bash_profile", ".zprofile", ".zlogin", ".zlogout",
        ".czrc",
        ".eleventyignore", ".nowignore",
        ".jshintrc", ".jscsrc", ".htmlhintrc", ".bowerrc", ".valgrindrc", ".splintrc", ".reek", ".solargraph",
        ".projectile", ".dir-locals",
        ".zshenv", ".bash_logout",
        ".ackrc", ".sqliterc", ".octaverc", ".bcrc", ".tflint", ".mailrc",
        ".quiltrc", ".lintianrc", ".sbuildrc", ".pbuilderrc", ".devscripts", ".dput", ".renviron", ".Renviron",
        ".ccls", ".ctags", ".radare2rc", ".cgdbrc", ".globalrc", ".railsrc", ".aprc", ".verible",
        ".label",
        ".ignore", ".pyenv-version", ".rbenv-version", ".tfenv-version",
        ".cscope", ".etags", ".simplecov", ".rubocop_todo", ".compile_flags",
        ".clang-format", ".clang-tidy", ".flake8", ".pylintrc",
        "Gemfile", "Rakefile", "Vagrantfile", "Brewfile", "Fastfile", "Procfile",
        ".npmrc", ".yarnrc", ".mailmap",
        ".eslintrc", ".prettierrc", ".babelrc", ".coveragerc",
        ".vimrc", ".bashrc", ".zshrc", ".gitconfig",
    }
)
MAX_SOURCE_BYTES = 2_000_000  # 2 MB safety ceiling per walked file (guards against minified bundles/DoS)
_SENSITIVE_NAMES = frozenset({".env", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"})
_SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx"})

_WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_COMMON_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "return", "self", "none",
    "true", "false", "def", "class", "import", "else", "elif", "not", "are", "was",
})
_TASK_STOP = _COMMON_STOP | frozenset({
    "add", "all", "any", "can", "did", "does", "fix", "get", "how", "its", "make", "new",
    "set", "should", "than", "then", "there", "use", "what", "when", "where", "which", "why",
    "will", "would", "into", "onto", "about", "code", "file", "files", "function", "method",
})
_IDENT_RX = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_IDENT_PARTS_RX = re.compile(r"_+|(?<=[a-z0-9])(?=[A-Z])")
_SUFFIXES = (("ies", "y"), ("ing", ""), ("ion", ""), ("ed", ""), ("es", ""), ("e", ""), ("s", ""))
_HEADING_RX = re.compile(r"^#{1,3}\s+\S")
_FENCE_RX = re.compile(r"^\s{0,3}(```|~~~)")
_SIG_MAX = 100
_TASK_FULL = 5  # with a task, the most entries shown in full for it
_NOVEL_FULL_KINDS = frozenset({"func", "async_func", "method", "class", "heading"})
_SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".prism_hub", "build", "dist", "target"})


@dataclass(frozen=True)
class SkeletonEvent:
    """One addressed entry of a skeleton: a statement, definition, method or section."""

    event_id: str          # e.g. "prism/hub.py::NodeBroker.add_node" or "README.md#install"
    path: str
    start_line: int        # 1-indexed inclusive
    end_line: int          # 1-indexed inclusive
    kind: str              # func | async_func | method | class | const | imports | doc | block | file | heading
    band: str              # one of prism.bands.SE_BIN_KEYS
    signature: str         # one line: the def/class line, a constant's first line, a heading + first line
    raw_tokens: int        # the entry's source lines
    stub_tokens: int       # its rendered stub line
    addr_tokens: int       # its rendered address line
    novelty_crest: float   # 0.0..1.0: lexical uniqueness / rare-word density
    section_progress: float  # 0.0..1.0 position within the file
    full_tokens: int = 0   # its rendered full form: address line plus source
    relative_tier: str = "mid"  # "high" | "mid" | "low" (set by assign_relative_tiers)
    body_terms: frozenset[str] = field(default=frozenset(), repr=False, compare=False)  # word stems of its source
    container_end_line: int = field(default=0, repr=False, compare=False)  # full closing line for split containers (C++ class/namespace/extern)


@dataclass(frozen=True)
class CompressedEvent:
    """A skeleton entry with the mode it is shown in."""

    event: SkeletonEvent
    mode: str              # "full" | "stub" | "addr"
    tokens_used: int       # tokens of its rendered form in that mode
    reason: str            # "sidechain_key" | "focus" | "neighbor_guard" | "task" | "multiband_fit" | "multiband_limit" | "sidechain_ducked"


@dataclass(frozen=True)
class CompressedSkeleton:
    """The entries with their modes, and the token budget they were fitted to.

    `raw_total_tokens` counts the entries' source lines; `compressed_total_tokens` counts their
    rendered forms. `render_skeleton` reports the exact count of the text it returns.
    """

    events: tuple[CompressedEvent, ...]
    raw_total_tokens: int
    compressed_total_tokens: int
    compression_ratio: float
    per_band_raw: Mapping[str, int]
    per_band_compressed: Mapping[str, int]
    sidechain_active: bool


@dataclass(frozen=True)
class HydratedSpan:
    """The exact source lines of one entry."""

    event_id: str
    path: str
    start_line: int
    end_line: int
    source: str
    tokens: int


def estimate_tokens(text: str) -> int:
    """Estimated tokens of `text`: UTF-8 bytes / 4, at least 1."""
    return max(1, round(len(text.encode("utf-8")) / 4.0))


def _novelty_crest(text: str) -> float:
    words = [w.lower() for w in _WORD_RX.findall(text) if w.lower() not in _COMMON_STOP]
    if not words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    long_ratio = sum(1 for w in words if len(w) >= 8) / len(words)
    return round(min(1.0, 0.65 * unique_ratio + 0.35 * long_ratio), 4)


def _path_has(words: set[str], keys: Sequence[str]) -> bool:
    """A path word matches a key exactly, or starts with it when the key has 4+ letters."""
    return any(w == k or (len(k) >= 4 and w.startswith(k)) for w in words for k in keys)


def infer_se_band(path: str, *, kind: str = "", signature: str = "") -> str:
    """The band of an entry, from the words of its file's path (and a dataclass/router signature)."""
    low = path.replace("\\", "/").lower()
    parts = low.split("/")
    words = set(re.split(r"[^a-z0-9]+", low)) - {""}
    sig_low = signature.lower()
    if low.endswith((".md", ".markdown")):
        if _path_has(words, ("deploy", "infra", "ci", "devops")):
            return "DEVOPS"
        if _path_has(words, ("backlog", "process", "agreement", "agents", "skill")):
            return "PROCESS"
        if _path_has(words, ("frontend", "design", "ui")):
            return "INTERACTION"
        return "ARCH"
    if low.endswith(".sql"):
        return "TYPES"
    name = parts[-1]
    is_test = (
        name.startswith("test_")
        or name.endswith((
            "_test.py", "_test.rs", "_test.cpp", "_test.cc", "_test.h", "_test.hpp",
            ".test.ts", ".test.tsx", ".test.js", ".test.mjs", ".spec.ts", ".spec.tsx", ".spec.js", ".spec.mjs",
        ))
        or any(p in ("tests", "test", "__tests__") for p in parts[:-1])
    )
    if is_test:
        return "INTEGRATION" if _path_has(words, ("e2e", "smoke", "integration")) else "UNIT"
    if _path_has(words, ("schema", "types", "contract", "protocol")) or "dataclass" in sig_low:
        return "TYPES"
    if _path_has(words, ("router", "route", "endpoint", "openapi")) or "@router." in sig_low:
        return "CONTRACT"
    dirs = set(parts[:-1])
    if dirs & {"ui", "web", "frontend"} or low.endswith((".tsx", ".jsx")):
        return "VIEW"
    if dirs & {"api", "server", "bin"}:
        return "CONTROLLER"
    return "MODEL"


# ------------------------------------------------------------------ extraction


def _render_head(ev: SkeletonEvent, mode: str, position_independent: bool = False) -> str:
    """The line an entry renders as in `mode`, without the source of a full entry.

    `position_independent` (7-Zip BCJ style): a `stub` / `addr` line drops its `(Lstart-Lend)`, so it
    is anchored by its symbol alone and stays byte-identical when lines move above it.
    """
    if position_independent and mode in ("stub", "addr"):
        head = f"[{ev.band}:{mode}] {ev.event_id}"
    else:
        head = f"[{ev.band}:{mode}] {ev.event_id} (L{ev.start_line}-L{ev.end_line})"
    return f"{head}: {ev.signature}" if mode == "stub" and ev.signature else head


def _make_event(
    path: str,
    eid: str,
    kind: str,
    start: int,
    end: int,
    sig: str,
    lines: Sequence[str],
    band: str | None,
    *,
    container_end_line: int = 0,
) -> SkeletonEvent:
    body = "\n".join(lines[start - 1 : end])
    ev = SkeletonEvent(
        event_id=eid,
        path=path,
        start_line=start,
        end_line=end,
        kind=kind,
        band=band or infer_se_band(path, kind=kind, signature=sig),
        signature=sig,
        raw_tokens=estimate_tokens(body),
        stub_tokens=0,
        addr_tokens=0,
        novelty_crest=_novelty_crest(body),
        section_progress=round((start - 1) / max(1, len(lines)), 3),
        body_terms=frozenset(_terms(body)),
        container_end_line=container_end_line,
    )
    return replace(
        ev,
        stub_tokens=estimate_tokens(_render_head(ev, "stub")),
        addr_tokens=estimate_tokens(_render_head(ev, "addr")),
        full_tokens=estimate_tokens(f"\n{_render_head(ev, 'full')}\n{body}"),
    )


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _SIG_MAX else text[: _SIG_MAX - 3] + "..."


def _first_line(node: ast.stmt, lines: Sequence[str]) -> str:
    first = lines[node.lineno - 1].strip()
    more = node.end_lineno is not None and node.end_lineno > node.lineno
    return _clip(first + (" ..." if more else ""))


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) else None
    if not doc or not doc.strip():
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first[:96] + ("..." if len(first) > 96 else "")


def _span_start(node: ast.stmt, lines: Sequence[str], floor: int = 0) -> int:
    """First line of a statement: its decorators, then the comment lines directly above it.

    It never reaches line `floor` (the end of the statement before), so spans never overlap.
    """
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", ())])
    while start - 1 > floor and lines[start - 2].strip().startswith("#"):
        start -= 1
    return start


def _def_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    sig = f"{decs + ' ' if decs else ''}{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}def {node.name}({ast.unparse(node.args)}){ret}"
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _class_signature(node: ast.ClassDef) -> str:
    decs = " ".join(f"@{ast.unparse(d)}" for d in node.decorator_list)
    bases = [ast.unparse(b) for b in node.bases] + [ast.unparse(k) for k in node.keywords]
    sig = f"{decs + ' ' if decs else ''}class {node.name}" + (f"({', '.join(bases)})" if bases else "")
    doc = _first_doc_line(node)
    return sig + (f"  # {doc}" if doc else "")


def _is_docstring(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def _statement_events(
    body: Sequence[ast.stmt], path: str, lines: Sequence[str], band: str | None, prefix: str = "", floor: int = 0,
) -> list[SkeletonEvent]:
    """One entry per statement of `body` (imports grouped); a class adds one entry per member."""
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def add(name: str, kind: str, start: int, end: int, sig: str) -> str:
        eid = f"{path}::{prefix}{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(_make_event(path, eid, kind, start, end, sig, lines, band))
        return eid

    i = 0
    while i < len(body):
        node = body[i]
        start, end = _span_start(node, lines, floor), int(node.end_lineno or node.lineno)
        if start <= floor:
            if end <= floor:
                i += 1
                continue
            start = floor + 1
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            j = i
            while j + 1 < len(body) and isinstance(body[j + 1], (ast.Import, ast.ImportFrom)):
                j += 1
            mods: list[str] = []
            for imp in body[i : j + 1]:
                if isinstance(imp, ast.Import):
                    mods.extend(a.name for a in imp.names)
                else:
                    mods.append("." * imp.level + (imp.module or ""))
            floor = int(body[j].end_lineno or body[j].lineno)
            add("imports", "imports", start, floor, _clip("imports: " + ", ".join(dict.fromkeys(mods))))
            i = j + 1
            continue
        i += 1
        floor = end
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if prefix else ("async_func" if isinstance(node, ast.AsyncFunctionDef) else "func")
            add(node.name, kind, start, end, _def_signature(node))
        elif isinstance(node, ast.ClassDef):
            members = [m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            head_end, first, member_floor = end, 0, node.lineno
            if members:
                first = node.body.index(members[0])
                if first:
                    member_floor = int(node.body[first - 1].end_lineno or node.body[first - 1].lineno)
                head_end = max(start, _span_start(members[0], lines, member_floor) - 1)
                while head_end > start and not lines[head_end - 1].strip():
                    head_end -= 1
                member_floor = max(member_floor, head_end)
            cls_id = add(node.name, "class", start, head_end, _class_signature(node))
            if members:
                name = cls_id.split("::", 1)[1]
                events.extend(_statement_events(node.body[first:], path, lines, band, prefix=f"{name}.", floor=member_floor))
        elif not prefix and node is body[0] and _is_docstring(node):
            doc = ast.get_docstring(ast.Module(body=[node], type_ignores=[])) or ""
            add("__doc__", "doc", start, end, _clip(doc.strip().splitlines()[0] if doc.strip() else '"""'))
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = list(node.targets) if isinstance(node, ast.Assign) else [node.target]
            # Coalesce semicolon-separated same-line assignments (`A = 1; B = 2`) into one disjoint span
            while i < len(body) and isinstance(body[i], (ast.Assign, ast.AnnAssign, ast.AugAssign)) and body[i].lineno <= end:
                nxt = body[i]
                targets.extend(nxt.targets if isinstance(nxt, ast.Assign) else [nxt.target])
                end = max(end, int(nxt.end_lineno or nxt.lineno))
                i += 1
            floor = end
            add(", ".join(ast.unparse(t).strip("()") for t in targets), "const", start, end, _first_line(node, lines))
        elif isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
            add("__main__", "block", start, end, _first_line(node, lines))
        else:
            add(f"{type(node).__name__.lower()}@L{node.lineno}", "block", start, end, _first_line(node, lines))
    return events


def _split_lines_lf(source: str) -> list[str]:
    """Split on real line breaks (\\r\\n, \\n, \\r) ONLY so ast.parse() line numbers stay
    synchronized even when string literals contain Unicode U+2028/U+2029/U+000C."""
    if not source:
        return []
    norm = source.replace("\r\n", "\n").replace("\r", "\n")
    if norm.endswith("\n"):
        norm = norm[:-1]
    return norm.split("\n")


def extract_python_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per top-level statement of a Python file, plus one per method of each class.

    A file that does not parse becomes a single `path::__file__` entry covering all of it.
    """
    lines = _split_lines_lf(source)
    if not lines:
        return ()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        msg = getattr(exc, "msg", None) or str(exc)
        lineno = getattr(exc, "lineno", None)
        sig = f"(not parsed: {msg} at line {lineno})" if lineno else f"(not parsed: {msg})"
        return (_make_event(path, f"{path}::__file__", "file", 1, len(lines), sig, lines, band),)
    evs = tuple(_statement_events(tree.body, path, lines, band))
    if not evs:
        nonblank = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if nonblank:
            first_ln = lines[nonblank[0]].strip()
            return (_make_event(path, f"{path}::__comments__", "doc", nonblank[0] + 1, nonblank[-1] + 1, _clip(first_ln), lines, band),)
    return evs


def _fence_free(lines: Sequence[str]) -> Iterator[tuple[int, str]]:
    """(index, line) for lines outside fenced code blocks; fence lines themselves are skipped."""
    fence: str | None = None
    for i, ln in enumerate(lines):
        m = _FENCE_RX.match(ln)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
            continue
        if fence is None:
            yield i, ln


def extract_markdown_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per Markdown section (`#` to `###`, ignoring fenced code), plus any text before the first."""
    lines = source.splitlines()
    if not lines:
        return ()
    sections = [(i + 1, ln.strip()) for i, ln in _fence_free(lines) if _HEADING_RX.match(ln)]
    first_heading = sections[0][0] if sections else len(lines) + 1
    if first_heading > 1 and any(ln.strip() for ln in lines[: first_heading - 1]):
        sections.insert(0, (1, ""))

    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    for idx, (start, hdr) in enumerate(sections):
        end = sections[idx + 1][0] - 1 if idx + 1 < len(sections) else len(lines)
        body = lines[start:end] if hdr else lines[start - 1 : end]
        prose = [ln.strip() for _, ln in _fence_free(body) if ln.strip() and not ln.strip().startswith(("#", "|"))]
        contour = _clip(prose[0]) if prose else ""
        slug = re.sub(r"[^a-z0-9]+", "-", hdr.lstrip("#").lower()).strip("-") if hdr else "preamble"
        slug = slug or f"s{idx + 1}"
        eid, n = f"{path}#{slug}", 2
        while eid in seen:
            eid, n = f"{path}#{slug}-{n}", n + 1
        seen.add(eid)
        sig = (f"{hdr} — {contour}" if contour else hdr) if hdr else (contour or "(text before the first heading)")
        events.append(_make_event(path, eid, "heading", start, end, sig, lines, band))
    return tuple(events)


def _find_brace_block_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a brace-delimited block starting at 0-based `start_idx`."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        code = lines[idx].split("//", 1)[0]
        for ch in code:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if not seen_open and code.rstrip().endswith(";"):
            return idx + 1
    return len(lines)


_TS_DECL_RX = re.compile(
    r"^(?:export\s+(?:default\s+|=\s*)?|(?:module\.)?exports\s*=\s*)?"
    r"(?:declare\s+)?"
    r"(?:(async)\s+)?"
    r"(?:abstract\s+)?"
    r"(function|class|namespace|interface|type|const\s+enum|enum|const|let|var)(?:\s*\*\s*|\s+)"
    r"([A-Za-z_$][A-Za-z0-9_$]*)"
)
_TS_IMPORT_RX = re.compile(r"^(?:import(?:\s+type\b|\s*[{*]|\s+[A-Za-z_$]|\s*[\"'])|goog\.(?:provide|require|module)\s*\()")
_TS_IMPORT_FROM_RX = re.compile(r"""(?:from\s*|import\s*|goog\.(?:provide|require|module)\s*\(\s*)["']([^"']+)["']""")
_TS_ANON_DEFAULT_RX = re.compile(r"^export\s+default\s*(?:[\{\[\(]|new\b|[A-Za-z_$])")
_TS_AMBIENT_RX = re.compile(r"^declare\s+(?:(global)|module\s+[\"']([^\"']+)[\"']|module\s+([A-Za-z_$][A-Za-z0-9_$.]*))\s*\{")
_TS_SUITE_RX = re.compile(
    r"^(describe|suite|context|test|it|beforeEach|afterEach|beforeAll|afterAll|"
    r"Given|When|Then|And|But|Before|After|BeforeAll|AfterAll|BeforeStep|AfterStep|defineStep)"
    r"(?:\.(?:only|skip|each|concurrent|todo|runIf|skipIf))*\s*\("
)
_TS_NS_ASSIGN_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:(async)\s+)?(?:(class|function)\b|(?:<[^>]*>\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*(?::[^=]+)?=>)"
)
_TS_NS_ASSIGN_HEAD_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:async\s*)?(?:\(|<|$)"
)
_TS_IIFE_OR_CALL_RX = re.compile(
    r"^(?:(?:(?:void|await)\s+|[!;~+-]\s*)?\(\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>)|angular\.module\s*\(|\$\s*\()"
)
_TS_CALL_BLOCK_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*)\s*(?:\(|$)"
)
_TS_REGEX_PRECEDERS = frozenset({
    "", "(", "[", "{", ",", ";", ":", "=", "!", "?", "&", "|", "^", "~",
    "+", "-", "*", "%", ">", "=>", "return", "case", "throw", "in", "of",
    "typeof", "void", "delete", "await", "yield", "else", "do",
})
_TS_RETURN_TYPE_BRACE_PRECEDERS = frozenset({":", "|", "&", "<", ",", "(", "[", "=>", "extends", "?"})
_TS_CONTINUATION_TAIL = frozenset({"=", "=>", "+", "-", "*", "/", "?", ":", "|", "&", ",", ".", "(", "{", "[", "<"})
_TS_CONTINUATION_LEAD = (".", "?", ":", "|", "&", "=>", ")", "}", "]", ">")


def _ts_clean_comment_line(text: str) -> str:
    """First meaningful prose line inside a TS/JS comment block."""
    for raw in text.splitlines():
        s = raw.strip()
        for pfx in ("/**", "/*", "*/", "//", "*"):
            if s.startswith(pfx):
                s = s[len(pfx) :].strip()
        if s.endswith("*/"):
            s = s[:-2].strip()
        if s and not set(s) <= {"-", "=", "*", "/", "_"}:
            return s
    return ""


def _ts_scan_tokens(lines: Sequence[str], start_idx: int) -> Iterator[tuple[int, str]]:
    """Linear-time, string/comment/template-literal-safe token stream for TS/TSX/JS/JSX.

    Yields ``(line_idx, tok)`` for structural delimiters, operators, and words.
    Template literals (including nested ``${...}`` interpolations), ``//`` and ``/* */``
    comments, quoted strings (ignoring English apostrophes in JSX prose), and single-line
    regex literals are skipped so inner braces never corrupt declaration spans.
    """
    in_block_comment = False
    in_template = False
    tpl_brace_stack: list[int] = []
    tpl_inner_depth = 0
    prev_tok = ""

    for li in range(start_idx, len(lines)):
        ln = lines[li]
        n = len(ln)
        pos = 0
        while pos < n:
            if in_block_comment:
                end_c = ln.find("*/", pos)
                if end_c == -1:
                    break
                in_block_comment = False
                pos = end_c + 2
                continue

            if in_template:
                ch = ln[pos]
                if ch == "\\" and pos + 1 < n:
                    pos += 2
                    continue
                if ch == "`":
                    in_template = False
                    if not tpl_brace_stack:
                        yield li, "`"
                    prev_tok = "`"
                    pos += 1
                    continue
                if ch == "$" and pos + 1 < n and ln[pos + 1] == "{":
                    tpl_brace_stack.append(tpl_inner_depth)
                    tpl_inner_depth += 1
                    in_template = False
                    prev_tok = "${"
                    pos += 2
                    continue
                pos += 1
                continue

            ch = ln[pos]
            if ch in " \t\r":
                pos += 1
                continue

            # Line comment //
            if ch == "/" and pos + 1 < n and ln[pos + 1] == "/":
                break

            # Block comment /* ... */
            if ch == "/" and pos + 1 < n and ln[pos + 1] == "*":
                end_c = ln.find("*/", pos + 2)
                if end_c == -1:
                    in_block_comment = True
                    break
                pos = end_c + 2
                continue

            # Template literal `...`
            if ch == "`":
                in_template = True
                if not tpl_brace_stack:
                    yield li, "`"
                pos += 1
                continue

            # Double-quoted string "..."
            if ch == '"':
                pos += 1
                while pos < n:
                    if ln[pos] == "\\" and pos + 1 < n:
                        pos += 2
                        continue
                    if ln[pos] == '"':
                        pos += 1
                        break
                    pos += 1
                if not tpl_brace_stack:
                    yield li, "STR"
                prev_tok = '"'
                continue

            # Single-quoted string '...' (skip English apostrophes in JSX prose like today's)
            if ch == "'" and not (pos > 0 and ln[pos - 1].isalnum()):
                pos += 1
                while pos < n:
                    if ln[pos] == "\\" and pos + 1 < n:
                        pos += 2
                        continue
                    if ln[pos] == "'":
                        pos += 1
                        break
                    pos += 1
                if not tpl_brace_stack:
                    yield li, "STR"
                prev_tok = "'"
                continue

            # Single-line regex literal /.../flags (never triggered after `<` so `</tag>` stays intact)
            if ch == "/" and prev_tok in _TS_REGEX_PRECEDERS:
                scan = pos + 1
                in_cc = False
                found_end = -1
                while scan < n:
                    rc = ln[scan]
                    if rc == "\\" and scan + 1 < n:
                        scan += 2
                        continue
                    if rc == "[" and not in_cc:
                        in_cc = True
                    elif rc == "]" and in_cc:
                        in_cc = False
                    elif rc == "/" and not in_cc:
                        found_end = scan
                        break
                    scan += 1
                if found_end != -1:
                    pos = found_end + 1
                    while pos < n and ln[pos].isalpha():
                        pos += 1
                    if not tpl_brace_stack:
                        yield li, "REGEX"
                    prev_tok = "/"
                    continue

            # Track braces inside active template ${...} interpolations privately
            if tpl_brace_stack:
                if ch == "{":
                    tpl_inner_depth += 1
                    prev_tok = "{"
                    pos += 1
                    continue
                if ch == "}":
                    tpl_inner_depth -= 1
                    if tpl_inner_depth == tpl_brace_stack[-1]:
                        tpl_brace_stack.pop()
                        in_template = True
                    prev_tok = "}"
                    pos += 1
                    continue

            # Arrow token `=>` (kept whole so `>` never closes generic `<`)
            if ch == "=" and pos + 1 < n and ln[pos + 1] == ">":
                yield li, "=>"
                prev_tok = "=>"
                pos += 2
                continue

            # Identifiers / keywords
            if ch.isalpha() or ch in ("_", "$"):
                end_id = pos + 1
                while end_id < n and (ln[end_id].isalnum() or ln[end_id] in ("_", "$")):
                    end_id += 1
                word = ln[pos:end_id]
                yield li, word
                prev_tok = word
                pos = end_id
                continue

            # Numeric literals (0, 1.5, 0xff, 1_000n) — yield so ASI sees a value after `|`/`=`/`+`
            if ch.isdigit():
                end_num = pos + 1
                while end_num < n and (ln[end_num].isalnum() or ln[end_num] in ("_", ".")):
                    end_num += 1
                if not tpl_brace_stack:
                    yield li, "NUM"
                prev_tok = "NUM"
                pos = end_num
                continue

            # Single-char structural punctuation
            if ch in "{}()[];:=<>,|&?.+-*%!^~":
                yield li, ch
                prev_tok = ch
            pos += 1


def _ts_decorator_end(lines: Sequence[str], start_idx: int) -> int:
    """Return 1-based inclusive end line of a top-level TS decorator (`@Dec` or `@Dec(...)`)."""
    depth = 0
    seen_open = False
    for li, tok in _ts_scan_tokens(lines, start_idx):
        if not seen_open and li > start_idx:
            return start_idx + 1
        if tok == "(":
            seen_open = True
            depth += 1
        elif tok == ")" and seen_open:
            depth -= 1
            if depth <= 0:
                return li + 1
    return start_idx + 1


def _ts_find_decl_end(lines: Sequence[str], start_idx: int, kw: str) -> int:
    """Find 1-based inclusive end line for a top-level TS/TSX/JS/JSX declaration."""
    tok_iter = _ts_scan_tokens(lines, start_idx)

    def _match_balanced(open_ch: str, close_ch: str, initial_line: int) -> int:
        depth = 1
        last_li = initial_line
        for li, tok in tok_iter:
            last_li = li
            if tok == open_ch:
                depth += 1
            elif tok == close_ch:
                depth -= 1
                if depth <= 0:
                    return li + 1
        return len(lines)

    if kw == "function":
        # 1. Advance to parameter list `(`, skipping optional generic `<...>` (and braces inside it)
        angle_depth = 0
        found_paren = False
        for li, tok in tok_iter:
            if tok == "<":
                angle_depth += 1
            elif tok == ">" and angle_depth > 0:
                angle_depth -= 1
            elif tok == "(" and angle_depth == 0:
                found_paren = True
                _match_balanced("(", ")", li)
                break
            elif tok == ";" and angle_depth == 0:
                return li + 1
        if not found_paren:
            return start_idx + 1

        # 2. Scan optional return type `: ...` until body `{` or ambient `;`
        in_return_type = False
        prev_sig = ")"
        paren_d = bracket_d = angle_d = 0
        for li, tok in tok_iter:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == ";" and prev_sig != "":
                    return li + 1
                if tok == ":" and not in_return_type:
                    in_return_type = True
                elif tok == "{":
                    if in_return_type and prev_sig in _TS_RETURN_TYPE_BRACE_PRECEDERS:
                        # Inline object type inside return annotation (`: { a: number } {`)
                        _match_balanced("{", "}", li)
                        prev_sig = "}"
                        continue
                    return _match_balanced("{", "}", li)
            prev_sig = tok
        return len(lines)

    if kw in ("class", "namespace", "interface", "enum"):
        paren_d = bracket_d = angle_d = 0
        for li, tok in tok_iter:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == ";":
                    return li + 1
                if tok == "{":
                    return _match_balanced("{", "}", li)
        return len(lines)

    # `type`, `const`, `let`: scan past top-level `=` (skipping typed annotations before `=`)
    # then track balanced delimiters to `;` or clean ASI line boundary.
    seen_eq = kw == "call"
    paren_d = brace_d = bracket_d = angle_d = 0
    in_tpl = False
    saw_value_tok = False
    awaiting_class_body = False
    last_li = start_idx
    last_tok = ""
    closed_top_block = False

    def _next_nonblank_starts_continuation(line_idx: int) -> bool:
        for k in range(line_idx + 1, len(lines)):
            s = lines[k].strip()
            if not s:
                continue
            return s.startswith(_TS_CONTINUATION_LEAD)
        return False

    for li, tok in tok_iter:
        # Check ASI boundary when advancing to a new line after a complete statement
        if (
            li > last_li
            and (
                (seen_eq and saw_value_tok)
                or (kw == "let" and not seen_eq and tok != "=")
            )
            and paren_d == 0
            and brace_d == 0
            and bracket_d == 0
            and angle_d == 0
            and not in_tpl
            and not awaiting_class_body
            and last_tok not in _TS_CONTINUATION_TAIL
            and (closed_top_block or not lines[li].startswith((" ", "\t")))
            and tok not in _TS_CONTINUATION_LEAD
        ):
            return last_li + 1

        closed_top_block = False
        if tok == "`":
            if seen_eq:
                saw_value_tok = True
            in_tpl = not in_tpl
            if not in_tpl and paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                closed_top_block = True
            last_li = li
            last_tok = tok
            continue
        if not seen_eq:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "{":
                brace_d += 1
            elif tok == "}" and brace_d > 0:
                brace_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == "=":
                    seen_eq = True
                elif tok == ";":
                    return li + 1
        else:
            if not saw_value_tok and tok == "class" and paren_d == 0 and brace_d == 0 and bracket_d == 0:
                awaiting_class_body = True
            elif awaiting_class_body and tok == "{" and paren_d == 0 and brace_d == 0 and bracket_d == 0:
                awaiting_class_body = False
            saw_value_tok = True
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif tok == "{":
                brace_d += 1
            elif tok == "}" and brace_d > 0:
                brace_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif kw == "type" and tok == "<":
                angle_d += 1
            elif kw == "type" and tok == ">" and angle_d > 0:
                angle_d -= 1
            elif tok == ";" and paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                return li + 1

        last_li = li
        last_tok = tok

    return last_li + 1


def _ts_import_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a top-level TS/JS import statement."""
    brace_d = 0
    for li in range(start_idx, len(lines)):
        ln = lines[li]
        code = ln.split("//", 1)[0]
        for ch in code:
            if ch == "{":
                brace_d += 1
            elif ch == "}":
                brace_d = max(0, brace_d - 1)
        stripped = code.rstrip()
        if brace_d == 0 and (stripped.endswith(";") or _TS_IMPORT_FROM_RX.search(stripped)):
            return li + 1
    return start_idx + 1


def _ts_extract_obj_methods(
    lines: Sequence[str],
    start_idx: int,
    end_line: int,
) -> list[tuple[int, int, str, str, str]]:
    """Unpack top-level TS/JS method-object literals (`export const api = { fn: (...) => ... }`).

    Returns ``[(start_1b, end_1b, prop_name, kind, sig_line), ...]`` ONLY when the
    declaration opens an object literal containing >= 3 depth-1 function/method
    properties; otherwise returns ``[]`` so pure data lookup tables stay untouched.
    """
    tok_iter = _ts_scan_tokens(lines, start_idx)
    seen_eq = False
    open_brace_li: int | None = None
    pre_depth = 0
    angle_depth = 0
    prev_tok = ""
    for li, tok in tok_iter:
        if li >= end_line:
            return []
        if not seen_eq:
            if tok in ("(", "[", "{"):
                pre_depth += 1
            elif tok in (")", "]", "}") and pre_depth > 0:
                pre_depth -= 1
            elif tok == "=" and pre_depth == 0:
                seen_eq = True
                prev_tok = "="
            elif tok == ";" and pre_depth == 0:
                return []
            continue
        if li > start_idx + 6:
            return []
        if tok == "<":
            angle_depth += 1
            prev_tok = tok
            continue
        if tok == ">" and angle_depth > 0:
            angle_depth -= 1
            prev_tok = tok
            continue
        if angle_depth > 0:
            prev_tok = tok
            continue
        if tok == "{":
            if prev_tok in ("=", "(", ","):
                open_brace_li = li
                break
            return []
        if tok in ("[", ";"):
            return []
        prev_tok = tok
    if open_brace_li is None:
        return []

    brace = 1
    paren = 0
    brack = 0
    cur_start: int | None = None
    cur_end: int = open_brace_li
    cur_toks: list[str] = []
    raw_props: list[tuple[int, int, list[str]]] = []

    def _flush() -> None:
        nonlocal cur_start, cur_end, cur_toks
        if cur_start is not None and cur_toks:
            raw_props.append((cur_start, cur_end, cur_toks))
        cur_start = None
        cur_toks = []

    for li, tok in tok_iter:
        if li >= end_line:
            break
        if brace == 1 and paren == 0 and brack == 0:
            if tok == "}":
                _flush()
                brace = 0
                break
            if tok == ",":
                cur_end = li
                _flush()
                continue
        if cur_start is None and tok not in ("}", ","):
            cur_start = li
        if cur_start is not None:
            cur_end = li
            if len(cur_toks) < 64:
                cur_toks.append(tok)
        if tok == "{":
            brace += 1
        elif tok == "}":
            brace -= 1
            if brace <= 0:
                _flush()
                break
        elif tok == "(":
            paren += 1
        elif tok == ")":
            paren = max(0, paren - 1)
        elif tok == "[":
            brack += 1
        elif tok == "]":
            brack = max(0, brack - 1)

    _skip_kw = frozenset({"if", "for", "while", "switch", "catch", "return", "throw", "new", "typeof", "void"})

    def _is_id(t: str) -> bool:
        return bool(t) and (t[0].isalpha() or t[0] in ("_", "$")) and t not in ("STR", "NUM", "REGEX")

    parsed: list[tuple[int, int, str, str, str]] = []
    method_cnt = 0
    for s_li, e_li, toks in raw_props:
        if not toks or s_li <= open_brace_li:
            continue
        prop_name = ""
        kind = "const"
        if len(toks) >= 3 and _is_id(toks[0]) and toks[1] == ":":
            prop_name = toks[0]
            rhs = toks[2:]
            is_async = bool(rhs and rhs[0] == "async")
            r = rhs[1:] if is_async else rhs
            if r and (
                r[0] == "function"
                or (r[0] in ("(", "<") and "=>" in r)
                or (len(r) >= 2 and _is_id(r[0]) and r[1] == "=>")
            ):
                kind = "async_func" if is_async else "func"
                method_cnt += 1
        else:
            idx0 = 0
            is_async = False
            if toks[0] == "async" and len(toks) >= 3:
                is_async = True
                idx0 = 1
            elif toks[0] in ("get", "set") and len(toks) >= 3 and _is_id(toks[1]):
                idx0 = 1
            if idx0 < len(toks) and _is_id(toks[idx0]) and toks[idx0] not in _skip_kw:
                rest = toks[idx0 + 1 :]
                if rest and rest[0] in ("(", "<") and "{" in rest:
                    prop_name = toks[idx0]
                    kind = "async_func" if is_async else "func"
                    method_cnt += 1
        if not prop_name:
            continue
        s1, e1 = s_li + 1, min(end_line, e_li + 1)
        if parsed and s1 <= parsed[-1][1]:
            # Same-line sibling property: extend previous span to preserve strict disjointness
            prev = parsed[-1]
            parsed[-1] = (prev[0], max(prev[1], e1), prev[2], prev[3], prev[4])
            continue
        parsed.append((s1, e1, prop_name, kind, lines[s_li].strip()))

    if method_cnt < 3 or not parsed:
        return []
    return parsed


def extract_ts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level imports, module doc, functions, components, classes, interfaces & types from TS/TSX/JS/JSX."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    floor = 0
    seen_code_decl = False
    pending_dec_start: int | None = None
    i = 0

    def _add(
        name: str,
        kind: str,
        start: int,
        end: int,
        sig: str,
        ev_band: str | None = None,
        *,
        container_end_line: int = 0,
    ) -> None:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(
            _make_event(
                path,
                eid,
                kind,
                start,
                end,
                sig,
                lines,
                ev_band,
                container_end_line=container_end_line,
            )
        )

    def _attached_comment_start(decl_idx: int, min_line: int) -> tuple[int, str]:
        """Include immediately preceding standalone `//` or `/* ... */` comment lines."""
        cur = decl_idx  # 0-based
        doc_lines: list[str] = []
        while cur > min_line:
            prev = lines[cur - 1].strip()
            if not prev:
                break
            if prev.startswith("//"):
                doc_lines.append(lines[cur - 1])
                cur -= 1
                continue
            if prev.endswith("*/"):
                k = cur - 1
                while k >= min_line and "/*" not in lines[k]:
                    k -= 1
                if k >= min_line and lines[k].lstrip().startswith("/*"):
                    doc_lines.extend(reversed(lines[k:cur]))
                    cur = k
                    continue
            break
        doc = _ts_clean_comment_line("\n".join(reversed(doc_lines))) if doc_lines else ""
        return cur + 1, doc

    while i < len(lines):
        raw_ln = lines[i]
        stripped = raw_ln.strip()
        if not stripped:
            i += 1
            continue

        # Contiguous top-level `import ...` or barrel `export { ... } from '...'` / `export * from '...'` block
        is_reexport = bool(not raw_ln[0].isspace() and re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", raw_ln))
        if (not raw_ln[0].isspace() and _TS_IMPORT_RX.match(raw_ln)) or is_reexport:
            pending_dec_start = None
            imp_start = i + 1
            imp_end = imp_start
            mods: list[str] = []
            k = i
            while k < len(lines):
                if not lines[k].strip() or lines[k].lstrip().startswith("//"):
                    # Bridge blank/comment lines only if another import/re-export immediately follows
                    nxt = k + 1
                    while nxt < len(lines) and (not lines[nxt].strip() or lines[nxt].lstrip().startswith("//")):
                        nxt += 1
                    if nxt < len(lines) and not lines[nxt][0].isspace() and (
                        _TS_IMPORT_RX.match(lines[nxt])
                        or re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", lines[nxt])
                    ):
                        k = nxt
                        continue
                    break
                if not lines[k][0].isspace() and (
                    _TS_IMPORT_RX.match(lines[k])
                    or re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", lines[k])
                ):
                    one_end = _ts_import_end(lines, k)
                    chunk = "\n".join(lines[k:one_end])
                    for mm in _TS_IMPORT_FROM_RX.finditer(chunk):
                        mods.append(mm.group(1))
                    imp_end = one_end
                    k = one_end
                    continue
                break
            label = "exports" if is_reexport and not _TS_IMPORT_RX.match(raw_ln) else "imports"
            sig = _clip(f"{label}: " + ", ".join(dict.fromkeys(mods))) if mods else _clip(raw_ln)
            _add(label, "imports", imp_start, imp_end, sig, band)
            floor = max(floor, imp_end)
            i = max(i + 1, imp_end)
            continue

        # Top-of-file standalone module JSDoc `/** ... */` before first code declaration
        if not seen_code_decl and not raw_ln[0].isspace() and stripped.startswith("/*"):
            # Do not skip lines with inline leading `/* ... */` followed by code (e.g. `/*% export %*/ class Foo`)
            _c_close = stripped.find("*/", 2)
            if _c_close != -1 and stripped[_c_close + 2 :].strip():
                pass
            else:
                pending_dec_start = None
                end_k = i
                while end_k < len(lines) and "*/" not in lines[end_k]:
                    end_k += 1
                end_line = min(end_k + 1, len(lines))
                # Standalone module doc when followed by a blank line or EOF (otherwise attached to decl below)
                has_gap = end_line >= len(lines) or not lines[end_line].strip()
                if has_gap and f"{path}::__doc__" not in seen:
                    doc_text = "\n".join(lines[i:end_line])
                    summary = _ts_clean_comment_line(doc_text) or stripped
                    _add("__doc__", "doc", i + 1, end_line, _clip(summary), band)
                    floor = max(floor, end_line)
                    i = max(i + 1, end_line)
                    continue
                i = max(i + 1, end_line)
                continue

        if raw_ln[0].isspace():
            if not (stripped.startswith("export ") and _TS_DECL_RX.match(stripped)):
                i += 1
                continue
            decl_ln = stripped
        else:
            # Strip leading inline block comments (`/*% export %*/ class Foo`, `/*#__PURE__*/ const ...`)
            decl_ln = re.sub(r"^(?:/\*.*?\*/\s*)+", "", raw_ln) if raw_ln.startswith("/*") else raw_ln
            # Top-level TS/Angular/NestJS/AssemblyScript decorator (`@Component({...})`, `@lazy export const ...`)
            if re.match(r"^@[A-Za-z_$][\w$.]*", decl_ln):
                m_inline = re.match(r"^(?:@[A-Za-z_$][\w$.]*(?:\([^)]*\))?\s+)+(.+)$", decl_ln)
                if m_inline and (_TS_DECL_RX.match(m_inline.group(1)) or _TS_AMBIENT_RX.match(m_inline.group(1))):
                    decl_ln = m_inline.group(1)
                else:
                    if pending_dec_start is None:
                        pending_dec_start = i
                    i = max(i + 1, _ts_decorator_end(lines, i))
                    continue

        m = _TS_DECL_RX.match(decl_ln)
        if not m:
            pending_dec_start = None
            if _TS_ANON_DEFAULT_RX.match(decl_ln):
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add("default", "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mamb = _TS_AMBIENT_RX.match(decl_ln)
            if mamb:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "namespace")
                amb_raw = mamb.group(1) or mamb.group(2) or mamb.group(3) or "ambient"
                amb_name = re.sub(r"[^A-Za-z0-9_]+", "_", amb_raw).strip("_") or "ambient"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(f"declare_{amb_name}", "class", start, end, _clip(sig), band or "TYPES")
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            ms = _TS_SUITE_RX.match(raw_ln)
            if ms:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                m_lbl = re.search(r"""["'`]([^"'`]{1,40})["'`]""", raw_ln)
                lbl = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"L{i + 1}"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(f"{ms.group(1)}_{lbl}", "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mns = _TS_NS_ASSIGN_RX.match(raw_ln)
            ns_sig_ln = stripped
            if not mns and _TS_NS_ASSIGN_HEAD_RX.match(raw_ln.split("//", 1)[0].rstrip()):
                # Multi-line namespace property function/arrow/class: `assert.arrayLength =\n  (a, b) => { ... };`
                parts = [raw_ln.split("//", 1)[0].strip()]
                for k in range(i + 1, min(len(lines), i + 6)):
                    nxt_c = lines[k].split("//", 1)[0].strip()
                    if not nxt_c or (not lines[k].startswith((" ", "\t")) and not nxt_c.startswith((")", ">", "=>"))):
                        break
                    parts.append(nxt_c)
                    joined = " ".join(parts)
                    mns = _TS_NS_ASSIGN_RX.match(joined)
                    if mns:
                        ns_sig_ln = joined
                        break
                    if ";" in nxt_c or "{" in nxt_c:
                        break
            if mns:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                n_kw = mns.group(3) or "const"
                end = _ts_find_decl_end(lines, i, n_kw)
                n_kind = "class" if mns.group(3) == "class" else ("async_func" if mns.group(2) else "func")
                sig = f"{ns_sig_ln}  // {doc}" if doc else ns_sig_ln
                _add(mns.group(1), n_kind, start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            miife = _TS_IIFE_OR_CALL_RX.match(raw_ln)
            if miife:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                m_lbl = re.search(r"""["']([A-Za-z0-9_.-]{1,36})["']""", raw_ln)
                lbl = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"iife_L{i + 1}"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(lbl, "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mcall = _TS_CALL_BLOCK_RX.match(raw_ln)
            if mcall and mcall.group(1) not in ("if", "for", "while", "switch", "return", "throw", "catch", "else", "try", "do", "case", "new", "typeof", "void", "delete", "await", "yield"):
                is_fluent = ("(" in raw_ln) or (
                    i + 1 < len(lines) and lines[i + 1].lstrip().startswith(".")
                )
                if is_fluent:
                    end = _ts_find_decl_end(lines, i, "call")
                    if end - i >= 5:
                        seen_code_decl = True
                        start, doc = _attached_comment_start(i, floor)
                        call_hdr = " ".join(lines[k].strip() for k in range(i, min(end, i + 3)))
                        m_lbl = re.search(r"""["'`]([^"'`]{1,32})["'`]""", call_hdr)
                        sfx = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"L{i + 1}"
                        lbl = f"{mcall.group(1)}_{sfx}"[:56]
                        sig = f"{call_hdr}  // {doc}" if doc else call_hdr
                        _add(lbl, "block", start, end, _clip(sig), band)
                        floor = max(floor, end)
                        i = max(i + 1, end)
                        continue
            i += 1
            continue

        is_async, kw, name = m.group(1), m.group(2), m.group(3)
        if kw.endswith("enum"):
            kw = "enum"
        if kw in ("const", "let", "var"):
            is_interesting = (
                decl_ln.startswith("export ")
                or "=>" in decl_ln
                or "function" in decl_ln
                or bool(re.search(r"=\s*(?:abstract\s+)?class\b", decl_ln))
                or raw_ln.rstrip().endswith(("{", "[", "(", "`", "<", ":"))
                or (
                    raw_ln.rstrip().endswith("=")
                    and i + 1 < len(lines)
                    and lines[i + 1].lstrip().startswith(("`", "{", "[", "(", "function", "async", "class"))
                )
                or (
                    "=" in decl_ln
                    and i + 1 < len(lines)
                    and lines[i + 1].lstrip().startswith(".")
                )
                or (raw_ln.count("`") % 2 == 1)
                or name.isupper()
                or (name[0].isupper() and "=" in raw_ln)
            )
            if not is_interesting:
                pending_dec_start = None
                i += 1
                continue

        seen_code_decl = True
        if pending_dec_start is not None and pending_dec_start < floor:
            pending_dec_start = None
        anchor_idx = pending_dec_start if pending_dec_start is not None else i
        pending_dec_start = None
        start, doc = _attached_comment_start(anchor_idx, floor)
        end = _ts_find_decl_end(lines, i, kw)
        if kw in ("class", "namespace"):
            kind = "class"
        elif kw in ("interface", "type", "enum"):
            kind = "const"
        elif kw in ("const", "let", "var"):
            hdr_txt = " ".join(lines[k].split("//", 1)[0] for k in range(i, min(end, i + 30)))
            is_class_val = bool(re.search(r"=\s*(?:abstract\s+)?class\b", hdr_txt))
            is_fn_val = bool(
                re.search(r"=\s*(?:async\s+)?(?:function\b|\(|<[^>]*>\s*\(|[A-Za-z_$][A-Za-z0-9_$]*\s*=>)", hdr_txt)
                and ("=>" in hdr_txt or re.search(r"\bfunction\b", hdr_txt))
            )
            if is_class_val:
                kind = "class"
            elif is_fn_val:
                kind = "async_func" if re.search(r"=\s*async\b", hdr_txt) else "func"
            else:
                kind = "const"
        else:
            kind = "async_func" if is_async else "func"
        ev_band = band or ("TYPES" if kw in ("interface", "type", "enum") else None)
        sig_head = raw_ln.strip()
        if doc and len(sig_head) < 72:
            sig_head = f"{sig_head}  // {doc}"
        if kind == "const" and kw in ("const", "let", "var") and (end - start + 1) >= 80:
            obj_props = _ts_extract_obj_methods(lines, i, end)
            if obj_props and obj_props[0][0] > start:
                _add(name, "class", start, obj_props[0][0] - 1, _clip(sig_head), ev_band, container_end_line=end)
                for p_start, p_end, p_name, p_kind, p_sig in obj_props:
                    _add(f"{name}.{p_name}", p_kind, p_start, p_end, _clip(p_sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
        _add(name, kind, start, end, _clip(sig_head), ev_band)
        floor = max(floor, end)
        i = max(i + 1, end)
    if not events:
        first_nonblank = next((ln.strip() for ln in lines if ln.strip()), "")
        if first_nonblank:
            _add("__script__", "block", 1, len(lines), _clip(first_nonblank), band)
    return tuple(events)


_RUST_VIS = r"(?:pub(?:\s*\([^)]*\))?\s+)?"
_RUST_DECL_RX = re.compile(
    r"^" + _RUST_VIS
    + r"(?:(async|unsafe|auto)\s+)*"
    + r"(fn|struct|enum|trait|impl|const|static|mod|type)\s+"
    + r"([A-Za-z_][A-Za-z0-9_]*)"
)
_RUST_MACRO_RX = re.compile(r"^" + _RUST_VIS + r"(?:macro_rules!\s+|macro\s+)([A-Za-z_][A-Za-z0-9_]*)")
_RUST_MACRO_CALL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_:]*)\s*!\s*([\{\[\(])")
_RUST_EXTERN_RX = re.compile(r"^(?:unsafe\s+)?extern(?:\s+\"([^\"]*)\")?\s*\{")
_RUST_FN_RX = re.compile(
    r"^\s*" + _RUST_VIS + r"((?:(?:default|const|async|unsafe|extern(?:\s+\"[^\"]*\")?)\s+)*)fn\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_RUST_CONST_RX = re.compile(r"^" + _RUST_VIS + r"(const|static)\s+(?:mut\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:")
_RUST_IMPL_RX = re.compile(r"^(?:unsafe\s+)?impl\b")
_RUST_RAW_STR_RX = re.compile(r'b?r(#*)"')
_RUST_CHAR_RX = re.compile(r"b?'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]+\}|.)|[^\\'])'")


def _rust_item_end(lines: Sequence[str], start_idx: int, *, need_semi: bool = False) -> int:
    """1-based inclusive end line of the Rust item starting at 0-based `start_idx`.

    The item ends at its `;` outside every bracket, or (unless `need_semi`, for `const` / `static`
    tables) at the `}` that closes its block. Strings, raw strings, char literals and comments are
    skipped, so a `{` or `;` inside them never moves the end.
    """
    depth = 0
    block_comment = 0
    in_str = False
    raw_hashes = -1
    for idx in range(start_idx, len(lines)):
        ln = lines[idx]
        n = len(ln)
        c = 0
        while c < n:
            ch = ln[c]
            if block_comment:
                if ln.startswith("*/", c):
                    block_comment -= 1
                    c += 2
                elif ln.startswith("/*", c):
                    block_comment += 1
                    c += 2
                else:
                    c += 1
                continue
            if raw_hashes >= 0:
                if ch == '"' and ln.startswith("#" * raw_hashes, c + 1):
                    c += 1 + raw_hashes
                    raw_hashes = -1
                else:
                    c += 1
                continue
            if in_str:
                if ch == "\\":
                    c += 2
                    continue
                if ch == '"':
                    in_str = False
                c += 1
                continue
            if ln.startswith("//", c):
                break
            if ln.startswith("/*", c):
                block_comment = 1
                c += 2
                continue
            prev_ident = c > 0 and (ln[c - 1].isalnum() or ln[c - 1] == "_")
            if ch in "rb" and not prev_ident:
                m_raw = _RUST_RAW_STR_RX.match(ln, c)
                if m_raw:
                    raw_hashes = len(m_raw.group(1))
                    c = m_raw.end()
                    continue
            if ch == '"':
                in_str = True
                c += 1
                continue
            if ch == "'" or (ch == "b" and not prev_ident and ln.startswith("'", c + 1)):
                m_chr = _RUST_CHAR_RX.match(ln, c)
                c = m_chr.end() if m_chr else c + 1  # else a lifetime `'a`
                continue
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if ch == "}" and depth <= 0 and not need_semi:
                    return idx + 1
            elif ch == ";" and depth <= 0:
                return idx + 1
            c += 1
    return len(lines)


def _rust_impl_header(lines: Sequence[str], start_idx: int) -> tuple[int, str, str]:
    """`(0-based line of the opening brace, one-line header, clean name)` of an `impl` block.

    The header may run over many lines (`impl<\\n  T: Trait,\\n> SomeTrait for Foo<T>\\nwhere ...\\n{`).
    """
    open_idx = start_idx
    parts: list[str] = []
    for idx in range(start_idx, min(len(lines), start_idx + 64)):
        code = lines[idx].split("//", 1)[0]
        open_idx = idx
        if "{" in code or code.rstrip().endswith(";"):
            parts.append(code.split("{", 1)[0])
            break
        parts.append(code)
    header = " ".join(" ".join(parts).split())
    rest = header.split("impl", 1)[1] if "impl" in header else header
    # Drop every balanced `<...>` group (the impl's own generics and the type arguments); `->` is not a bracket
    out: list[str] = []
    angle = 0
    for pos, ch in enumerate(rest):
        if ch == "<":
            angle += 1
        elif ch == ">" and angle > 0 and (pos == 0 or rest[pos - 1] != "-"):
            angle -= 1
        elif angle == 0:
            out.append(ch)
    name_src = re.split(r"\bwhere\b", "".join(out), maxsplit=1)[0]
    clean = re.sub(r"[^A-Za-z0-9_:]+", "_", name_src).strip("_")
    return open_idx, header, clean


def extract_rust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level Rust functions, structs, enums, traits, impls (with their methods) & constants."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(eid: str, start: int) -> str:
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def attr_start_of(idx: int, lo: int) -> int:
        while idx > lo:
            prev = lines[idx - 1].strip()
            if prev.startswith(("#[", "///")):
                idx -= 1
                continue
            if prev.endswith("]"):
                # Multi-line Rust attribute `#[cfg(\n ... \n)]` / `#[derive(\n ... \n)]`
                k = idx - 1
                depth = 0
                found = -1
                while k >= lo:
                    for ch in reversed(lines[k]):
                        if ch == "]":
                            depth += 1
                        elif ch == "[":
                            depth -= 1
                    if depth <= 0:
                        if lines[k].lstrip().startswith("#["):
                            found = k
                        break
                    k -= 1
                if found >= lo:
                    idx = found
                    continue
            break
        return idx

    def sig_of(head: str, first: int, decl: int) -> str:
        sig = head.strip().rstrip("{").strip()
        docs = [lines[k].strip()[3:].strip() for k in range(first, decl) if lines[k].lstrip().startswith("///")]
        return _clip(f"{sig}  // {docs[0]}" if docs else sig)

    def scan(lo: int, hi: int, prefix: str, indent: int) -> None:
        floor = lo
        i = lo
        while i < hi:
            full_ln = lines[i]
            if not full_ln.strip() or len(full_ln) - len(full_ln.lstrip()) != indent:
                i += 1
                continue
            raw_ln = full_ln[indent:]
            if indent == 0 and not prefix and not events and (raw_ln.startswith("//!") or raw_ln.startswith("/*!")):
                if raw_ln.startswith("//!"):
                    j = i
                    summary = ""
                    while j < hi and lines[j].startswith("//!"):
                        if not summary:
                            cand = lines[j][3:].strip()
                            if cand:
                                summary = cand
                        j += 1
                    end_doc = j
                else:
                    j = i
                    while j < hi and "*/" not in lines[j]:
                        j += 1
                    end_doc = min(j + 1, hi)
                    summary = next((lines[k].strip().lstrip("/*! ").rstrip("*/").strip() for k in range(i, end_doc) if lines[k].strip().lstrip("/*! ").rstrip("*/").strip()), raw_ln.strip())
                eid = unique(f"{path}::__doc__", i + 1)
                events.append(_make_event(path, eid, "doc", i + 1, end_doc, _clip(summary or raw_ln.strip()), lines, band))
                floor = end_doc
                i = max(i + 1, end_doc)
                continue
            attr_start = attr_start_of(i, floor)
            start = attr_start + 1

            # Rust `use` / `pub use` / `pub(crate) use` import blocks (coalesced into one `imports` event)
            if re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", raw_ln):
                end = _rust_item_end(lines, i, need_semi=True)
                j = end
                while j < hi and (j - start) < 160:
                    if not lines[j].strip():
                        j += 1
                        continue
                    if len(lines[j]) - len(lines[j].lstrip()) == indent:
                        nxt = lines[j][indent:]
                        if nxt.startswith("#[") or re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", nxt):
                            if nxt.startswith("#["):
                                k = j
                                while k < hi and lines[k].lstrip().startswith("#["):
                                    b_d = 0
                                    while k < hi:
                                        for ch in lines[k]:
                                            if ch == "[":
                                                b_d += 1
                                            elif ch == "]" and b_d > 0:
                                                b_d -= 1
                                        k += 1
                                        if b_d == 0:
                                            break
                                if k < hi and len(lines[k]) - len(lines[k].lstrip()) == indent and re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", lines[k][indent:]):
                                    end = _rust_item_end(lines, k, need_semi=True)
                                    j = end
                                    continue
                                break
                            end = _rust_item_end(lines, j, need_semi=True)
                            j = end
                            continue
                    break
                eid = unique(f"{path}::{prefix}imports", start)
                events.append(_make_event(path, eid, "imports", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `pub const NAME: Type = ...;` / `pub static NAME: Type = &[ ...many lines... ];`
            m_const = _RUST_CONST_RX.match(raw_ln)
            if m_const:
                end = _rust_item_end(lines, i, need_semi=True)
                eid = unique(f"{path}::{prefix}{m_const.group(2)}", start)
                head = raw_ln.strip() + (" ..." if end > i + 1 else "")
                events.append(_make_event(path, eid, "const", start, end, sig_of(head, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # Free function, with any of `const` / `async` / `unsafe` / `extern "C"` before `fn`
            m_fn = _RUST_FN_RX.match(raw_ln)
            if m_fn:
                end = _rust_item_end(lines, i)
                eid = unique(f"{path}::{prefix}{m_fn.group(2)}", start)
                kind = "async_func" if "async" in m_fn.group(1).split() else "func"
                events.append(_make_event(path, eid, kind, start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `macro_rules! name { ... }` / `pub macro name(...) { ... }`
            m_mac = _RUST_MACRO_RX.match(raw_ln)
            if m_mac:
                end = _rust_item_end(lines, i)
                eid = unique(f"{path}::{prefix}{m_mac.group(1)}", start)
                events.append(_make_event(path, eid, "func", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `extern "C" { ... }` / `extern "SQL" { ... }` FFI / macro-annotated declaration blocks
            m_ext = _RUST_EXTERN_RX.match(raw_ln)
            if m_ext:
                end = _rust_item_end(lines, i)
                abi = re.sub(r"[^A-Za-z0-9_]+", "_", m_ext.group(1) or "C").strip("_") or "C"
                ext_eid = unique(f"{path}::{prefix}extern_{abi}", start)
                methods: list[tuple[int, int, int, re.Match[str]]] = []
                m_floor = i + 1
                k = i + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if not m_meth:
                        k += 1
                        continue
                    m_end = min(_rust_item_end(lines, k), end - 1)
                    m_first = attr_start_of(k, m_floor)
                    methods.append((m_first, k, m_end, m_meth))
                    m_floor = max(m_floor, m_end)
                    k = max(k + 1, m_end)
                if not methods:
                    events.append(_make_event(path, ext_eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                else:
                    head_end = methods[0][0]
                    while head_end > i + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, ext_eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band, container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_meth in methods:
                        m_eid = unique(f"{ext_eid}.{m_meth.group(2)}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, "method", m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                floor = end
                i = max(i + 1, end)
                continue

            # `impl` block: single- or multi-line generic header, then its methods
            if _RUST_IMPL_RX.match(raw_ln):
                open_idx, header, clean_name = _rust_impl_header(lines, i)
                end = _rust_item_end(lines, i)
                impl_eid = unique(f"{path}::{prefix}{clean_name or f'impl@L{i + 1}'}", start)
                methods: list[tuple[int, int, int, str, str]] = []
                m_floor = open_idx + 1
                impl_item_indent = next(
                    (
                        len(lines[j]) - len(lines[j].lstrip())
                        for j in range(open_idx + 1, end - 1)
                        if lines[j].strip() and not lines[j].lstrip().startswith(("//", "/*", "*", "#["))
                    ),
                    indent + 4,
                )
                k = open_idx + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if m_meth:
                        m_end = min(_rust_item_end(lines, k), end - 1)
                        m_first = attr_start_of(k, m_floor)
                        methods.append((m_first, k, m_end, m_meth.group(2), "method"))
                        m_floor = max(m_floor, m_end)
                        k = max(k + 1, m_end)
                        continue
                    k_lstrip = lines[k].lstrip()
                    k_ind = len(lines[k]) - len(k_lstrip)
                    if k_ind == impl_item_indent:
                        m_mac = _RUST_MACRO_CALL_RX.match(k_lstrip)
                        if m_mac:
                            need_semi = m_mac.group(2) != "{"
                            m_end = min(_rust_item_end(lines, k, need_semi=need_semi), end - 1)
                            m_first = attr_start_of(k, m_floor)
                            methods.append((m_first, k, m_end, f"{m_mac.group(1)}!", "block"))
                            m_floor = max(m_floor, m_end)
                            k = max(k + 1, m_end)
                            continue
                        m_const = _RUST_CONST_RX.match(k_lstrip)
                        if m_const:
                            m_first = attr_start_of(k, m_floor)
                            m_end = min(_rust_item_end(lines, k, need_semi=True), end - 1)
                            c_name = m_const.group(2)
                            # Coalesce consecutive associated constants into bounded chunks (<=160L)
                            c_scan = m_end
                            while c_scan < end - 1:
                                p = c_scan
                                while p < end - 1:
                                    ps = lines[p].strip()
                                    if not ps or ps.startswith(("//", "/*", "*", "#[")):
                                        p += 1
                                        continue
                                    break
                                if p >= end - 1:
                                    break
                                p_ls = lines[p].lstrip()
                                if (len(lines[p]) - len(p_ls)) == impl_item_indent and _RUST_CONST_RX.match(p_ls):
                                    n_end = min(_rust_item_end(lines, p, need_semi=True), end - 1)
                                    if n_end - m_first <= 160:
                                        m_end = n_end
                                        c_scan = n_end
                                        continue
                                break
                            c_kind = "const" if (m_end - m_first <= 40) else "block"
                            methods.append((m_first, k, m_end, c_name, c_kind))
                            m_floor = max(m_floor, m_end)
                            k = max(k + 1, m_end)
                            continue
                    k += 1
                if not methods:
                    events.append(_make_event(path, impl_eid, "class", start, end, sig_of(header, attr_start, i), lines, band))
                else:
                    head_end = methods[0][0]
                    while head_end > open_idx + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, impl_eid, "class", start, head_end, sig_of(header, attr_start, i), lines, band, container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_name, m_kind in methods:
                        m_eid = unique(f"{impl_eid}.{m_name}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, m_kind, m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                floor = end
                i = max(i + 1, end)
                continue

            m = _RUST_DECL_RX.match(raw_ln)
            if not m:
                m_call = _RUST_MACRO_CALL_RX.match(raw_ln)
                if m_call:
                    need_semi = m_call.group(2) != "{"
                    end = _rust_item_end(lines, i, need_semi=need_semi)
                    eid = unique(f"{path}::{prefix}{m_call.group(1)}!", start)
                    events.append(_make_event(path, eid, "block", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                    floor = end
                    i = max(i + 1, end)
                    continue
                i += 1
                continue
            kw, raw_name = m.group(2), m.group(3).strip()
            clean_name = re.sub(r"\s+", "_", raw_name.split("<", 1)[0].strip()) or f"{kw}@L{i + 1}"
            end = _rust_item_end(lines, i)
            floor = end
            eid = unique(f"{path}::{prefix}{clean_name}", start)
            if kw == "trait":
                open_idx = i
                for oi in range(i, min(end, i + 64)):
                    open_idx = oi
                    if "{" in lines[oi].split("//", 1)[0]:
                        break
                t_methods: list[tuple[int, int, int, re.Match[str]]] = []
                m_floor = open_idx + 1
                k = open_idx + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if not m_meth:
                        k += 1
                        continue
                    m_end = min(_rust_item_end(lines, k), end - 1)
                    m_first = attr_start_of(k, m_floor)
                    t_methods.append((m_first, k, m_end, m_meth))
                    m_floor = max(m_floor, m_end)
                    k = max(k + 1, m_end)
                if not t_methods:
                    events.append(_make_event(path, eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band or "TYPES"))
                else:
                    head_end = t_methods[0][0]
                    while head_end > open_idx + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band or "TYPES", container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_meth in t_methods:
                        m_eid = unique(f"{eid}.{m_meth.group(2)}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, "method", m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                i = max(i + 1, end)
                continue
            if kw == "mod" and not raw_ln.split("//", 1)[0].rstrip().endswith(";"):
                # Inline module (`#[cfg(test)] mod tests { ... }`): a container whose items are `tests.name`
                child_indent = next(
                    (len(lines[k]) - len(lines[k].lstrip()) for k in range(i + 1, end - 1) if lines[k].strip()), 0
                )
                pos = len(events)
                if child_indent > indent:
                    scan(i + 1, end - 1, eid[len(path) + 2:] + ".", child_indent)
                if len(events) > pos:
                    head_end = events[pos].start_line - 1
                    while head_end > i + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.insert(
                        pos,
                        _make_event(path, eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band, container_end_line=end),
                    )
                else:
                    events.append(_make_event(path, eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                i = max(i + 1, end)
                continue
            kind = "class" if kw in ("struct", "enum", "trait") else "const"
            ev_band = band or ("TYPES" if kw in ("struct", "enum", "trait") else None)
            events.append(_make_event(path, eid, kind, start, end, sig_of(raw_ln, attr_start, i), lines, ev_band))
            i = max(i + 1, end)
    scan(0, len(lines), "", 0)
    # Rust `include!("file.rs")` fragment: indented top-level methods/items without an enclosing `impl { ... }`
    cov_lines = sum(ev.end_line - ev.start_line + 1 for ev in events)
    if len(lines) >= 20 and cov_lines < len(lines) * 0.35:
        covered: set[int] = set()
        for ev in events:
            covered.update(range(ev.start_line - 1, ev.end_line))
        g_start = 0
        while g_start < len(lines):
            if g_start in covered:
                g_start += 1
                continue
            g_end = g_start
            while g_end < len(lines) and g_end not in covered:
                g_end += 1
            if g_end - g_start >= 10:
                indents = [
                    len(lines[k]) - len(lines[k].lstrip())
                    for k in range(g_start, g_end)
                    if lines[k].strip() and (len(lines[k]) - len(lines[k].lstrip())) > 0 and _RUST_FN_RX.match(lines[k])
                ]
                if indents:
                    scan(g_start, g_end, "", min(indents))
            g_start = g_end
        events.sort(key=lambda ev: ev.start_line)
    if not events:
        first_code = next(
            (idx for idx, ln in enumerate(lines) if ln.strip() and not ln.lstrip().startswith(("//", "/*", "*"))),
            None,
        )
        if first_code is not None:
            end_line = len(lines)
            while end_line > first_code + 1 and not lines[end_line - 1].strip():
                end_line -= 1
            events.append(
                _make_event(path, f"{path}::__include_expr__", "block", 1, end_line, _clip(lines[first_code].strip()), lines, band)
            )
        else:
            first_any = next((idx for idx, ln in enumerate(lines) if ln.strip()), None)
            if first_any is not None:
                end_line = len(lines)
                while end_line > first_any + 1 and not lines[end_line - 1].strip():
                    end_line -= 1
                events.append(
                    _make_event(path, f"{path}::__module_doc__", "doc", 1, end_line, _clip(lines[first_any].strip()), lines, band)
                )
    return tuple(events)


_SQL_DECL_RX = re.compile(
    r"^\s*(CREATE\s+(?:OR\s+REPLACE\s+)?(?:UNIQUE\s+)?(?:TEMP(?:ORARY)?\s+)?"
    r"(?:TABLE|VIEW|MATERIALIZED\s+VIEW|INDEX|FUNCTION|PROCEDURE|AGGREGATE|TRIGGER|TYPE|DOMAIN|"
    r"OPERATOR\s+(?:CLASS|FAMILY)|OPERATOR|CAST|ACCESS\s+METHOD|EXTENSION|SCHEMA|POLICY|RULE|SEQUENCE)"
    r"|ALTER\s+(?:TABLE|VIEW|FUNCTION|AGGREGATE|TYPE|SCHEMA|INDEX|OPERATOR(?:\s+(?:CLASS|FAMILY))?)"
    r"|COMMENT\s+ON\s+(?:FUNCTION|TYPE|OPERATOR(?:\s+(?:CLASS|FAMILY))?|TABLE|VIEW|INDEX|EXTENSION|COLUMN|SCHEMA|AGGREGATE|CAST|ACCESS\s+METHOD))\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`@]+(?:\s*\([^)]*\))?|\([^)]+\)|[~!@#%^&|`?+\-*/<>=]+)",
    re.IGNORECASE,
)
_SQL_DOLLAR_TAG_RX = re.compile(r"\$[A-Za-z_0-9]*\$")


def extract_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract SQL DDL statements (CREATE TABLE/VIEW/INDEX/FUNCTION/AGGREGATE/TYPE, ALTER ...) with exact line spans."""
    lines = source.splitlines()
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    floor = 0
    i = 0
    while i < len(lines):
        m = _SQL_DECL_RX.match(lines[i])
        if not m:
            i += 1
            continue
        stmt_kind, obj_name = m.group(1).upper(), m.group(2).strip('"`')
        # Attach contiguous leading `--` comment lines directly above the DDL statement
        first = i
        while first > floor and lines[first - 1].lstrip().startswith("--"):
            first -= 1
        start = first + 1
        end = i + 1
        dollar_tag: str | None = None
        for k in range(i, len(lines)):
            end = k + 1
            ln = lines[k]
            # Strip `--` line comment outside dollar-quoted bodies
            scan_ln = ln if dollar_tag is not None else ln.split("--", 1)[0]
            pos = 0
            done_stmt = False
            while pos < len(scan_ln):
                if dollar_tag is not None:
                    q = scan_ln.find(dollar_tag, pos)
                    if q < 0:
                        break
                    pos = q + len(dollar_tag)
                    dollar_tag = None
                    continue
                md = _SQL_DOLLAR_TAG_RX.search(scan_ln, pos)
                semi_idx = scan_ln.find(";", pos)
                if semi_idx >= 0 and (md is None or semi_idx < md.start()):
                    done_stmt = True
                    break
                if md is not None:
                    dollar_tag = md.group(0)
                    pos = md.end()
                    continue
                break
            if done_stmt:
                break
        eid = f"{path}::{obj_name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        sig = _clip(f"{stmt_kind} {obj_name}")
        events.append(_make_event(path, eid, "const", start, end, sig, lines, band or "TYPES"))
        floor = end
        i = max(i + 1, end)
    return tuple(events)


_CPP_NUM_RX = re.compile(
    r"0[xXbB][0-9A-Fa-f']+[A-Za-z0-9_]*"
    r"|(?:\d[\d']*(?:\.[\d']*)?|\.\d[\d']*)(?:[eE][+-]?[\d']+)?[A-Za-z0-9_]*"
)
_CPP_IDENT_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CPP_MULTI_PUNCT = (
    "...", "::", "->*", "->", "<=>", "<=", ">=", "==", "!=",
    "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "++", "--",
)
# ALL-CAPS function-like macro names (`G_DEFINE_TYPE_WITH_CODE`, `GDCLASS`, `UCLASS`, `CL_API_SUFFIX__VERSION_1_0`)
_CPP_CAPS_MACRO_RX = re.compile(r"[A-Z_][A-Z0-9_]{2,}\Z")
_CPP_SUFFIXES = frozenset({".h", ".hpp", ".cpp", ".cc", ".c", ".cxx", ".hxx", ".hh", ".inl", ".c++", ".cu", ".cuh"})
_CPP_ATTR_KW = frozenset({"alignas", "__attribute__", "__declspec", "__launch_bounds__", "decltype", "noexcept", "sizeof", "alignof"})
_CPP_QUAL_KW = frozenset({"const", "volatile", "noexcept", "override", "final", "mutable", "throw"})
# `__`-prefixed identifiers that are types / keywords / expressions, never a Linux/GCC/Sparse attribute macro
_CPP_DUNDER_NON_ATTR = frozenset({
    "__attribute__", "__declspec", "__asm__", "__asm", "__typeof__", "__typeof", "__extension__",
    "__int8", "__int16", "__int32", "__int64", "__int128", "__inline", "__inline__", "__restrict",
    "__restrict__", "__const", "__const__", "__volatile__", "__signed__", "__alignof__",
    "__builtin_va_list", "__func__", "__FUNCTION__",
})
# A struct/union at least this many lines long keeps its function-pointer fields as member events
# (a C vtable such as Csound's `struct CSOUND_`), instead of one event for hundreds of lines.
# systemd / GNU / Microsoft SAL single-underscore attribute macros: `_printf_(7, 8)`, `_pure_`, `_Success_(...)`, `_IRQL_requires_max_(...)`
_CPP_UNDER_ATTR_RX = re.compile(r"_[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*_\Z")
_CPP_FNPTR_SPLIT_MIN_LINES = 60
_CPP_NON_FUNC_NAMES = frozenset({
    "if", "else", "for", "while", "switch", "catch", "return", "sizeof",
    "alignof", "alignas", "decltype", "noexcept", "static_assert", "_Static_assert",
    "requires", "__attribute__", "__declspec", "delete", "new",
})
_CPP_PREPROC_DIR_RX = re.compile(r"^#\s*([A-Za-z_][A-Za-z0-9_]*)")
_CPP_INCLUDE_HDR_RX = re.compile(r'^#\s*include\s*[<"]([^>"]+)[>"]')
_CPP_DEFINE_RX = re.compile(r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)(.*)")
_CPP_IFNDEF_RX = re.compile(r"^#\s*ifndef\s+([A-Za-z_][A-Za-z0-9_]*)\b")


@dataclass(frozen=True)
class _CppTok:
    kind: str  # COMMENT | PREPROC | STRING | IDENT | NUMBER | PUNCT
    text: str
    start_line: int
    end_line: int


def _cpp_tokenize(source: str) -> tuple[list[_CppTok], list[_CppTok]]:
    """Linear-time, ReDoS-safe C/C++ lexer splitting `(code_tokens, comment_tokens)`.

    Handles `//` and `/* */` comments, `#...` directives with `\\` line continuations,
    normal/prefixed string & char literals with escapes, C++11 raw strings `R"d(...)d"`,
    and C++14 numeric digit separators (`1'000`) while keeping `<` and `>` separate so
    nested template brackets (`Foo<Bar<int>>`) balance cleanly.
    """
    code_toks: list[_CppTok] = []
    comments: list[_CppTok] = []
    n = len(source)
    pos = 0
    line = 1
    at_line_start = True

    while pos < n:
        ch = source[pos]

        # Whitespace
        if ch in " \t\r\v\f\n":
            if ch == "\n":
                line += 1
                at_line_start = True
            pos += 1
            continue

        # Line comment //
        if ch == "/" and pos + 1 < n and source[pos + 1] == "/":
            start_pos = pos
            start_line = line
            pos += 2
            while pos < n:
                if source[pos] == "\n":
                    # Escaped newline continuation inside // comment
                    if pos > start_pos and (source[pos - 1] == "\\" or (pos >= 2 and source[pos - 1] == "\r" and source[pos - 2] == "\\")):
                        line += 1
                        pos += 1
                        continue
                    break
                pos += 1
            comments.append(_CppTok("COMMENT", source[start_pos:pos], start_line, line))
            continue

        # Block comment /* ... */
        if ch == "/" and pos + 1 < n and source[pos + 1] == "*":
            start_pos = pos
            start_line = line
            end_pos = source.find("*/", pos + 2)
            end_pos = n if end_pos == -1 else end_pos + 2
            seg = source[start_pos:end_pos]
            line += seg.count("\n")
            comments.append(_CppTok("COMMENT", seg, start_line, line))
            pos = end_pos
            continue

        # Preprocessor directive at start of line
        if ch == "#" and at_line_start:
            start_pos = pos
            start_line = line
            pos += 1
            while pos < n:
                c2 = source[pos]
                if c2 == "/" and pos + 1 < n and source[pos + 1] == "*":
                    end_c = source.find("*/", pos + 2)
                    end_c = n if end_c == -1 else end_c + 2
                    line += source[pos:end_c].count("\n")
                    pos = end_c
                    continue
                if c2 == "\n":
                    if source[pos - 1] == "\\" or (pos >= 2 and source[pos - 1] == "\r" and source[pos - 2] == "\\"):
                        line += 1
                        pos += 1
                        continue
                    break
                pos += 1
            code_toks.append(_CppTok("PREPROC", source[start_pos:pos], start_line, line))
            at_line_start = False
            continue

        # Check string / raw-string prefixes (u8, u, U, L, R)
        str_prefix_len = 0
        is_raw = False
        if ch == "R" and pos + 1 < n and source[pos + 1] == '"':
            str_prefix_len, is_raw = 1, True
        elif ch in ("u", "U", "L"):
            if ch == "u" and pos + 1 < n and source[pos + 1] == "8":
                if pos + 2 < n and source[pos + 2] in ('"', "'"):
                    str_prefix_len = 2
                elif pos + 3 < n and source[pos + 2] == "R" and source[pos + 3] == '"':
                    str_prefix_len, is_raw = 3, True
            elif pos + 1 < n and source[pos + 1] in ('"', "'"):
                str_prefix_len = 1
            elif pos + 2 < n and source[pos + 1] == "R" and source[pos + 2] == '"':
                str_prefix_len, is_raw = 2, True

        # C++11 raw string literal R"delim(...)delim"
        if is_raw:
            start_pos = pos
            start_line = line
            q_pos = pos + str_prefix_len  # points at '"'
            open_paren = source.find("(", q_pos + 1, min(n, q_pos + 18))
            if open_paren != -1 and not any(c in " \t\r\n()\\" for c in source[q_pos + 1 : open_paren]):
                delim = source[q_pos + 1 : open_paren]
                closing = f'){delim}"'
                close_pos = source.find(closing, open_paren + 1)
                end_pos = n if close_pos == -1 else close_pos + len(closing)
                seg = source[start_pos:end_pos]
                line += seg.count("\n")
                code_toks.append(_CppTok("STRING", seg, start_line, line))
                pos = end_pos
                at_line_start = False
                continue

        # Normal string or char literal
        if str_prefix_len > 0 or ch in ('"', "'"):
            start_pos = pos
            start_line = line
            q_pos = pos + str_prefix_len
            quote = source[q_pos]
            pos = q_pos + 1
            while pos < n:
                c2 = source[pos]
                if c2 == "\\" and pos + 1 < n:
                    if source[pos + 1] == "\n":
                        line += 1
                    elif source[pos + 1] == "\r" and pos + 2 < n and source[pos + 2] == "\n":
                        line += 1
                        pos += 1
                    pos += 2
                    continue
                if c2 == quote:
                    pos += 1
                    break
                if c2 == "\n":
                    break
                pos += 1
            code_toks.append(_CppTok("STRING", source[start_pos:pos], start_line, line))
            at_line_start = False
            continue

        # Numeric literal (matched before single quote so 1'000 stays one NUMBER; ASCII digits only so Unicode superscripts like '²' never crash)
        if ("0" <= ch <= "9") or (ch == "." and pos + 1 < n and "0" <= source[pos + 1] <= "9"):
            m = _CPP_NUM_RX.match(source, pos)
            if m is not None:
                code_toks.append(_CppTok("NUMBER", m.group(0), line, line))
                pos = m.end()
                at_line_start = False
                continue

        # Identifier (ASCII or Unicode letter — never crash on non-ASCII letters like 'é' or CJK)
        if ch.isalpha() or ch == "_":
            m = _CPP_IDENT_RX.match(source, pos)
            if m is not None:
                code_toks.append(_CppTok("IDENT", m.group(0), line, line))
                pos = m.end()
            else:
                j = pos + 1
                while j < n and (source[j].isalnum() or source[j] == "_"):
                    j += 1
                code_toks.append(_CppTok("IDENT", source[pos:j], line, line))
                pos = j
            at_line_start = False
            continue

        # Punctuation / operators
        matched_op = ch
        for op in _CPP_MULTI_PUNCT:
            if source.startswith(op, pos):
                matched_op = op
                break
        code_toks.append(_CppTok("PUNCT", matched_op, line, line))
        pos += len(matched_op)
        at_line_start = False

    return code_toks, comments


def _cpp_clean_comment_line(text: str) -> str:
    """First meaningful prose line inside a C/C++ comment block."""
    for raw in text.splitlines():
        s = raw.strip()
        for pfx in ("///", "//!", "//", "/**", "/*", "*/", "*"):
            if s.startswith(pfx):
                s = s[len(pfx) :].strip()
        if s.endswith("*/"):
            s = s[:-2].strip()
        if s and not set(s) <= {"-", "=", "*", "/", "_"}:
            return s
    return ""


_CPP_IF_ZERO_RX = re.compile(r"^#\s*if\s+\(?\s*0\s*\)?\s*(?://.*|/\*.*\*/)?$")


def _cpp_preproc_kind(tok: _CppTok) -> str:
    m = _CPP_PREPROC_DIR_RX.match(tok.text)
    return m.group(1) if m else ""


def _cpp_is_if_zero(tok: _CppTok) -> bool:
    return tok.kind == "PREPROC" and bool(_CPP_IF_ZERO_RX.match(tok.text.splitlines()[0].strip()))


def _cpp_match_balanced(toks: Sequence[_CppTok], idx: int, open_ch: str, close_ch: str, limit: int) -> int:
    """Return index of matching `close_ch` for `toks[idx].text == open_ch` (skipping `#if 0` & outer #else/#elif branches)."""
    depth = 0
    pp_nested = 0
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            pk = _cpp_preproc_kind(t)
            if pk == "if" and _cpp_is_if_zero(t):
                # Disabled `#if 0 ...` branch may contain unbalanced braces (e.g. `} else {`); skip to `#else`/`#elif`/`#endif`
                skip_d = 1
                k += 1
                while k < limit and skip_d > 0:
                    if toks[k].kind == "PREPROC":
                        spk = _cpp_preproc_kind(toks[k])
                        if spk in ("if", "ifdef", "ifndef"):
                            skip_d += 1
                        elif spk == "endif":
                            skip_d -= 1
                        elif spk in ("else", "elif") and skip_d == 1:
                            pp_nested += 1
                            k += 1
                            break
                    k += 1
                continue
            if pk in ("if", "ifdef", "ifndef"):
                pp_nested += 1
            elif pk == "endif":
                if pp_nested > 0:
                    pp_nested -= 1
            elif pk in ("else", "elif") and pp_nested == 0 and depth > 0:
                # An `#if` started BEFORE `open_ch`; skip its alternative `#else`/`#elif` branch to `#endif`
                skip_d = 1
                k += 1
                while k < limit and skip_d > 0:
                    if toks[k].kind == "PREPROC":
                        spk = _cpp_preproc_kind(toks[k])
                        if spk in ("if", "ifdef", "ifndef"):
                            skip_d += 1
                        elif spk == "endif":
                            skip_d -= 1
                    k += 1
                continue
            k += 1
            continue
        if t.text == open_ch:
            depth += 1
        elif t.text == close_ch:
            depth -= 1
            if depth <= 0:
                return k
        k += 1
    return limit - 1


def _cpp_skip_angles(toks: Sequence[_CppTok], idx: int, limit: int, *, allow_braces: bool = False) -> int:
    """Given `toks[idx].text == '<'`, return index of matching `'>'` (respecting `(...)` / `[...]`)."""
    depth = 0
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.text == "(":
            k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
            continue
        if t.text == "[":
            k = _cpp_match_balanced(toks, k, "[", "]", limit) + 1
            continue
        if allow_braces and t.text == "{" and depth > 0:
            # C++20 structural non-type template default initializer: `template<..., CameraAxes axes = {}>`
            close_b = _cpp_match_balanced(toks, k, "{", "}", limit)
            if close_b < limit and not any(toks[j].text == ";" for j in range(k + 1, close_b)):
                k = close_b + 1
                continue
        if t.text == "<":
            depth += 1
        elif t.text == ">":
            depth -= 1
            if depth <= 0:
                return k
        elif t.text in (";", "{", "}") and depth > 0:
            # Comparison `<`, not a template argument list
            return idx
        k += 1
    return limit - 1


def _cpp_skip_attributes(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Skip C++11 `[[...]]`, `alignas(...)`, `__attribute__((...))`, `__declspec(...)`."""
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            break
        if t.text == "[" and k + 1 < limit and toks[k + 1].text == "[":
            end_b = _cpp_match_balanced(toks, k, "[", "]", limit)
            k = end_b + 1
            continue
        if t.kind == "IDENT" and t.text in ("alignas", "__attribute__", "__declspec", "__launch_bounds__") and k + 1 < limit and toks[k + 1].text == "(":
            end_p = _cpp_match_balanced(toks, k + 1, "(", ")", limit)
            k = end_p + 1
            continue
        break
    return k


def _cpp_is_attr_macro(text: str) -> bool:
    """A Linux `__attr` or systemd `_attr_` attribute macro name (not a `__`-prefixed type / keyword)."""
    if text.startswith("__"):
        return text not in _CPP_DUNDER_NON_ATTR
    return bool(_CPP_UNDER_ATTR_RX.match(text))


def _cpp_leading_dunder_attr_end(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Index after `__attr(...)` at `idx` when it is an attribute before a return type, else -1.

    `__printf(2, 3) int log(...)` / `__realloc_size(2) void *grow(...)` are attributes: a type name
    follows the `)`. `void __fn(int a) __acquires(x) {` is a function named `__fn`: only attribute
    macros and qualifiers follow up to its `{` / `;`.
    """
    tok = toks[idx]
    if tok.kind != "IDENT" or not _cpp_is_attr_macro(tok.text):
        return -1
    if not (idx + 1 < limit and toks[idx + 1].text == "("):
        return -1
    close = _cpp_match_balanced(toks, idx + 1, "(", ")", limit)
    j = close + 1
    while j < limit:
        t = toks[j]
        if t.kind == "PREPROC" or (t.kind == "IDENT" and t.text in _CPP_QUAL_KW):
            j += 1
            continue
        if t.kind == "IDENT" and _cpp_is_attr_macro(t.text):
            j += 1
            if j < limit and toks[j].text == "(":
                j = _cpp_match_balanced(toks, j, "(", ")", limit) + 1
            continue
        return close + 1 if t.kind == "IDENT" else -1
    return -1


def _cpp_skip_requires_clause(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Skip a C++20 `requires <constraint>` clause starting at `toks[idx].text == 'requires'`."""
    k = idx + 1
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.kind == "IDENT" and t.text == "requires":
            # Nested C++20 requires-expression: `requires requires(T a) { a + a; }` or `requires requires { ... }`
            k += 1
            if k < limit and toks[k].text == "(":
                k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
            if k < limit and toks[k].text == "{":
                k = _cpp_match_balanced(toks, k, "{", "}", limit) + 1
        elif t.text == "(":
            # Parenthesized constraint `requires(A && B)` — never consume a following function body `{ ... }`
            k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
        elif t.text == "!":
            k += 1
            continue
        elif t.kind == "IDENT":
            # Qualified concept/trait name like `std::integral<T>` or `scalar_predicate<T>::is_bool`
            k += 1
            while k < limit:
                if toks[k].text == "::" and k + 1 < limit and toks[k + 1].kind == "IDENT":
                    k += 2
                elif toks[k].text == "<":
                    k = _cpp_skip_angles(toks, k, limit) + 1
                else:
                    break
        else:
            break
        if k < limit and toks[k].text in ("&&", "||"):
            k += 1
            continue
        break
    return k


def _cpp_match_preproc_if_end(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Return index of matching `#endif` for a `#if`/`#ifdef`/`#ifndef` at `idx`."""
    depth = 0
    for k in range(idx, limit):
        if toks[k].kind != "PREPROC":
            continue
        d = _cpp_preproc_kind(toks[k])
        if d in ("if", "ifdef", "ifndef"):
            depth += 1
        elif d == "endif":
            depth -= 1
            if depth <= 0:
                return k
    return limit - 1


def _cpp_is_include_only_if(toks: Sequence[_CppTok], idx: int, endif_idx: int) -> bool:
    """True when `#if ... #endif` contains only `#include` and nested conditional directives."""
    has_include = False
    for k in range(idx + 1, endif_idx):
        if toks[k].kind != "PREPROC":
            return False
        d = _cpp_preproc_kind(toks[k])
        if d == "include":
            has_include = True
        elif d not in ("if", "ifdef", "ifndef", "elif", "else", "endif"):
            return False
    return has_include


def _cpp_sig_text(lines: Sequence[str], start_line: int, end_line: int, doc: str = "") -> str:
    """Collapse a C/C++ declaration header into a concise one-line signature."""
    raw = " ".join(ln.strip() for ln in lines[start_line - 1 : end_line] if ln.strip())
    raw = raw.replace("( ", "(")
    # Strip trailing opening brace body if declaration and body share a line (keep empty `{}` init)
    brace_pos = raw.find("{")
    if brace_pos > 0 and raw[brace_pos : brace_pos + 2] != "{}" and not raw[:brace_pos].rstrip().endswith("="):
        raw = raw[:brace_pos].rstrip()
    raw = raw.rstrip(";").strip()
    if doc and len(raw) < 72:
        raw = f"{raw}  // {doc}"
    return _clip(raw)


def _cpp_skip_operator_name(toks: Sequence[_CppTok], op_idx: int, limit: int) -> tuple[str, int]:
    """Starting at `toks[op_idx].text == 'operator'`, return `(clean_op_name, next_idx)`."""
    k = op_idx + 1
    if k >= limit:
        return "operator", k
    # Call / subscript operators: operator() / operator[]
    if toks[k].text == "(" and k + 1 < limit and toks[k + 1].text == ")":
        return "operator()", k + 2
    if toks[k].text == "[" and k + 1 < limit and toks[k + 1].text == "]":
        return "operator[]", k + 2
    # new / delete / new[] / delete[]
    if toks[k].kind == "IDENT" and toks[k].text in ("new", "delete"):
        op_txt = toks[k].text
        k += 1
        if k + 1 < limit and toks[k].text == "[" and toks[k + 1].text == "]":
            op_txt += "[]"
            k += 2
        return f"operator_{op_txt}", k
    # Punctuation operators (including <<, >>, <=>, ->*, etc.)
    if toks[k].kind == "PUNCT":
        parts = [toks[k].text]
        k += 1
        if parts[0] in ("<", ">") and k < limit and toks[k].text == parts[0]:
            parts.append(toks[k].text)
            k += 1
            if k < limit and toks[k].text == "=":
                parts.append("=")
                k += 1
        return "operator" + "".join(parts), k
    # Conversion operator: `operator bool() const`, `operator std::string_view() const`
    conv_parts: list[str] = []
    while k < limit and toks[k].text not in ("(", ";", "{"):
        if toks[k].kind == "IDENT":
            conv_parts.append(toks[k].text)
        elif toks[k].text == "<":
            k = _cpp_skip_angles(toks, k, limit)
        k += 1
    suffix = "_".join(conv_parts[-2:]) if conv_parts else "conv"
    return f"operator_{suffix}", k


def _cpp_try_tag_decl(
    toks: Sequence[_CppTok],
    cur: int,
    limit: int,
) -> tuple[str, str, int, int, int] | None:
    """Check if `toks[cur]` starts a `struct`/`class`/`union`/`enum` definition or forward decl.

    Returns `(kw, name, open_brace_idx, close_brace_idx, semi_idx)` where `open_brace_idx == -1`
    for forward declarations, or `None` if this is a variable/function using an elaborated type.
    """
    kw = toks[cur].text
    if kw not in ("struct", "class", "union", "enum"):
        return None
    k = cur + 1
    if kw == "enum" and k < limit and toks[k].text in ("class", "struct"):
        kw = f"enum {toks[k].text}"
        k += 1
    k = _cpp_skip_attributes(toks, k, limit)

    # Collect tag name tokens before `:`, `{`, `;` (handles `GEX_API Widget final`, `Box<T*>`)
    name_parts: list[str] = []
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.text in ("{", ";", ":"):
            break
        if t.text in ("(", "=", "*", "&", "["):
            # Variable or function with elaborated return type (e.g. `struct Foo* make_foo()`)
            return None
        if t.text == "<":
            k = _cpp_skip_angles(toks, k, limit) + 1
            continue
        if t.kind == "IDENT":
            if _CPP_CAPS_MACRO_RX.match(t.text) and k + 1 < limit and toks[k + 1].text == "(":
                # Skip ALL-CAPS attribute/deprecation macro (`struct CCCL_DEPRECATED_BECAUSE("...") Foo`)
                k = _cpp_match_balanced(toks, k + 1, "(", ")", limit) + 1
                continue
            if t.text != "final":
                name_parts.append(t.text)
            k += 1
            continue
        if t.text == "::":
            if name_parts:
                name_parts.append(".")
            k += 1
            continue
        return None

    # Handle `GEX_API Widget` export macro before class/struct name
    if len(name_parts) >= 2 and "." not in name_parts:
        clean_name = name_parts[-1]
    else:
        clean_name = "".join(name_parts).strip(".")

    # Skip base-class list or enum underlying type `: ...` up to `{` or `;`
    if k < limit and toks[k].text == ":":
        k += 1
        while k < limit:
            t = toks[k]
            if t.kind == "PREPROC":
                k += 1
                continue
            if t.text in ("{", ";"):
                break
            if t.text == "<":
                k = _cpp_skip_angles(toks, k, limit) + 1
                continue
            if t.text == "(":
                k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
                continue
            k += 1

    if k >= limit:
        return None
    if toks[k].text == ";":
        return (kw, clean_name, -1, -1, k)
    if toks[k].text != "{":
        return None

    open_b = k
    close_b = _cpp_match_balanced(toks, open_b, "{", "}", limit)
    # Scan past closing `}` to trailing `;` (covers `typedef struct { ... } Alias;` or `struct S {} v;`)
    semi = close_b + 1
    while semi < limit and toks[semi].text != ";":
        if toks[semi].text == "{":
            semi = _cpp_match_balanced(toks, semi, "{", "}", limit)
        elif toks[semi].text == "(":
            semi = _cpp_match_balanced(toks, semi, "(", ")", limit)
        semi += 1
    if semi >= limit:
        semi = close_b
    return (kw, clean_name, open_b, close_b, semi)


def extract_cpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract C/C++ declarations with exact 1-based line spans using Python stdlib only.

    Extracts header doc/comment preamble, `#include` blocks, `namespace` / `extern "C"` blocks,
    `struct` / `class` / `union` / `enum` / `enum class` / `typedef struct` declarations,
    `static_assert` / `constexpr` / `#define` / `using` constants, and free/member function
    definitions & declarations (including templates, `inline`, `noexcept`, multi-line signatures,
    and string/comment-safe brace matching).
    """
    lines = source.splitlines()
    if not lines:
        return ()

    code_toks, comments = _cpp_tokenize("\n".join(lines))
    code_lines: set[int] = set()
    for t in code_toks:
        for ln in range(t.start_line, t.end_line + 1):
            code_lines.add(ln)

    # Map standalone comment spans (no code tokens on their lines) by end_line
    standalone_comments: list[_CppTok] = [
        c for c in comments if all(ln not in code_lines for ln in range(c.start_line, c.end_line + 1))
    ]
    comment_by_end: dict[int, _CppTok] = {c.end_line: c for c in standalone_comments}

    default_band = band or infer_se_band(path)
    type_band = band or ("TYPES" if default_band == "MODEL" else default_band)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    fnptr_ids: set[str] = set()  # function-pointer field events of the tag body being parsed

    def settle_fnptr_fields(before_len: int, keep: bool) -> bool:
        """Keep (big vtable struct) or drop (small struct) the function-pointer fields since `before_len`."""
        mine = {m.event_id for m in events[before_len:] if m.event_id in fnptr_ids}
        fnptr_ids.difference_update(mine)
        if mine and not keep:
            events[before_len:] = [m for m in events[before_len:] if m.event_id not in mine]
            seen.difference_update(mine)
            return False
        return bool(mine)

    def add_ev(
        name: str,
        kind: str,
        start: int,
        end: int,
        sig: str,
        *,
        ev_band: str | None = None,
        container_end_line: int = 0,
    ) -> str:
        # Guard against same-line semicolon-separated declarations (`OP(a); OP(b);`) violating strict disjointness
        if events and start <= events[-1].end_line:
            if end <= events[-1].end_line:
                return events[-1].event_id
            start = events[-1].end_line + 1
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(
            _make_event(
                path,
                eid,
                kind,
                start,
                end,
                sig,
                lines,
                ev_band or default_band,
                container_end_line=container_end_line,
            )
        )
        return eid

    def attached_doc(decl_line: int, floor: int) -> tuple[int, str]:
        s = decl_line
        doc_chunks: list[_CppTok] = []
        while s - 1 > floor:
            c = comment_by_end.get(s - 1)
            if c is None or c.start_line <= floor:
                break
            doc_chunks.append(c)
            s = c.start_line
        doc = ""
        for c in reversed(doc_chunks):
            cleaned = _cpp_clean_comment_line(c.text)
            if cleaned:
                doc = cleaned
                break
        return s, doc

    # --- Top-of-file header doc/comment preamble ---
    start_idx = 0
    top_floor = 0
    guard_name = ""
    first_non_preamble = 0
    while first_non_preamble < len(code_toks):
        t = code_toks[first_non_preamble]
        if t.kind != "PREPROC":
            break
        d = _cpp_preproc_kind(t)
        if d == "pragma":
            first_non_preamble += 1
            continue
        if d == "ifndef" and not guard_name and first_non_preamble + 1 < len(code_toks):
            m_if = _CPP_IFNDEF_RX.match(t.text)
            nxt = code_toks[first_non_preamble + 1]
            if m_if and nxt.kind == "PREPROC" and _cpp_preproc_kind(nxt) == "define":
                m_def = _CPP_DEFINE_RX.match(nxt.text.splitlines()[0])
                if m_def and m_def.group(1) == m_if.group(1) and not m_def.group(2).strip():
                    guard_name = m_if.group(1)
                    first_non_preamble += 2
                    continue
        break

    boundary_line = code_toks[first_non_preamble].start_line if first_non_preamble < len(code_toks) else len(lines) + 1
    pre_comments = [c for c in standalone_comments if c.end_line < boundary_line]
    if pre_comments:
        last_pre_line = max(
            [c.end_line for c in pre_comments]
            + [code_toks[k].end_line for k in range(first_non_preamble)]
        )
        next_is_preproc = first_non_preamble < len(code_toks) and code_toks[first_non_preamble].kind == "PREPROC"
        has_gap = boundary_line - last_pre_line > 1
        has_top_preproc = first_non_preamble > 0
        if has_top_preproc or next_is_preproc or has_gap or first_non_preamble >= len(code_toks):
            first_pre_line = min(
                [c.start_line for c in pre_comments]
                + [code_toks[k].start_line for k in range(first_non_preamble)]
            )
            doc_summary = next((_cpp_clean_comment_line(c.text) for c in pre_comments if _cpp_clean_comment_line(c.text)), "")
            add_ev("__doc__", "doc", first_pre_line, last_pre_line, _clip(doc_summary or lines[first_pre_line - 1].strip()))
            top_floor = last_pre_line
            start_idx = first_non_preamble
    elif first_non_preamble > 0:
        # Advance past empty header guards / standalone `#pragma once` so `#define GUARD` is not emitted as const
        start_idx = first_non_preamble
        top_floor = code_toks[first_non_preamble - 1].end_line

    def parse_scope(lo: int, hi: int, *, prefix: str, in_class: bool, floor: int) -> int:
        idx = lo
        while idx < hi:
            t = code_toks[idx]

            # Stray semicolons
            if t.text == ";":
                idx += 1
                continue

            # Class access specifiers: public: / protected: / private:
            if in_class and t.kind == "IDENT" and t.text in ("public", "protected", "private") and idx + 1 < hi and code_toks[idx + 1].text == ":":
                idx += 2
                continue

            # Preprocessor directives
            if t.kind == "PREPROC":
                d = _cpp_preproc_kind(t)
                # Group `#include` lines and include-only `#if ... #endif` wrappers
                is_inc_block = d == "include" or (
                    d in ("if", "ifdef", "ifndef")
                    and _cpp_is_include_only_if(code_toks, idx, _cpp_match_preproc_if_end(code_toks, idx, hi))
                )
                if is_inc_block:
                    inc_start_line = t.start_line
                    inc_end_line = t.end_line
                    headers: list[str] = []
                    k = idx
                    while k < hi and code_toks[k].kind == "PREPROC":
                        dk = _cpp_preproc_kind(code_toks[k])
                        if dk == "include":
                            m_h = _CPP_INCLUDE_HDR_RX.match(code_toks[k].text)
                            if m_h:
                                headers.append(m_h.group(1))
                            inc_end_line = code_toks[k].end_line
                            k += 1
                            continue
                        if dk in ("if", "ifdef", "ifndef"):
                            end_if = _cpp_match_preproc_if_end(code_toks, k, hi)
                            if _cpp_is_include_only_if(code_toks, k, end_if):
                                for j in range(k + 1, end_if):
                                    m_h = _CPP_INCLUDE_HDR_RX.match(code_toks[j].text)
                                    if m_h:
                                        headers.append(m_h.group(1))
                                inc_end_line = code_toks[end_if].end_line
                                k = end_if + 1
                                continue
                        break
                    sig = _clip("imports: " + ", ".join(dict.fromkeys(headers))) if headers else _clip(t.text)
                    add_ev(f"{prefix}imports", "imports", inc_start_line, inc_end_line, sig)
                    floor = max(floor, inc_end_line)
                    idx = k
                    continue

                if d == "define":
                    first_ln = t.text.splitlines()[0]
                    m_def = _CPP_DEFINE_RX.match(first_ln)
                    if m_def:
                        macro_name = m_def.group(1)
                        macro_body = m_def.group(2).strip()
                        if macro_name == guard_name and not macro_body:
                            idx += 1
                            continue
                        s_line, doc = attached_doc(t.start_line, floor)
                        sig = _clip(first_ln.strip() + (" ..." if t.end_line > t.start_line else "") + (f"  // {doc}" if doc and len(first_ln) < 70 else ""))
                        add_ev(f"{prefix}{macro_name}", "const", s_line, t.end_line, sig)
                        floor = max(floor, t.end_line)
                    idx += 1
                    continue

                # Other preprocessor directives (#if, #ifdef, #else, #endif, #pragma, #undef, etc.)
                idx += 1
                continue

            # extern "C" { ... } block
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text == "extern"
                and idx + 2 < hi
                and code_toks[idx + 1].kind == "STRING"
                and code_toks[idx + 2].text == "{"
            ):
                lang_lit = code_toks[idx + 1].text
                open_b = idx + 2
                close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                close_line = code_toks[close_b].end_line
                open_line = code_toks[open_b].start_line
                s_line, doc = attached_doc(t.start_line, floor)
                lang_slug = re.sub(r"[^a-z0-9]+", "_", lang_lit.lower()).strip("_") or "c"
                sig = _clip(f"extern {lang_lit} {{" + (f"  // {doc}" if doc else ""))
                if open_line >= close_line:
                    add_ev(f"{prefix}extern_{lang_slug}", "block", s_line, close_line, sig, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue
                before_len = len(events)
                hdr_idx = len(events)
                add_ev(f"{prefix}extern_{lang_slug}", "block", s_line, open_line, sig, container_end_line=close_line)
                hdr_added = len(events) > before_len
                parse_scope(open_b + 1, close_b, prefix=prefix, in_class=False, floor=open_line)
                if hdr_added and len(events) == before_len + 1:
                    # Empty extern block -> cover full span (preserving any start_line clamp)
                    ev = events[hdr_idx]
                    events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                floor = max(floor, close_line)
                idx = close_b + 1
                continue

            # Bare namespace/guard/warning marker on its own line (`CUB_NAMESPACE_BEGIN`, `DISABLE_WARNING_PUSH`, `ddspp_warning_..._begin`)
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text not in ("inline", "export")
                and (idx + 1 >= hi or code_toks[idx + 1].start_line > t.end_line)
            ):
                is_caps_macro = bool(_CPP_CAPS_MACRO_RX.match(t.text))
                is_lower_guard = (not is_caps_macro) and (
                    t.text.lower().endswith(("_begin", "_end", "_open", "_close", "_namespace", "_push", "_pop"))
                    or "_" in t.text
                )
                if is_caps_macro or is_lower_guard:
                    nxt = idx + 1
                    while nxt < hi and (
                        code_toks[nxt].kind == "PREPROC"
                        or (
                            code_toks[nxt].kind == "IDENT"
                            and (
                                _CPP_CAPS_MACRO_RX.match(code_toks[nxt].text)
                                or code_toks[nxt].text.lower().endswith(("_begin", "_end", "_push", "_pop", "_namespace"))
                            )
                            and (nxt + 1 >= hi or code_toks[nxt + 1].start_line > code_toks[nxt].end_line)
                        )
                    ):
                        nxt += 1
                    nxt_is_decl_kw = (
                        nxt < hi
                        and code_toks[nxt].kind == "IDENT"
                        and code_toks[nxt].text in ("namespace", "template", "class", "struct", "union", "enum", "using", "typedef", "extern")
                    )
                    nxt_is_ns_or_ext = (
                        nxt < hi
                        and code_toks[nxt].kind == "IDENT"
                        and code_toks[nxt].text in ("namespace", "extern")
                    )
                    if is_caps_macro:
                        is_ns_marker = t.text.endswith(("_BEGIN", "_END", "_OPEN", "_CLOSE", "_NAMESPACE", "_NS", "_PUSH", "_POP")) or nxt >= hi or nxt_is_decl_kw
                    else:
                        is_ns_marker = nxt_is_ns_or_ext or nxt >= hi or (
                            t.text.lower().endswith(("_begin", "_end", "_open", "_close", "_namespace", "_push", "_pop")) and nxt_is_decl_kw
                        )
                    if is_ns_marker:
                        add_ev(f"{prefix}{t.text}", "const", t.start_line, t.end_line, _cpp_sig_text(lines, t.start_line, t.end_line))
                        floor = max(floor, t.end_line)
                        idx += 1
                        continue

            # C++20 `export { ... }` module export block
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text == "export"
                and idx + 1 < hi
                and code_toks[idx + 1].text == "{"
            ):
                open_b = idx + 1
                close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                open_line = code_toks[open_b].start_line
                close_line = code_toks[close_b].end_line
                s_line, doc = attached_doc(t.start_line, floor)
                sig = _clip("export {" + (f"  // {doc}" if doc else ""))
                if open_line >= close_line:
                    add_ev(f"{prefix}export@L{s_line}", "block", s_line, close_line, sig, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue
                before_len = len(events)
                hdr_idx = len(events)
                add_ev(f"{prefix}export@L{s_line}", "block", s_line, open_line, sig, container_end_line=close_line)
                hdr_added = len(events) > before_len
                parse_scope(open_b + 1, close_b, prefix=prefix, in_class=False, floor=open_line)
                if hdr_added and len(events) == before_len + 1:
                    ev = events[hdr_idx]
                    events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                floor = max(floor, close_line)
                idx = close_b + 1
                continue

            # [export] [inline] namespace [a::b] { ... } or namespace alias = ...;
            ns_tok_idx = idx
            if not in_class and t.kind == "IDENT" and t.text == "export" and idx + 1 < hi:
                ns_tok_idx = idx + 1
            nt = code_toks[ns_tok_idx] if ns_tok_idx < hi else t
            if not in_class and (
                (nt.kind == "IDENT" and nt.text == "namespace")
                or (nt.kind == "IDENT" and nt.text == "inline" and ns_tok_idx + 1 < hi and code_toks[ns_tok_idx + 1].text == "namespace")
            ):
                k = ns_tok_idx + (2 if nt.text == "inline" else 1)
                ns_parts: list[str] = []
                while k < hi:
                    tk = code_toks[k]
                    if tk.text == "[" and k + 1 < hi and code_toks[k + 1].text == "[":
                        k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                        continue
                    if tk.kind == "IDENT" and k + 1 < hi and code_toks[k + 1].text == "(":
                        k = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi) + 1
                        continue
                    if tk.kind == "IDENT":
                        ns_parts.append(tk.text)
                        k += 1
                        continue
                    if tk.text == "::":
                        k += 1
                        continue
                    if tk.text == "$" and k + 1 < hi and code_toks[k + 1].text == "{":
                        end_ph = _cpp_match_balanced(code_toks, k + 1, "{", "}", hi)
                        ph_txt = "".join(c.text for c in code_toks[k + 2 : end_ph]).strip()
                        if ph_txt:
                            ns_parts.append(ph_txt)
                        k = end_ph + 1
                        continue
                    if tk.text == "@" and k + 2 < hi and code_toks[k + 1].kind == "IDENT" and code_toks[k + 2].text == "@":
                        ns_parts.append(code_toks[k + 1].text)
                        k += 3
                        continue
                    break
                if k < hi and code_toks[k].text == "=":
                    semi = k + 1
                    while semi < hi and code_toks[semi].text != ";":
                        semi += 1
                    end_l = code_toks[min(semi, hi - 1)].end_line
                    s_line, doc = attached_doc(t.start_line, floor)
                    alias = ns_parts[0] if ns_parts else f"namespace@L{s_line}"
                    add_ev(f"{prefix}{alias}", "const", s_line, end_l, _cpp_sig_text(lines, t.start_line, end_l, doc))
                    floor = max(floor, end_l)
                    idx = semi + 1
                    continue
                if k < hi and code_toks[k].text == "{":
                    open_b = k
                    close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                    open_line = code_toks[open_b].start_line
                    close_line = code_toks[close_b].end_line
                    s_line, doc = attached_doc(t.start_line, floor)
                    ns_label = "::".join(ns_parts)
                    ns_name = ".".join(ns_parts) if ns_parts else "anonymous_namespace"
                    child_prefix = f"{prefix}{ns_name}." if ns_parts else prefix
                    sig = _clip((f"namespace {ns_label} {{" if ns_label else "namespace {") + (f"  // {doc}" if doc else ""))
                    if open_line >= close_line:
                        add_ev(f"{prefix}{ns_name}", "block", s_line, close_line, sig, container_end_line=close_line)
                        floor = max(floor, close_line)
                        idx = close_b + 1
                        continue
                    before_len = len(events)
                    hdr_idx = len(events)
                    add_ev(f"{prefix}{ns_name}", "block", s_line, open_line, sig, container_end_line=close_line)
                    hdr_added = len(events) > before_len
                    parse_scope(open_b + 1, close_b, prefix=child_prefix, in_class=False, floor=open_line)
                    if hdr_added and len(events) == before_len + 1:
                        ev = events[hdr_idx]
                        events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue

            # Namespace-opening macro scope at file/namespace level, e.g. `BOOST_STL_INTERFACES_NAMESPACE_V1 { ... }`
            if (
                not in_class
                and t.kind == "IDENT"
                and "_" in t.text
                and t.text.isupper()
                and t.text not in _CPP_NON_FUNC_NAMES
                and idx + 1 < hi
                and code_toks[idx + 1].text == "{"
            ):
                open_b = idx + 1
                close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                open_line = code_toks[open_b].start_line
                close_line = code_toks[close_b].end_line
                has_semi_after = close_b + 1 < hi and code_toks[close_b + 1].text == ";"
                if close_line > open_line and not has_semi_after:
                    s_line, doc = attached_doc(t.start_line, floor)
                    sig = _clip(f"{t.text} {{" + (f"  // {doc}" if doc else ""))
                    before_len = len(events)
                    hdr_idx = len(events)
                    add_ev(f"{prefix}{t.text}", "block", s_line, open_line, sig, container_end_line=close_line)
                    hdr_added = len(events) > before_len
                    parse_scope(open_b + 1, close_b, prefix=f"{prefix}{t.text}.", in_class=False, floor=max(floor, open_line))
                    if hdr_added and len(events) == before_len + 1:
                        ev = events[hdr_idx]
                        events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue

            # static_assert(...) / _Static_assert(...)
            if t.kind == "IDENT" and t.text in ("static_assert", "_Static_assert"):
                k = idx + 1
                if k < hi and code_toks[k].text == "(":
                    k = _cpp_match_balanced(code_toks, k, "(", ")", hi) + 1
                while k < hi and code_toks[k].text != ";":
                    k += 1
                end_l = code_toks[min(k, hi - 1)].end_line
                s_line, doc = attached_doc(t.start_line, floor)
                add_ev(f"{prefix}static_assert@L{s_line}", "const", s_line, end_l, _cpp_sig_text(lines, t.start_line, end_l, doc))
                floor = max(floor, end_l)
                idx = k + 1
                continue

            # Track optional C++20 `export` and `template <...> [requires ...]` prefix
            decl_start = idx
            cur = idx
            if (
                not in_class
                and cur + 1 < hi
                and code_toks[cur].kind == "IDENT"
                and code_toks[cur].text == "export"
                and not (code_toks[cur + 1].kind == "IDENT" and code_toks[cur + 1].text in ("module", "import"))
            ):
                cur += 1
            has_template = False
            while cur < hi and code_toks[cur].kind == "IDENT" and code_toks[cur].text == "template":
                if cur + 1 < hi and code_toks[cur + 1].text == "<":
                    has_template = True
                    cur = _cpp_skip_angles(code_toks, cur + 1, hi, allow_braces=True) + 1
                    if cur < hi and code_toks[cur].kind == "IDENT" and code_toks[cur].text == "requires":
                        cur = _cpp_skip_requires_clause(code_toks, cur, hi)
                else:
                    break
            cur = _cpp_skip_attributes(code_toks, cur, hi)
            # Skip ALL-CAPS constraint/export macros right after `template <...>` (e.g., `DEAL_II_CXX20_REQUIRES((...))`)
            while (
                has_template
                and cur + 1 < hi
                and code_toks[cur].kind == "IDENT"
                and _CPP_CAPS_MACRO_RX.match(code_toks[cur].text)
                and code_toks[cur + 1].text == "("
            ):
                after_m = _cpp_match_balanced(code_toks, cur + 1, "(", ")", hi) + 1
                if after_m < hi and code_toks[after_m].text not in (";", "{", "}"):
                    cur = _cpp_skip_attributes(code_toks, after_m, hi)
                else:
                    break
            if cur >= hi:
                break

            ct = code_toks[cur]

            # `using` alias or using-declaration group
            if ct.kind == "IDENT" and ct.text == "using":
                # Check if `using Alias = Type;` vs `using foo::bar;` / `using namespace x;`
                scan = cur + 1
                has_eq = False
                while scan < hi and code_toks[scan].text != ";":
                    if code_toks[scan].text == "=":
                        has_eq = True
                    elif code_toks[scan].text == "<":
                        scan = _cpp_skip_angles(code_toks, scan, hi)
                    elif code_toks[scan].text == "(":
                        scan = _cpp_match_balanced(code_toks, scan, "(", ")", hi)
                    scan += 1
                end_l = code_toks[min(scan, hi - 1)].end_line
                s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                if has_eq and cur + 1 < hi and code_toks[cur + 1].kind == "IDENT":
                    alias = code_toks[cur + 1].text
                    add_ev(f"{prefix}{alias}", "const", s_line, end_l, _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc), ev_band=type_band)
                    floor = max(floor, end_l)
                    idx = scan + 1
                    continue
                if not in_class and not has_template:
                    # Group consecutive non-alias `using ...;` lines
                    grp_end = scan
                    nxt = scan + 1
                    while nxt < hi and code_toks[nxt].kind == "IDENT" and code_toks[nxt].text == "using":
                        s2 = nxt + 1
                        eq2 = False
                        while s2 < hi and code_toks[s2].text != ";":
                            if code_toks[s2].text == "=":
                                eq2 = True
                            s2 += 1
                        if eq2:
                            break
                        grp_end = s2
                        nxt = s2 + 1
                    end_l = code_toks[min(grp_end, hi - 1)].end_line
                    add_ev(f"{prefix}using", "const", s_line, end_l, _cpp_sig_text(lines, code_toks[decl_start].start_line, code_toks[decl_start].start_line, doc))
                    floor = max(floor, end_l)
                    idx = grp_end + 1
                    continue
                idx = scan + 1
                continue

            # `typedef` (including `typedef struct { ... } Alias;` and `typedef enum { ... } Alias;`)
            if ct.kind == "IDENT" and ct.text == "typedef":
                k = _cpp_skip_attributes(code_toks, cur + 1, hi)
                if k < hi and code_toks[k].kind == "IDENT" and code_toks[k].text in ("struct", "class", "union", "enum"):
                    tag_info = _cpp_try_tag_decl(code_toks, k, hi)
                    if tag_info is not None:
                        kw, tag_name, open_b, close_b, semi = tag_info
                        alias = ""
                        if close_b != -1:
                            for j in range(semi - 1, close_b, -1):
                                if code_toks[j].kind == "IDENT":
                                    alias = code_toks[j].text
                                    break
                        name = alias or tag_name or f"{kw}@L{code_toks[decl_start].start_line}"
                        end_l = code_toks[semi].end_line
                        s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                        hdr_end_l = code_toks[open_b].start_line if open_b != -1 else end_l
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, hdr_end_l, doc)
                        td_eid = f"{path}::{prefix}{name}"
                        if (
                            open_b != -1
                            and not kw.startswith("enum")
                            and end_l - s_line + 1 >= _CPP_FNPTR_SPLIT_MIN_LINES
                            and td_eid not in seen
                        ):
                            # Big `typedef struct { ret (*fn)(...); ... } Vtable;`: header + one event per function pointer
                            before_len = len(events)
                            parse_scope(open_b + 1, close_b, prefix=f"{prefix}{name}.", in_class=True, floor=hdr_end_l)
                            if settle_fnptr_fields(before_len, True) and td_eid not in seen:
                                head_end = events[before_len].start_line - 1
                                while head_end > s_line and not lines[head_end - 1].strip():
                                    head_end -= 1
                                cls_start = s_line
                                if before_len > 0 and cls_start <= events[before_len - 1].end_line:
                                    cls_start = events[before_len - 1].end_line + 1
                                if cls_start <= max(s_line, head_end) and cls_start < events[before_len].start_line:
                                    seen.add(td_eid)
                                    events.insert(
                                        before_len,
                                        _make_event(path, td_eid, "class", cls_start, max(cls_start, head_end), sig, lines, type_band, container_end_line=end_l),
                                    )
                                last_m_end = max(m.end_line for m in events[before_len:])
                                tail_toks = [
                                    tok for tok in code_toks[open_b + 1 : close_b]
                                    if tok.start_line > last_m_end and tok.kind != "PREPROC"
                                ]
                                if tail_toks:
                                    tail_start = tail_toks[0].start_line
                                    tail_sig = _cpp_sig_text(lines, tail_start, tail_start)
                                    if end_l > tail_start and not tail_sig.endswith("..."):
                                        tail_sig = _clip(tail_sig + " ...")
                                    add_ev(f"{prefix}{name}._fields", "const", tail_start, end_l, tail_sig, ev_band=default_band)
                                floor = max(floor, end_l)
                                idx = semi + 1
                                continue
                            for m in events[before_len:]:
                                seen.discard(m.event_id)
                            del events[before_len:]
                        add_ev(f"{prefix}{name}", "class" if open_b != -1 else "const", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue
                # Plain typedef `typedef uint64_t my_int;` or `typedef void (*Fn)(int);`
                semi = cur + 1
                while semi < hi and code_toks[semi].text != ";":
                    if code_toks[semi].text == "(":
                        semi = _cpp_match_balanced(code_toks, semi, "(", ")", hi)
                    elif code_toks[semi].text == "{":
                        semi = _cpp_match_balanced(code_toks, semi, "{", "}", hi)
                    semi += 1
                end_l = code_toks[min(semi, hi - 1)].end_line
                td_name = ""
                for j in range(min(semi, hi) - 1, cur, -1):
                    if code_toks[j].kind == "IDENT":
                        td_name = code_toks[j].text
                        break
                s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                add_ev(
                    f"{prefix}{td_name or f'typedef@L{s_line}'}",
                    "const",
                    s_line,
                    end_l,
                    _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc),
                    ev_band=type_band,
                )
                floor = max(floor, end_l)
                idx = semi + 1
                continue

            # C++/CLI managed type prefixes: `[public|private|internal] [ref|value|interface] (class|struct|enum)`
            tag_cur = cur
            if ct.kind == "IDENT" and ct.text in ("public", "private", "internal", "ref", "value", "interface"):
                _scan = cur
                if _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("public", "private", "internal"):
                    _scan += 1
                if _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("ref", "value", "interface"):
                    _scan += 1
                if _scan > cur and _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("class", "struct", "enum"):
                    tag_cur = _scan

            # `struct` / `class` / `union` / `enum` / `enum class` definition or forward decl
            if code_toks[tag_cur].kind == "IDENT" and code_toks[tag_cur].text in ("struct", "class", "union", "enum"):
                tag_info = _cpp_try_tag_decl(code_toks, tag_cur, hi)
                if tag_info is not None:
                    kw, tag_name, open_b, close_b, semi = tag_info
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[semi].end_line
                    name = tag_name or f"{kw.replace(' ', '_')}@L{s_line}"

                    # Forward declaration (`struct Foo;`)
                    if open_b == -1:
                        if not in_class:
                            add_ev(
                                f"{prefix}{name}",
                                "const",
                                s_line,
                                end_l,
                                _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc),
                                ev_band=type_band,
                            )
                            floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    hdr_end_l = code_toks[open_b].start_line
                    sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, hdr_end_l, doc)

                    # Enums or single-line structs/classes -> single atomic event
                    if kw.startswith("enum") or code_toks[open_b].start_line >= code_toks[close_b].end_line:
                        add_ev(f"{prefix}{name}", "class", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    # Multi-line struct/class/union: inspect members
                    before_len = len(events)
                    # Temporarily collect member events by parsing body
                    child_prefix = f"{prefix}{name}."
                    parse_scope(open_b + 1, close_b, prefix=child_prefix, in_class=True, floor=hdr_end_l)
                    settle_fnptr_fields(before_len, end_l - s_line + 1 >= _CPP_FNPTR_SPLIT_MIN_LINES)
                    member_evs = events[before_len:]
                    has_rich_members = any(m.kind in ("method", "class") for m in member_evs)

                    if not has_rich_members or member_evs[0].start_line <= s_line:
                        # Pure POD data struct (no methods/nested classes) or single-line inline-member header
                        # (`class Foo{public: int f(){`) -> one whole disjoint TYPES/class event
                        del events[before_len:]
                        # Clean seen set of any member IDs we dropped (e.g. inner static_assert)
                        for m in member_evs:
                            seen.discard(m.event_id)
                        add_ev(f"{prefix}{name}", "class", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    # Class/struct with methods -> insert header event before members, plus optional trailing `_fields`
                    first_m = member_evs[0]
                    head_end = first_m.start_line - 1
                    while head_end > s_line and not lines[head_end - 1].strip():
                        head_end -= 1
                    head_end = max(s_line, head_end)
                    cls_start = s_line
                    if before_len > 0 and cls_start <= events[before_len - 1].end_line:
                        cls_start = events[before_len - 1].end_line + 1
                    cls_eid = f"{path}::{prefix}{name}"
                    if cls_eid in seen:
                        cls_eid = f"{cls_eid}@L{s_line}"
                        # Update member prefixes if class was deduplicated
                        old_pfx = f"{path}::{prefix}{name}."
                        new_pfx = f"{cls_eid}."
                        for mi in range(before_len, len(events)):
                            me = events[mi]
                            if me.event_id.startswith(old_pfx):
                                seen.discard(me.event_id)
                                new_id = new_pfx + me.event_id[len(old_pfx) :]
                                seen.add(new_id)
                                events[mi] = replace(me, event_id=new_id)
                    if cls_start <= head_end and cls_start < first_m.start_line:
                        seen.add(cls_eid)
                        cls_ev = _make_event(
                            path,
                            cls_eid,
                            "class",
                            cls_start,
                            head_end,
                            sig,
                            lines,
                            default_band,
                            container_end_line=end_l,
                        )
                        events.insert(before_len, cls_ev)

                    # Emit trailing data fields block if tokens exist after the last member before closing `}`
                    last_m_end = max(m.end_line for m in events[before_len:])
                    tail_toks = [
                        tok for tok in code_toks[open_b + 1 : close_b]
                        if tok.start_line > last_m_end and tok.kind != "PREPROC"
                    ]
                    if tail_toks:
                        tail_start = tail_toks[0].start_line
                        tail_sig = _cpp_sig_text(lines, tail_start, tail_start)
                        if end_l > tail_start and not tail_sig.endswith("..."):
                            tail_sig = _clip(tail_sig + " ...")
                        tail_sym = cls_eid.split("::", 1)[1] + "._fields"
                        add_ev(tail_sym, "const", tail_start, end_l, tail_sig, ev_band=default_band)

                    floor = max(floor, end_l)
                    idx = semi + 1
                    continue

            # --- General declaration: free/member function OR constant/variable/field ---
            # Skip `friend ...;` inside class
            if in_class and ct.kind == "IDENT" and ct.text == "friend":
                k = cur + 1
                while k < hi and code_toks[k].text not in (";", "{"):
                    if code_toks[k].text == "(":
                        k = _cpp_match_balanced(code_toks, k, "(", ")", hi)
                    k += 1
                if k < hi and code_toks[k].text == "{":
                    k = _cpp_match_balanced(code_toks, k, "{", "}", hi)
                idx = k + 1
                continue

            # Scan forward to distinguish function vs variable/constant
            k = cur
            paren_idx = -1
            paren_close = -1
            eq_before_paren = False
            op_name: str | None = None
            wrapped_name = ""
            seen_brace_init = False
            while k < hi:
                tk = code_toks[k]
                if tk.kind == "PREPROC":
                    k += 1
                    continue
                if tk.text == "[" and k + 1 < hi and code_toks[k + 1].text == "[":
                    k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                    continue
                if tk.kind == "IDENT" and tk.text in _CPP_ATTR_KW and k + 1 < hi and code_toks[k + 1].text == "(":
                    k = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi) + 1
                    continue
                if tk.kind == "IDENT" and tk.text.startswith("_"):
                    # Leading systemd `_printf_(7, 8)` / Linux attribute-with-parens (`__printf(2, 3) int fn(...)`): not the parameter list
                    attr_end = _cpp_leading_dunder_attr_end(code_toks, k, hi)
                    if attr_end != -1:
                        k = attr_end
                        continue
                if tk.kind == "IDENT" and (_CPP_CAPS_MACRO_RX.match(tk.text) or tk.text[0].isupper()) and k + 1 < hi and code_toks[k + 1].text == "(":
                    # Inline attribute/return-type/pack macro on same line (`METHODDEF(int) fn(...)`, `ElfW(Phdr) *fill(...)`, `BROTLI_MODEL("small") uint32_t x`)
                    # Never swallow constructors (`Foo::Foo() = default`, `~Foo()`), or macro-wrapped fn names (`MICROPY_WRAP(fn)(args)`)!
                    prev_t = code_toks[k - 1].text if k > cur else ""
                    end_p = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi)
                    if (
                        prev_t not in ("::", "~")
                        and end_p + 1 < hi
                        and code_toks[end_p + 1].start_line == code_toks[end_p].end_line
                        and code_toks[end_p + 1].text not in ("{", ";", ":", "->", "(", "=")
                    ):
                        if _CPP_CAPS_MACRO_RX.match(tk.text):
                            k = end_p + 1
                            continue
                        # Mixed-case return-type wrapper (`ElfW(Word) elf_hash(...)`, `ElfW(Phdr) *fill_phdr(...)`):
                        # must be followed on same line by optional `*`/`&` + non-keyword/non-CAPS ident + `(` before any `:`/`=`/`{`
                        j = end_p + 1
                        while j < hi and code_toks[j].start_line == code_toks[end_p].end_line and code_toks[j].text in ("*", "&", "const", "volatile"):
                            j += 1
                        if (
                            j + 1 < hi
                            and code_toks[j].start_line == code_toks[end_p].end_line
                            and code_toks[j].kind == "IDENT"
                            and code_toks[j].text not in _CPP_QUAL_KW
                            and code_toks[j].text != "requires"
                            and code_toks[j].text not in _CPP_NON_FUNC_NAMES
                            and not _CPP_CAPS_MACRO_RX.match(code_toks[j].text)
                            and code_toks[j + 1].text == "("
                        ):
                            k = end_p + 1
                            continue
                if tk.kind == "IDENT" and k > cur and k + 1 < hi and code_toks[k + 1].text == "(":
                    # Lowercase attribute macro between return type and fn name, even across a newline:
                    # `static void printflike(3, 4)\n format_log1(...) {` (tmux), `static void v_matchproto_(f)\n fn(...) {` (varnish)
                    prev_t = code_toks[k - 1].text
                    if prev_t not in ("::", "~") and not _CPP_CAPS_MACRO_RX.match(tk.text):
                        end_p = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi)
                        j = end_p + 1
                        while j < hi and (code_toks[j].kind == "PREPROC" or code_toks[j].text in ("*", "&", "const", "volatile")):
                            j += 1
                        if (
                            j + 1 < hi
                            and code_toks[j].kind == "IDENT"
                            and code_toks[j].text not in _CPP_QUAL_KW
                            and code_toks[j].text not in _CPP_ATTR_KW
                            and code_toks[j].text != "requires"
                            and code_toks[j].text not in _CPP_NON_FUNC_NAMES
                            and not _cpp_is_attr_macro(code_toks[j].text)
                            and not _CPP_CAPS_MACRO_RX.match(code_toks[j].text)
                            and code_toks[j + 1].text == "("
                        ):
                            k = end_p + 1
                            continue
                if tk.kind == "IDENT" and tk.text == "operator":
                    op_name, k = _cpp_skip_operator_name(code_toks, k, hi)
                    continue
                if tk.kind == "IDENT" and tk.text in ("enum", "struct", "union") and k + 1 < hi and code_toks[k + 1].text == "{":
                    # Inline anonymous return/variable type: `static enum { A, B } fn(int x) { ... }`
                    end_tag = _cpp_match_balanced(code_toks, k + 1, "{", "}", hi)
                    if end_tag + 1 < hi and code_toks[end_tag + 1].text != ";":
                        k = end_tag + 1
                        continue
                if tk.text == "<":
                    end_ang = _cpp_skip_angles(code_toks, k, hi)
                    k = end_ang + 1
                    continue
                if tk.text == "[":
                    k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                    continue
                if tk.text == "=":
                    eq_before_paren = True
                    break
                if tk.text == ";":
                    break
                if tk.text == "{":
                    seen_brace_init = True
                    break
                if tk.text == "(":
                    paren_idx = k
                    paren_close = _cpp_match_balanced(code_toks, k, "(", ")", hi)
                    # Macro-wrapped / parenthesized function name: `POname(clFoo)(cl_kernel k) {`
                    # or multi-arg `int WDECL(__vf, printf_unlocked_l)(FILE *fp, ...) {`
                    nxt = paren_close + 1
                    while nxt < hi and code_toks[nxt].kind == "PREPROC":
                        nxt += 1
                    inner_idents = [
                        code_toks[m].text
                        for m in range(paren_idx + 1, paren_close)
                        if code_toks[m].kind == "IDENT"
                    ]
                    if (
                        inner_idents
                        and len(inner_idents) <= 4
                        and all(
                            code_toks[m].kind == "IDENT" or code_toks[m].text == ","
                            for m in range(paren_idx + 1, paren_close)
                        )
                        and paren_idx - 1 >= cur
                        and code_toks[paren_idx - 1].kind == "IDENT"
                        and nxt < hi
                        and code_toks[nxt].text == "("
                    ):
                        wrapped_name = inner_idents[-1]
                        paren_idx = nxt
                        paren_close = _cpp_match_balanced(code_toks, nxt, "(", ")", hi)
                    break
                k += 1

            # Function-pointer declarator `ret (*name)(params)` / `ret (CONV *name[N])(params)`
            fnptr_name = ""
            if (
                paren_idx != -1
                and not eq_before_paren
                and not wrapped_name
                and paren_close + 1 < hi
                and code_toks[paren_close + 1].text == "("
            ):
                j = paren_idx + 1
                while j < paren_close and (code_toks[j].kind == "IDENT" or code_toks[j].text == "::"):
                    j += 1
                if j < paren_close and code_toks[j].text in ("*", "^"):
                    while j < paren_close and code_toks[j].text in ("*", "^", "const", "volatile"):
                        j += 1
                    if j < paren_close and code_toks[j].kind == "IDENT":
                        fnptr_name = code_toks[j].text

            is_func = False
            func_end_idx = k
            func_sig_end_line = code_toks[min(k, hi - 1)].end_line

            if paren_idx != -1 and not eq_before_paren:
                # Inspect what follows the parameter list `)`
                after = paren_close + 1
                saw_func_qual = False
                saw_func_try = False
                while after < hi:
                    at = code_toks[after]
                    if at.kind == "PREPROC":
                        # `#ifdef A \n void fn(int a) \n #else \n void fn(int a, int b) \n #endif \n {`:
                        # skip alternative `#else`/`#elif` header branch straight to its matching `#endif`
                        if _cpp_preproc_kind(at) in ("else", "elif"):
                            pdepth = 1
                            after += 1
                            while after < hi and pdepth > 0:
                                if code_toks[after].kind == "PREPROC":
                                    pk = _cpp_preproc_kind(code_toks[after])
                                    if pk in ("if", "ifdef", "ifndef"):
                                        pdepth += 1
                                    elif pk == "endif":
                                        pdepth -= 1
                                after += 1
                            continue
                        after += 1
                        continue
                    if at.text == "[" and after + 1 < hi and code_toks[after + 1].text == "[":
                        after = _cpp_match_balanced(code_toks, after, "[", "]", hi) + 1
                        continue
                    if at.kind == "IDENT" and at.text in _CPP_QUAL_KW:
                        saw_func_qual = True
                        after += 1
                        if at.text in ("noexcept", "throw") and after < hi and code_toks[after].text == "(":
                            after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                        continue
                    if at.kind == "IDENT" and at.text in _CPP_ATTR_KW and after + 1 < hi and code_toks[after + 1].text == "(":
                        # Trailing `__attribute__((noreturn))` / `__declspec(...)` after the parameter list
                        after = _cpp_match_balanced(code_toks, after + 1, "(", ")", hi) + 1
                        continue
                    if at.kind == "IDENT" and ((at.text.startswith("__") and len(at.text) > 2) or _CPP_UNDER_ATTR_RX.match(at.text)):
                        # Trailing Linux / GCC / Sparse attribute macro, with or without arguments:
                        # `__acquires(ctx->lock)`, `__releases(...)`, `__must_hold(...)`, `__cold`, `__latent_entropy`
                        after += 1
                        if after < hi and code_toks[after].text == "(":
                            after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                        continue
                    if (
                        at.kind == "IDENT"
                        and _CPP_CAPS_MACRO_RX.match(at.text)
                        and after + 1 < hi
                        and code_toks[after + 1].text == "("
                        and not (not in_class and paren_idx - 1 == cur and _CPP_CAPS_MACRO_RX.match(code_toks[cur].text))
                    ):
                        # Trailing ALL-CAPS attribute macro with arguments after parameter list:
                        # `static void ICCComputeMD5(...) JPEGLI_NO_SANITIZE("unsigned-integer-overflow") {`
                        # `void Lock() ABSL_EXCLUSIVE_LOCKS_REQUIRED(mu_) const {`
                        after = _cpp_match_balanced(code_toks, after + 1, "(", ")", hi) + 1
                        continue
                    if (
                        at.kind == "IDENT"
                        and (_CPP_CAPS_MACRO_RX.match(at.text) or ("_" in at.text and at.text not in ("if", "for", "while", "switch", "return")))
                        and after + 1 < hi
                        and (
                            code_toks[after + 1].text in ("{", ";", ":", "try")
                            or code_toks[after + 1].text in _CPP_QUAL_KW
                            or (
                                # two stacked macros: `fn(...) CV_NOEXCEPT CV_OVERRIDE {` or `mi_attr_noexcept mi_attr_cold {`
                                (_CPP_CAPS_MACRO_RX.match(code_toks[after + 1].text) or "_" in code_toks[after + 1].text)
                                and after + 2 < hi
                                and code_toks[after + 2].text in ("{", ";", ":", "try", "(")
                            )
                        )
                    ):
                        # Bare suffix qualifier macro: `fn(...) CL_API_SUFFIX__VERSION_1_0 {` / `fn(...) mi_attr_noexcept {`
                        after += 1
                        continue
                    if at.text in ("&", "&&"):
                        saw_func_qual = True
                        after += 1
                        continue
                    if at.kind == "IDENT" and at.text == "requires":
                        saw_func_qual = True
                        after = _cpp_skip_requires_clause(code_toks, after, hi)
                        continue
                    if at.text == "->":
                        # Trailing return type
                        saw_func_qual = True
                        after += 1
                        while after < hi and code_toks[after].text not in ("{", ";", "="):
                            if code_toks[after].text == "<":
                                after = _cpp_skip_angles(code_toks, after, hi)
                            elif code_toks[after].text == "(":
                                after = _cpp_match_balanced(code_toks, after, "(", ")", hi)
                            elif code_toks[after].kind == "IDENT" and code_toks[after].text in ("override", "final", "requires"):
                                break
                            after += 1
                        continue
                    if at.kind == "IDENT" and at.text == "try":
                        # C++ function-try-block: `void fn() try { ... } catch (...) { ... }` or `Ctor() try : m(x) { ... } catch (...) { ... }`
                        saw_func_qual = True
                        saw_func_try = True
                        after += 1
                        continue
                    if at.text == ":":
                        # Constructor member initializer list: `: a_(x), b_{y} { ... }`
                        saw_func_qual = True
                        after += 1
                        while after < hi:
                            if code_toks[after].kind == "PREPROC":
                                after += 1
                                continue
                            # Member/base identifier with optional :: and <...>
                            init_start = after
                            while after < hi and (code_toks[after].kind == "IDENT" or code_toks[after].text in ("::", "<")):
                                if code_toks[after].text == "<":
                                    after = _cpp_skip_angles(code_toks, after, hi) + 1
                                else:
                                    after += 1
                            if after == init_start:
                                break
                            if after < hi and code_toks[after].text == "(":
                                after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                            elif after < hi and code_toks[after].text == "{":
                                after = _cpp_match_balanced(code_toks, after, "{", "}", hi) + 1
                            if after < hi and code_toks[after].text == "...":
                                after += 1
                            while after < hi and code_toks[after].kind == "PREPROC":
                                # Skip `#else`/`#elif` alternative initializer branch straight to matching `#endif`
                                if _cpp_preproc_kind(code_toks[after]) in ("else", "elif"):
                                    pdepth = 1
                                    after += 1
                                    while after < hi and pdepth > 0:
                                        if code_toks[after].kind == "PREPROC":
                                            pk = _cpp_preproc_kind(code_toks[after])
                                            if pk in ("if", "ifdef", "ifndef"):
                                                pdepth += 1
                                            elif pk == "endif":
                                                pdepth -= 1
                                        after += 1
                                    continue
                                after += 1
                            if after < hi and code_toks[after].text == ",":
                                after += 1
                                continue
                            break
                        continue
                    break

                # Classic K&R C function definitions: `int foo(a, b)\n int a;\n double b;\n { ... }`
                if (
                    not in_class
                    and after < hi
                    and code_toks[after].kind == "IDENT"
                    and paren_close > paren_idx + 1
                    and all(
                        t.kind == "IDENT" or t.text == ","
                        for t in code_toks[paren_idx + 1 : paren_close]
                    )
                ):
                    kr = after
                    saw_semi = False
                    while kr < hi and code_toks[kr].text not in ("{", "=", "("):
                        if code_toks[kr].text == ";":
                            saw_semi = True
                        kr += 1
                    if saw_semi and kr < hi and code_toks[kr].text == "{":
                        after = kr

                if after < hi and code_toks[after].text == "{":
                    # Function / method definition!
                    is_func = True
                    func_sig_end_line = code_toks[after].start_line
                    func_end_idx = _cpp_match_balanced(code_toks, after, "{", "}", hi)
                    if saw_func_try:
                        # Consume trailing `catch (...) { ... }` handler blocks of a C++ function-try-block
                        cj = func_end_idx + 1
                        while cj < hi:
                            while cj < hi and code_toks[cj].kind == "PREPROC":
                                cj += 1
                            if cj < hi and code_toks[cj].kind == "IDENT" and code_toks[cj].text == "catch":
                                ck = cj + 1
                                while ck < hi and code_toks[ck].kind == "PREPROC":
                                    ck += 1
                                if ck < hi and code_toks[ck].text == "(":
                                    ck = _cpp_match_balanced(code_toks, ck, "(", ")", hi) + 1
                                while ck < hi and code_toks[ck].kind == "PREPROC":
                                    ck += 1
                                if ck < hi and code_toks[ck].text == "{":
                                    func_end_idx = _cpp_match_balanced(code_toks, ck, "{", "}", hi)
                                    cj = func_end_idx + 1
                                    continue
                            break
                elif after < hi and code_toks[after].text == "=":
                    # `= default;`, `= delete;`, `= 0;`
                    if after + 1 < hi and code_toks[after + 1].text in ("default", "delete", "0"):
                        is_func = True
                        semi = after + 2
                        while semi < hi and code_toks[semi].text != ";":
                            semi += 1
                        func_end_idx = min(semi, hi - 1)
                        func_sig_end_line = code_toks[func_end_idx].end_line
                elif after < hi and code_toks[after].text == ";":
                    # Prototype vs variable constructor-init: literals inside `(...)` mean variable init
                    first_arg = code_toks[paren_idx + 1] if paren_idx + 1 < paren_close else None
                    looks_like_var_init = (
                        not saw_func_qual
                        and first_arg is not None
                        and first_arg.kind in ("STRING", "NUMBER")
                    )
                    if not looks_like_var_init:
                        is_func = True
                        func_end_idx = after
                        func_sig_end_line = code_toks[after].end_line

            if not is_func and paren_idx != -1 and not eq_before_paren and paren_idx - 1 >= cur:
                # Semicolon-free declaration macro (`G_DEFINE_TYPE_WITH_CODE (...)`, `GDCLASS(A, B)`, `UCLASS(...)`,
                # `Q_DECLARE_METATYPE(T)`): close it at its own `)` instead of scanning to the next far-away `;`
                # (which swallowed every following definition into one giant `const`).
                macro_tok = code_toks[paren_idx - 1]
                nxt = paren_close + 1
                while nxt < hi and code_toks[nxt].kind == "PREPROC":
                    nxt += 1
                nxt_text = code_toks[nxt].text if nxt < hi else ""
                is_bare_macro_call = (
                    not in_class
                    and paren_idx - 1 == cur
                    and (nxt >= hi or code_toks[nxt].start_line > code_toks[paren_close].end_line)
                )
                if (
                    macro_tok.kind == "IDENT"
                    and not wrapped_name
                    and (_CPP_CAPS_MACRO_RX.match(macro_tok.text) or is_bare_macro_call)
                    and any(ch.isalpha() for ch in macro_tok.text)
                    and paren_close < hi
                    and code_toks[paren_close].text == ")"
                    and nxt_text not in (";", "{", "=", "->", ":", "&", "&&", ",", "[", "(", ".")
                    and (nxt_text not in _CPP_QUAL_KW or is_bare_macro_call)
                    and nxt_text != "requires"
                ):
                    end_l = code_toks[paren_close].end_line
                    if not in_class:
                        s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc)
                        add_ev(f"{prefix}{macro_tok.text}", "const", s_line, end_l, sig)
                    floor = max(floor, end_l)
                    idx = paren_close + 1
                    continue

            if is_func:
                # Determine function / method name right before `paren_idx`
                def _back_qual(start_q: int) -> list[str]:
                    parts: list[str] = []
                    qq = start_q
                    while qq >= cur and code_toks[qq].text == "::":
                        qq -= 1
                        if qq >= cur and code_toks[qq].text == ">":
                            depth = 1
                            qq -= 1
                            while qq >= cur and depth > 0:
                                if code_toks[qq].text == ">":
                                    depth += 1
                                elif code_toks[qq].text == "<":
                                    depth -= 1
                                qq -= 1
                        if qq >= cur and code_toks[qq].kind == "IDENT":
                            parts.append(code_toks[qq].text)
                            qq -= 1
                        else:
                            break
                    parts.reverse()
                    return parts

                fn_name = ""
                if op_name:
                    op_pos = paren_idx - 1
                    while op_pos >= cur and code_toks[op_pos].text != "operator":
                        op_pos -= 1
                    fn_name = ".".join([*_back_qual(op_pos - 1), op_name])
                else:
                    q = paren_idx - 1
                    # Skip template specialization args `<...>` right before `(`
                    if q >= cur and code_toks[q].text == ">":
                        depth = 1
                        q -= 1
                        while q >= cur and depth > 0:
                            if code_toks[q].text == ">":
                                depth += 1
                            elif code_toks[q].text == "<":
                                depth -= 1
                            q -= 1
                    if wrapped_name and q >= cur and code_toks[q].text == ")":
                        fn_name = wrapped_name
                    elif q >= cur and code_toks[q].kind == "IDENT":
                        base = code_toks[q].text
                        q -= 1
                        if q >= cur and code_toks[q].text == "~":
                            base = "~" + base
                            q -= 1
                        fn_name = ".".join([*_back_qual(q), base])

                short_fn = fn_name.rsplit(".", 1)[-1].lstrip("~")
                if fn_name and short_fn not in _CPP_NON_FUNC_NAMES:
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[func_end_idx].end_line
                    sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, func_sig_end_line, doc)
                    kind = "method" if in_class else "func"
                    add_ev(f"{prefix}{fn_name}", kind, s_line, end_l, sig)
                    floor = max(floor, end_l)
                elif not in_class and not prefix and short_fn in ("switch", "if", "for", "while"):
                    # Top-level `#include`-fragment control block (e.g. emulator `switch(opcode)` dispatch in `cpucore.h`)
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[func_end_idx].end_line
                    if end_l - s_line >= 15:
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, func_sig_end_line, doc)
                        add_ev(f"{short_fn}_L{s_line}", "block", s_line, end_l, sig)
                        floor = max(floor, end_l)
                idx = func_end_idx + 1
                continue

            # Variable / constant / class field: scan to `;`
            scan = k
            while scan < hi and code_toks[scan].text != ";":
                if code_toks[scan].text == "{":
                    scan = _cpp_match_balanced(code_toks, scan, "{", "}", hi)
                elif code_toks[scan].text == "(":
                    scan = _cpp_match_balanced(code_toks, scan, "(", ")", hi)
                elif code_toks[scan].text == "[":
                    scan = _cpp_match_balanced(code_toks, scan, "[", "]", hi)
                scan += 1
            end_idx = min(scan, hi - 1)
            end_l = code_toks[end_idx].end_line

            if fnptr_name and in_class:
                # Function-pointer field: a member event (kept only for big vtable structs, see the tag branches)
                decl_l = code_toks[decl_start].start_line
                s_line, doc = attached_doc(decl_l, floor)
                fnptr_ids.add(add_ev(f"{prefix}{fnptr_name}", "method", s_line, end_l, _cpp_sig_text(lines, decl_l, end_l, doc)))
                floor = max(floor, end_l)
                idx = scan + 1
                continue

            # Emit constants/globals at file or namespace scope (and static constexpr inside classes)
            decl_slice = code_toks[cur : min(k + 1, hi)]
            is_static_const = any(tk.text in ("constexpr", "consteval", "constinit") for tk in decl_slice) and any(
                tk.text == "static" for tk in decl_slice
            )
            if not in_class or is_static_const:
                # Variable name is the last IDENT before `=`, `[`, `{`, `(`, or `;`
                var_name = fnptr_name
                j = k - 1
                while j >= cur and not var_name:
                    tj = code_toks[j]
                    if tj.text == "]":
                        # Skip array bounds `[N]`
                        depth = 1
                        j -= 1
                        while j >= cur and depth > 0:
                            if code_toks[j].text == "]":
                                depth += 1
                            elif code_toks[j].text == "[":
                                depth -= 1
                            j -= 1
                        continue
                    if tj.kind == "IDENT" and tj.text not in ("const", "volatile", "noexcept"):
                        var_name = tj.text
                        break
                    j -= 1
                if var_name:
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    sig_end = code_toks[decl_start].start_line
                    sig = _clip(
                        lines[sig_end - 1].strip()
                        + (" ..." if end_l > sig_end else "")
                        + (f"  // {doc}" if doc and len(lines[sig_end - 1].strip()) < 70 else "")
                    )
                    add_ev(f"{prefix}{var_name}", "const", s_line, end_l, sig)
                    floor = max(floor, end_l)

            idx = scan + 1

        return floor

    parse_scope(start_idx, len(code_toks), prefix="", in_class=False, floor=top_floor)

    if not events and any(ln.strip() for ln in lines):
        add_ev("__file__", "file", 1, len(lines), _clip(next(ln.strip() for ln in lines if ln.strip())))
    return tuple(events)


# --- Go / Zig: shared comment+string masking ---------------------------------------------------
_GO_MASK_RX = re.compile(r"//|/\*|\"|'|`")
_ZIG_MASK_RX = re.compile(r"//|\\\\|\"|'")
_MASK_DQ_END_RX = re.compile(r'(?:\\.|[^"\\\n])*"?')
_MASK_SQ_END_RX = re.compile(r"(?:\\.|[^'\\\n])*'?")
_MASK_NON_NL_RX = re.compile(r"[^\n]")
_BRACKET_RX = re.compile(r"[()\[\]{};]")
_GO_CONT_TAILS = (",", "=", "+", "-", "*", "/", "|", "&", ".", "<", ">")
_GO_FUNC_RX = re.compile(r"^\s*func\s*(?:\(([^)]*)\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*[\[(]")
_GO_RECV_RX = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*$")
_GO_SPEC_NAME_RX = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)")
_GO_TYPE_CLASS_RX = re.compile(r"\s*(?:\[.*\]\s*)?(?:=\s*)?(?:struct|interface)\b")
_GO_IMPORT_PATH_RX = re.compile(r'["`]([^"`\n]+)["`]')
_ZIG_FN_RX = re.compile(
    r"^\s*(?:pub\s+)?(?:(?:export|extern|inline|noinline)\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s|$))"
)
_ZIG_DECL_RX = re.compile(
    r"^(?:pub\s+)?(?:(?:export|extern|threadlocal|comptime)\s+)*(const|var)\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s))"
)
_ZIG_QUOTED_NAME_RX = re.compile(r'@"((?:\\.|[^"\\])*)"')
_ZIG_CONTAINER_RX = re.compile(r"=\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\(\s*)?(?:(?:packed|extern)\s+)?(?:struct|enum|union|opaque)\b")
_ZIG_TEST_RX = re.compile(r"^test\b")
_ZIG_TEST_NAME_RX = re.compile(r'^test\s+(?:"((?:[^"\\]|\\.)*)"|([A-Za-z_][A-Za-z0-9_.]*))')


def _mask_code(lines: Sequence[str], token_rx: re.Pattern[str]) -> list[str]:
    """`lines` with every comment and string/char literal blanked to spaces (same line count and columns).

    `token_rx` picks the language: `//` line comments and `"..."` / `'...'` literals always; `/* */`
    block comments and backtick raw strings for Go; `\\\\` multiline string lines for Zig. Brackets,
    `;` and keywords that survive in the result are real code.
    """
    source = "\n".join(lines)
    n = len(source)
    out: list[str] = []
    pos = 0
    while pos < n:
        m = token_rx.search(source, pos)
        if not m:
            out.append(source[pos:])
            break
        s = m.start()
        out.append(source[pos:s])
        tok = m.group()
        if tok in ("//", "\\\\"):
            e = source.find("\n", s)
            e = n if e < 0 else e
        elif tok == "/*":
            e = source.find("*/", s + 2)
            e = n if e < 0 else e + 2
        elif tok == "`":
            e = source.find("`", s + 1)
            e = n if e < 0 else e + 1
            if e - s >= 2 and source[e - 1] == "`":
                out.append("`" + _MASK_NON_NL_RX.sub(" ", source[s + 1 : e - 1]) + "`")
            else:
                out.append("`" + _MASK_NON_NL_RX.sub(" ", source[s + 1 : e]))
            pos = e
            continue
        elif tok == '"':
            e = _MASK_DQ_END_RX.match(source, s + 1).end()  # type: ignore[union-attr]
        else:
            e = _MASK_SQ_END_RX.match(source, s + 1).end()  # type: ignore[union-attr]
        out.append(_MASK_NON_NL_RX.sub(" ", source[s:e]))
        pos = e
    return "".join(out).split("\n")


def _bracket_delta(masked_line: str) -> int:
    return (
        masked_line.count("(") + masked_line.count("[") + masked_line.count("{")
        - masked_line.count(")") - masked_line.count("]") - masked_line.count("}")
    )


def _slash_doc_start(lines: Sequence[str], idx: int, lo: int) -> int:
    """0-based first line of the run of `//` comment lines directly above line `idx` (not above `lo`)."""
    while idx > lo and lines[idx - 1].lstrip().startswith("//"):
        idx -= 1
    return idx


def _slash_sig(lines: Sequence[str], first: int, decl: int, head: str | None = None) -> str:
    sig = (lines[decl] if head is None else head).strip().rstrip("{").strip()
    doc = next((d for d in (lines[k].strip().lstrip("/!").strip() for k in range(first, decl)) if d), "")
    return _clip(f"{sig}  // {doc}" if doc else sig)


def _go_item_end(mlines: Sequence[str], start_idx: int) -> int:
    """1-based inclusive end line of the Go declaration at 0-based `start_idx` of the masked lines.

    A Go declaration ends at the first line end outside every bracket that is not a continuation
    (a trailing operator or comma).
    """
    depth = 0
    in_raw = False
    for idx in range(start_idx, len(mlines)):
        ml = mlines[idx]
        depth += _bracket_delta(ml)
        if ml.count("`") % 2 == 1:
            in_raw = not in_raw
        if depth <= 0 and not in_raw and not ml.rstrip().endswith(_GO_CONT_TAILS):
            return idx + 1
    return len(mlines)


def extract_go_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Go package/imports, functions, receiver methods, types (single and grouped), consts and vars."""
    lines = source.splitlines()
    if not lines:
        return ()
    mlines = _mask_code(lines, _GO_MASK_RX)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(name: str, start: int) -> str:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def add_type(name: str, rest: str, first: int, decl: int, end: int) -> None:
        is_class = bool(_GO_TYPE_CLASS_RX.match(rest))
        ev_band = band or ("TYPES" if is_class else None)
        events.append(
            _make_event(path, unique(name, first + 1), "class" if is_class else "const", first + 1, end,
                        _slash_sig(lines, first, decl), lines, ev_band)
        )

    def group_specs(decl: int, end: int) -> list[tuple[int, str, str]]:
        """`(0-based line, name, rest of line)` of each spec directly inside a `( ... )` group."""
        specs: list[tuple[int, str, str]] = []
        depth = _bracket_delta(mlines[decl])
        for j in range(decl + 1, end - 1):
            ml = mlines[j]
            if depth == 1:
                m_spec = _GO_SPEC_NAME_RX.match(ml)
                if m_spec:
                    specs.append((j, m_spec.group(1), ml[m_spec.end():]))
            depth += _bracket_delta(ml)
        return specs

    package_idx = -1
    package_line = 0
    package_name = ""
    import_spans: list[tuple[int, int]] = []
    floor = 0
    outer_depth = 0
    i = 0
    while i < len(lines):
        ml = mlines[i]
        mls = ml.lstrip()
        if not mls or outer_depth > 0:
            outer_depth = max(0, outer_depth + _bracket_delta(ml))
            i += 1
            continue
        parts = mls.split(None, 1)
        kw = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if kw.startswith(("func(", "func[")) or kw == "func":
            kw, rest = "func", mls[4:]
        elif kw.endswith("(") and kw[:-1] in ("import", "type", "const", "var"):
            kw, rest = kw[:-1], "(" + rest
        first = _slash_doc_start(lines, i, floor)

        if kw == "package" and package_idx < 0:
            package_idx, package_line, package_name = first, i + 1, (rest.split() or [""])[0]
            floor = i + 1
            i += 1
            continue
        if kw == "import":
            end = _go_item_end(mlines, i)
            import_spans.append((first if package_idx < 0 and not import_spans else i, end))
            floor = end
            i = end
            continue
        if kw == "func":
            m_fn = _GO_FUNC_RX.match(ml)
            if not m_fn:
                i += 1
                continue
            end = _go_item_end(mlines, i)
            name = m_fn.group(2)
            kind = "func"
            if m_fn.group(1) is not None:
                m_recv = _GO_RECV_RX.search(m_fn.group(1))
                if m_recv:
                    name = f"{m_recv.group(1)}.{name}"
                kind = "method"
            events.append(
                _make_event(path, unique(name, first + 1), kind, first + 1, end, _slash_sig(lines, first, i), lines, band)
            )
            floor = end
            i = end
            continue
        if kw in ("type", "const", "var"):
            end = _go_item_end(mlines, i)
            grouped = rest.lstrip().startswith("(")
            specs = group_specs(i, end) if grouped else []
            if kw == "type" and specs:
                inner_floor = i + 1
                for j, name, spec_rest in specs:
                    s_first = _slash_doc_start(lines, j, inner_floor)
                    s_end = min(_go_item_end(mlines, j), end - 1)
                    add_type(name, spec_rest, s_first, j, s_end)
                    inner_floor = s_end
            elif kw == "type" and not grouped:
                m_name = _GO_SPEC_NAME_RX.match(rest)
                if m_name:
                    add_type(m_name.group(1), rest[m_name.end():], first, i, end)
            else:
                if grouped:
                    names = [name for _, name, _ in specs]
                    head = f"{kw} ( {', '.join(names[:6])}{f', +{len(names) - 6}' if len(names) > 6 else ''} )"
                else:
                    m_name = _GO_SPEC_NAME_RX.match(rest)
                    names = [m_name.group(1)] if m_name else []
                    head = lines[i].strip() + (" ..." if end > i + 1 else "")
                name = names[0] if names else f"{kw}@L{i + 1}"
                events.append(
                    _make_event(path, unique(name, first + 1), "const", first + 1, end,
                                _slash_sig(lines, first, i, head), lines, band)
                )
            floor = end
            i = end
            continue
        outer_depth = max(0, outer_depth + _bracket_delta(ml))
        i += 1

    if package_idx >= 0 or import_spans:
        start = package_idx if package_idx >= 0 else import_spans[0][0]
        end = import_spans[-1][1] if import_spans else package_line
        if events and end >= events[0].start_line:  # an import after the first declaration: keep spans disjoint
            before = [e for _, e in import_spans if e < events[0].start_line]
            end = before[-1] if before else package_line
        pkgs: list[str] = []
        for s_idx, e_line in import_spans:
            for k in range(s_idx, e_line):
                pkgs.extend(_GO_IMPORT_PATH_RX.findall(lines[k].split("//", 1)[0]))
        sig = f"package {package_name}" if package_name else "import"
        if pkgs:
            shown = ", ".join(pkgs[:8]) + (f", +{len(pkgs) - 8}" if len(pkgs) > 8 else "")
            sig = f"{sig}; import {shown}" if package_name else f"import {shown}"
        events.insert(0, _make_event(path, f"{path}::imports", "imports", start + 1, max(end, start + 1), _clip(sig), lines, band))
    if not events:
        ne = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if ne:
            events.append(
                _make_event(
                    path,
                    f"{path}::__comments__",
                    "doc",
                    ne[0] + 1,
                    ne[-1] + 1,
                    _clip(lines[ne[0]].strip()),
                    lines,
                    band,
                )
            )
    return tuple(events)


def _zig_item_end(mlines: Sequence[str], start_idx: int, *, block_ends: bool) -> int:
    """1-based inclusive end line of the Zig declaration at 0-based `start_idx` of the masked lines.

    It ends at its `;` outside every bracket, or (with `block_ends`, for `fn` / `test`) at the `}`
    closing its body; an `error{...}` set in a return type is not the body.
    """
    depth = 0
    top_is_error_set = False
    for idx in range(start_idx, len(mlines)):
        ml = mlines[idx]
        for m in _BRACKET_RX.finditer(ml):
            ch = m.group()
            if ch in "([{":
                if depth == 0:
                    top_is_error_set = ch == "{" and bool(
                        re.search(r"\b(?:error|struct|enum|union)(?:\([^)]*\))?\s*$", ml[: m.start()])
                    )
                depth += 1
            elif ch == ";":
                if depth <= 0:
                    return idx + 1
            else:
                depth -= 1
                if depth <= 0 and ch == "}" and block_ends and not top_is_error_set:
                    return idx + 1
    return len(mlines)


def extract_zig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Zig functions, `test` blocks, container types (with their methods), constants and variables."""
    lines = source.splitlines()
    if not lines:
        return ()
    mlines = _mask_code(lines, _ZIG_MASK_RX)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(name: str, start: int) -> str:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def zig_name(raw_name: str, line_idx: int, fallback: str) -> str:
        if raw_name != "@":
            return raw_name
        mq = _ZIG_QUOTED_NAME_RX.search(lines[line_idx])
        if mq:
            cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", mq.group(1)).strip("_")
            if cleaned:
                return cleaned
        return fallback

    floor = 0
    i = 0
    while i < len(lines):
        ml = mlines[i]
        if not ml or ml[0].isspace():
            i += 1
            continue
        first = _slash_doc_start(lines, i, floor)
        start = first + 1

        m_fn = _ZIG_FN_RX.match(ml)
        if m_fn:
            end = _zig_item_end(mlines, i, block_ends=True)
            fn_name = zig_name(m_fn.group(1), i, f"fn_L{i + 1}")
            events.append(
                _make_event(path, unique(fn_name, start), "func", start, end, _slash_sig(lines, first, i), lines, band)
            )
            floor = end
            i = end
            continue

        if _ZIG_TEST_RX.match(ml):
            end = _zig_item_end(mlines, i, block_ends=True)
            m_name = _ZIG_TEST_NAME_RX.match(lines[i])
            label = (m_name.group(1) or m_name.group(2) or "") if m_name else ""
            slug = re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").lower() or "anon"
            eid = f"{path}::test_{slug}@L{i + 1}"
            seen.add(eid)
            events.append(_make_event(path, eid, "func", start, end, _slash_sig(lines, first, i), lines, band))
            floor = end
            i = end
            continue

        if re.match(r"^comptime\s*\{", ml):
            end = _zig_item_end(mlines, i, block_ends=True)
            eid = unique(f"comptime@L{i + 1}", start)
            events.append(_make_event(path, eid, "block", start, end, _slash_sig(lines, first, i), lines, band))
            floor = end
            i = end
            continue

        m_decl = _ZIG_DECL_RX.match(ml)
        if not m_decl:
            i += 1
            continue
        end = _zig_item_end(mlines, i, block_ends=False)
        name = zig_name(m_decl.group(2), i, f"decl_L{i + 1}")
        if not _ZIG_CONTAINER_RX.search(ml, m_decl.end()):
            head = lines[i].strip() + (" ..." if end > i + 1 else "")
            events.append(
                _make_event(path, unique(name, start), "const", start, end, _slash_sig(lines, first, i, head), lines, band)
            )
            floor = end
            i = end
            continue

        # Container (`struct` / `enum` / `union` / `opaque`): direct `fn` members + nested containers
        def _emit_zig_container(c_first: int, c_decl: int, c_end: int, c_name: str, max_depth: int = 4) -> None:
            c_start = c_first + 1
            class_eid = unique(c_name, c_start)
            class_name = class_eid[len(path) + 2:]
            children: list[tuple[str, int, int, int, str]] = []
            base_depth = _bracket_delta(mlines[c_decl])
            depth = base_depth
            prev_end = c_decl + 1
            j = c_decl + 1
            while j < c_end - 1:
                if base_depth > 0 and depth == base_depth:
                    m_meth = _ZIG_FN_RX.match(mlines[j])
                    if m_meth:
                        m_end = min(_zig_item_end(mlines, j, block_ends=True), c_end - 1)
                        m_first = _slash_doc_start(lines, j, prev_end)
                        children.append(("method", m_first, j, m_end, zig_name(m_meth.group(1), j, f"fn_L{j + 1}")))
                        prev_end = m_end
                        j = max(j + 1, m_end)
                        continue
                    if max_depth > 0:
                        ml_sub = mlines[j].lstrip()
                        m_sub = _ZIG_DECL_RX.match(ml_sub)
                        if m_sub and _ZIG_CONTAINER_RX.search(ml_sub, m_sub.end()):
                            m_end = min(_zig_item_end(mlines, j, block_ends=False), c_end - 1)
                            m_first = _slash_doc_start(lines, j, prev_end)
                            children.append(("container", m_first, j, m_end, zig_name(m_sub.group(2), j, f"type_L{j + 1}")))
                            prev_end = m_end
                            j = max(j + 1, m_end)
                            continue
                depth += _bracket_delta(mlines[j])
                j += 1
            ev_band = band or "TYPES"
            if not children:
                events.append(_make_event(path, class_eid, "class", c_start, c_end, _slash_sig(lines, c_first, c_decl), lines, ev_band))
                return
            head_end = children[0][1]
            while head_end > c_decl + 1 and not lines[head_end - 1].strip():
                head_end -= 1
            events.append(
                _make_event(path, class_eid, "class", c_start, head_end, _slash_sig(lines, c_first, c_decl), lines, ev_band,
                            container_end_line=c_end)
            )
            for c_kind, m_first, m_decl_idx, m_end, m_name_s in children:
                if c_kind == "method":
                    events.append(
                        _make_event(path, unique(f"{class_name}.{m_name_s}", m_first + 1), "method", m_first + 1, m_end,
                                    _slash_sig(lines, m_first, m_decl_idx), lines, band)
                    )
                else:
                    _emit_zig_container(m_first, m_decl_idx, m_end, f"{class_name}.{m_name_s}", max_depth - 1)

        _emit_zig_container(first, i, end, name)
        floor = end
        i = end
    if not events and any(ln.strip() for ln in lines):
        cur, part = 0, 1
        n_lines = len(lines)
        while cur < n_lines:
            ce = min(n_lines, cur + 140)
            sig = next((lines[k].strip() for k in range(cur, ce) if lines[k].strip()), "zig_doc")
            events.append(_make_event(path, unique(f"zig_doc_p{part}", cur + 1), "doc", cur + 1, ce, sig[:_SIG_MAX], lines, band))
            cur = ce
            part += 1
    return tuple(events)


_FORTRAN_SUFFIXES: frozenset[str] = frozenset({".f", ".for", ".f77", ".f90", ".f95", ".f03", ".f08"})
_RUBY_SUFFIXES: frozenset[str] = frozenset({".rb", ".rake", ".gemspec"})
_SHELL_SUFFIXES: frozenset[str] = frozenset({".sh", ".bash", ".zsh"})
_PERL_SUFFIXES: frozenset[str] = frozenset({".pl", ".pm", ".t"})


def extract_java_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_java_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_csharp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kotlin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_kotlin_skeleton as _fn

    return _fn(source, path, band=band)


def extract_swift_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_swift_skeleton as _fn

    return _fn(source, path, band=band)


def extract_php_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_php_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ruby_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_ruby_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_shell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fortran_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_fortran_skeleton as _fn

    return _fn(source, path, band=band)


def extract_matlab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_matlab_skeleton as _fn

    return _fn(source, path, band=band)


def extract_perl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_script_sci import extract_perl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scala_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_scala_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_jvm_clr import extract_dart_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lua_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_lua_skeleton as _fn

    return _fn(source, path, band=band)


def extract_elixir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_elixir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_julia_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_julia_skeleton as _fn

    return _fn(source, path, band=band)


def extract_r_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_r_skeleton as _fn

    return _fn(source, path, band=band)


def extract_haskell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_haskell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ocaml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_ocaml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_erlang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_erlang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clojure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_polyglot_ext import extract_clojure_skeleton as _fn

    return _fn(source, path, band=band)


def extract_solidity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_solidity_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemverilog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_systemverilog_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_nim_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lisp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_lisp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_groovy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_groovy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fsharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier9 import extract_fsharp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vhdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier11 import extract_vhdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_crystal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier11 import extract_crystal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ada_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier11 import extract_ada_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gleam_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier11 import extract_gleam_skeleton as _fn

    return _fn(source, path, band=band)


def extract_d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_d_skeleton as _fn

    return _fn(source, path, band=band)


def extract_odin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_odin_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wgsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_wgsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_glsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_glsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_nix_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier12 import extract_hcl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_proto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier13 import extract_proto_skeleton as _fn

    return _fn(source, path, band=band)


def extract_powershell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier13 import extract_powershell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lean_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier13 import extract_lean_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cmake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier13 import extract_cmake_skeleton as _fn

    return _fn(source, path, band=band)


def extract_graphql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier14 import extract_graphql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_typst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier14 import extract_typst_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vyper_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier14 import extract_vyper_skeleton as _fn

    return _fn(source, path, band=band)


def extract_move_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier14 import extract_move_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cairo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier14 import extract_cairo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_awk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier15 import extract_awk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier15 import extract_tcl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_makefile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier15 import extract_makefile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sfc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier15 import extract_sfc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pascal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier15 import extract_pascal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_css_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier16 import extract_css_skeleton as _fn

    return _fn(source, path, band=band)


def extract_elm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier16 import extract_elm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vala_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier16 import extract_vala_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wat_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier16 import extract_wat_skeleton as _fn

    return _fn(source, path, band=band)


def extract_objcpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier16 import extract_objcpp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rego_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier17 import extract_rego_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cue_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier17 import extract_cue_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier17 import extract_fbs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_thrift_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier17 import extract_thrift_skeleton as _fn

    return _fn(source, path, band=band)


def extract_purescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier17 import extract_purescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_llvm_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier18 import extract_llvm_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_capnp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier18 import extract_capnp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tla_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier18 import extract_tla_skeleton as _fn

    return _fn(source, path, band=band)


def extract_starlark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier18 import extract_starlark_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jsonnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier18 import extract_jsonnet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idris_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier19 import extract_idris_skeleton as _fn

    return _fn(source, path, band=band)


def extract_agda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier19 import extract_agda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dhall_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier19 import extract_dhall_skeleton as _fn

    return _fn(source, path, band=band)


def extract_haxe_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier19 import extract_haxe_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier19 import extract_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dafny_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier20 import extract_dafny_skeleton as _fn

    return _fn(source, path, band=band)


def extract_koka_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier20 import extract_koka_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bicep_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier20 import extract_bicep_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dockerfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier20 import extract_dockerfile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_meson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier20 import extract_meson_skeleton as _fn

    return _fn(source, path, band=band)


def extract_antlr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier21 import extract_antlr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier21 import extract_scad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_justfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier21 import extract_justfile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mlir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier21 import extract_mlir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tablegen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier21 import extract_tablegen_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yacc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier22 import extract_yacc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_raku_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier22 import extract_raku_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cobol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier22 import extract_cobol_skeleton as _fn

    return _fn(source, path, band=band)


def extract_smalltalk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier22 import extract_smalltalk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_forth_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier22 import extract_forth_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_wit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hlsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_hlsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_webidl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_webidl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pony_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_pony_skeleton as _fn

    return _fn(source, path, band=band)


def extract_prolog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_prolog_skeleton as _fn

    return _fn(source, path, band=band)


def extract_isabelle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier23 import extract_isabelle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gdscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier24 import extract_gdscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier24 import extract_qml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier24 import extract_rescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fstar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier24 import extract_fstar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_p4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier24 import extract_p4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mojo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier25 import extract_mojo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_chapel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier25 import extract_chapel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modelica_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier25 import extract_modelica_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nushell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier25 import extract_nushell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier25 import extract_sml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_alloy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier26 import extract_alloy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_promela_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier26 import extract_promela_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fish_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier26 import extract_fish_skeleton as _fn

    return _fn(source, path, band=band)


def extract_squirrel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier26 import extract_squirrel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opencl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier26 import extract_opencl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_metal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier27 import extract_metal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_janet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier27 import extract_janet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wren_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier27 import extract_wren_skeleton as _fn

    return _fn(source, path, band=band)


def extract_actionscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier27 import extract_actionscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_factor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier27 import extract_factor_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wolfram_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier28 import extract_wolfram_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gherkin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier28 import extract_gherkin_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bqn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier28 import extract_bqn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_red_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier28 import extract_red_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier28 import extract_dot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_uiua_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier29 import extract_uiua_skeleton as _fn

    return _fn(source, path, band=band)


def extract_j_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier29 import extract_j_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pike_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier29 import extract_pike_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eiffel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier29 import extract_eiffel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_io_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier29 import extract_io_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fennel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier30 import extract_fennel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bluespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier30 import extract_bluespec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ballerina_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier30 import extract_ballerina_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qsharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier30 import extract_qsharp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier30 import extract_hy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_coffeescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier31 import extract_coffeescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_moonscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier31 import extract_moonscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier31 import extract_xquery_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier31 import extract_ats_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ceylon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier31 import extract_ceylon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_slang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier32 import extract_slang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nickel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier32 import extract_nickel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_smithy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier32 import extract_smithy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_flix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier32 import extract_flix_skeleton as _fn

    return _fn(source, path, band=band)


def extract_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier32 import extract_astro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_livescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier33 import extract_livescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_grain_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier33 import extract_grain_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnuplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier33 import extract_gnuplot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rexx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier33 import extract_rexx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_d2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier33 import extract_d2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plantuml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier34 import extract_plantuml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shaderlab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier34 import extract_shaderlab_skeleton as _fn

    return _fn(source, path, band=band)


def extract_logtalk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier34 import extract_logtalk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clean_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier34 import extract_clean_skeleton as _fn

    return _fn(source, path, band=band)


def extract_imba_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier34 import extract_imba_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ahk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier35 import extract_ahk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clarity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier35 import extract_clarity_skeleton as _fn

    return _fn(source, path, band=band)


def extract_abap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier35 import extract_abap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ptx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier35 import extract_ptx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xslt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier35 import extract_xslt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_less_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier36 import extract_less_skeleton as _fn

    return _fn(source, path, band=band)


def extract_processing_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier36 import extract_processing_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier36 import extract_gml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ink_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier36 import extract_ink_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tact_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier36 import extract_tact_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bitbake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier37 import extract_bitbake_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asn1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier37 import extract_asn1_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stylus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier37 import extract_stylus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pug_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier37 import extract_pug_skeleton as _fn

    return _fn(source, path, band=band)


def extract_twig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier37 import extract_twig_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openqasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier38 import extract_openqasm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_datalog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier38 import extract_datalog_skeleton as _fn

    return _fn(source, path, band=band)


def extract_minizinc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier38 import extract_minizinc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_osl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier38 import extract_osl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ldscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier38 import extract_ldscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_handlebars_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier39 import extract_handlebars_skeleton as _fn

    return _fn(source, path, band=band)


def extract_haml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier39 import extract_haml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_liquid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier39 import extract_liquid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ejs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier39 import extract_ejs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jinja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier39 import extract_jinja_skeleton as _fn

    return _fn(source, path, band=band)


def extract_erb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier40 import extract_erb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rpmspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier40 import extract_rpmspec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier40 import extract_kdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_why3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier40 import extract_why3_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mermaid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier40 import extract_mermaid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spvasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier41 import extract_spvasm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_viper_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier41 import extract_viper_skeleton as _fn

    return _fn(source, path, band=band)


def extract_oberon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier41 import extract_oberon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dylan_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier41 import extract_dylan_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lobster_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier41 import extract_lobster_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cython_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier42 import extract_cython_skeleton as _fn

    return _fn(source, path, band=band)


def extract_circom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier42 import extract_circom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stan_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier42 import extract_stan_skeleton as _fn

    return _fn(source, path, band=band)


def extract_faust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier42 import extract_faust_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier42 import extract_yang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_noir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier43 import extract_noir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_supercollider_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier43 import extract_supercollider_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gdshader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier43 import extract_gdshader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nsis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier43 import extract_nsis_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier43 import extract_jq_skeleton as _fn

    return _fn(source, path, band=band)


def extract_m4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier44 import extract_m4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_peg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier44 import extract_peg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_avdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier44 import extract_avdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cddl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier44 import extract_cddl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_inno_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier44 import extract_inno_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier45 import extract_rst_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asciidoc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier45 import extract_asciidoc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_batch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier45 import extract_batch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yul_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier45 import extract_yul_skeleton as _fn

    return _fn(source, path, band=band)


def extract_smt2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier45 import extract_smt2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_org_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier46 import extract_org_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sway_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier46 import extract_sway_skeleton as _fn

    return _fn(source, path, band=band)


def extract_usf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier46 import extract_usf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sdc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier46 import extract_sdc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ron_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier46 import extract_ron_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vbscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier47 import extract_vbscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_autoit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier47 import extract_autoit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_leo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier47 import extract_leo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_huff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier47 import extract_huff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ebnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier47 import extract_ebnf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_reasonml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier48 import extract_reasonml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gcode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier48 import extract_gcode_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sed_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier48 import extract_sed_skeleton as _fn

    return _fn(source, path, band=band)


def extract_texinfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier48 import extract_texinfo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier48 import extract_bc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ispc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier49 import extract_ispc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_futhark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier49 import extract_futhark_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier49 import extract_vcl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier49 import extract_gn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_boogie_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier49 import extract_boogie_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cadence_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier50 import extract_cadence_skeleton as _fn

    return _fn(source, path, band=band)


def extract_renpy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier50 import extract_renpy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pddl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier50 import extract_pddl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bpftrace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier50 import extract_bpftrace_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sail_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier50 import extract_sail_skeleton as _fn

    return _fn(source, path, band=band)


def extract_applescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier51 import extract_applescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_firrtl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier51 import extract_firrtl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nusmv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier51 import extract_nusmv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemtap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier51 import extract_systemtap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clingo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier51 import extract_clingo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier52 import extract_sas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier52 import extract_stata_skeleton as _fn

    return _fn(source, path, band=band)


def extract_postscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier52 import extract_postscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ninja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier52 import extract_ninja_skeleton as _fn

    return _fn(source, path, band=band)


def extract_povray_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier52 import extract_povray_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spice_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier53 import extract_spice_skeleton as _fn

    return _fn(source, path, band=band)


def extract_selinux_te_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier53 import extract_selinux_te_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier53 import extract_asl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cfengine_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier53 import extract_cfengine_skeleton as _fn

    return _fn(source, path, band=band)


def extract_roff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier53 import extract_roff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_salt_sls_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier54 import extract_salt_sls_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kicad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier54 import extract_kicad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xcconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier54 import extract_xcconfig_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier54 import extract_zon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bmethod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier54 import extract_bmethod_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sparql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier55 import extract_sparql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_turtle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier55 import extract_turtle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cypher_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier55 import extract_cypher_skeleton as _fn

    return _fn(source, path, band=band)


def extract_prql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier55 import extract_prql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier55 import extract_systemd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vimscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier56 import extract_vimscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_prisma_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier56 import extract_prisma_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pkl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier56 import extract_pkl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_automake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier56 import extract_automake_skeleton as _fn

    return _fn(source, path, band=band)


def extract_usda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier56 import extract_usda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gettext_po_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier57 import extract_gettext_po_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fluent_ftl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier57 import extract_fluent_ftl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ini_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier57 import extract_ini_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plist_pbxproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier57 import extract_plist_pbxproj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nginx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier57 import extract_nginx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_desktop_entry_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier58 import extract_desktop_entry_skeleton as _fn

    return _fn(source, path, band=band)


def extract_winreg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier58 import extract_winreg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bazel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier58 import extract_bazel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hxml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier58 import extract_hxml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_msbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier58 import extract_msbuild_skeleton as _fn

    return _fn(source, path, band=band)


def extract_svg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier59 import extract_svg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_diff_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier59 import extract_diff_patch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vs_sln_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier59 import extract_vs_sln_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csh_ksh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier59 import extract_csh_ksh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qmake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier59 import extract_qmake_skeleton as _fn

    return _fn(source, path, band=band)


def extract_podspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier60 import extract_podspec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_subtitles_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier60 import extract_subtitles_skeleton as _fn

    return _fn(source, path, band=band)


def extract_perl_pod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier60 import extract_perl_pod_skeleton as _fn

    return _fn(source, path, band=band)


def extract_latex_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier60 import extract_latex_pkg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tptp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier60 import extract_tptp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lef_def_sdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier61 import extract_lef_def_sdf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_haproxy_caddy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier61 import extract_haproxy_caddy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_razor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier61 import extract_razor_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xliff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier61 import extract_xliff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_avsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier61 import extract_avsc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_owl_rdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier62 import extract_owl_rdf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_n3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier62 import extract_n3_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ass_subtitle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier62 import extract_ass_subtitle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tmux_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier62 import extract_tmux_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nuspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier62 import extract_nuspec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tfvars_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier63 import extract_tfvars_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apple_strings_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier63 import extract_apple_strings_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vs_proj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier63 import extract_vs_proj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plantuml_iuml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier63 import extract_plantuml_iuml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yacc_bnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier63 import extract_yacc_bnf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_velocity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier64 import extract_velocity_skeleton as _fn

    return _fn(source, path, band=band)


def extract_liberty_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier64 import extract_liberty_skeleton as _fn

    return _fn(source, path, band=band)


def extract_upf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier64 import extract_upf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_docstrip_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier64 import extract_docstrip_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier64 import extract_jsp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xaml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier65 import extract_xaml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_textproto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier65 import extract_textproto_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ragel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier65 import extract_ragel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opentype_fea_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier65 import extract_opentype_fea_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vbnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier65 import extract_vbnet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_q_kdb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier66 import extract_q_kdb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier66 import extract_apl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier66 import extract_jcl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rpgle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier66 import extract_rpgle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier66 import extract_qss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_server_conf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier67 import extract_server_conf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_editorconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier67 import extract_editorconfig_skeleton as _fn

    return _fn(source, path, band=band)


def extract_resx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier67 import extract_resx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apple_ib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier67 import extract_apple_ib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fpga_constraints_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier67 import extract_fpga_constraints_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aspx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier68 import extract_aspx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier68 import extract_gsp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_slim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier68 import extract_slim_skeleton as _fn

    return _fn(source, path, band=band)


def extract_win_inf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier68 import extract_win_inf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sfd_bdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier68 import extract_sfd_bdf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kicad_lib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier69 import extract_kicad_lib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gerber_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier69 import extract_gerber_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vcd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier69 import extract_vcd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier69 import extract_arb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xbase_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier69 import extract_xbase_skeleton as _fn

    return _fn(source, path, band=band)


def extract_properties_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier70 import extract_properties_skeleton as _fn

    return _fn(source, path, band=band)


def extract_soong_bp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier70 import extract_soong_bp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ebuild_pkgbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier70 import extract_ebuild_pkgbuild_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wavefront_obj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier70 import extract_wavefront_obj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier70 import extract_nasm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_git_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier71 import extract_git_rules_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vba_form_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier71 import extract_vba_form_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scene3d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier71 import extract_scene3d_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rfc_pim_ldif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier71 import extract_rfc_pim_ldif_skeleton as _fn

    return _fn(source, path, band=band)


def extract_psd1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier71 import extract_psd1_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xlf_tmx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier72 import extract_xlf_tmx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_latte_rhtml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier72 import extract_latte_rhtml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ply_stl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier72 import extract_ply_stl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_m3u_pls_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier72 import extract_m3u_pls_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier72 import extract_cnf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xsd_dtd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier73 import extract_xsd_dtd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_snmp_mib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier73 import extract_snmp_mib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cedar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier73 import extract_cedar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier73 import extract_wix_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nomad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier73 import extract_nomad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fx_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier74 import extract_fx_shader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wsdl_wadl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier74 import extract_wsdl_wadl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gdb_lldb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier74 import extract_gdb_lldb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ohm_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier74 import extract_ohm_grammar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_raml_apib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier74 import extract_raml_apib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_maven_pom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier75 import extract_maven_pom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_antlr_lemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier75 import extract_antlr_lemon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wiki_markup_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier75 import extract_wiki_markup_skeleton as _fn

    return _fn(source, path, band=band)


def extract_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier75 import extract_linter_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_verilog_hdr_do_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier75 import extract_verilog_hdr_do_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_dsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier76 import extract_debian_dsc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ruby_devops_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier76 import extract_ruby_devops_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sbt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier76 import extract_sbt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cnc_nc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier76 import extract_cnc_nc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_npmrc_mailmap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier76 import extract_npmrc_mailmap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ipc_idl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier77 import extract_ipc_idl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modulemap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier77 import extract_modulemap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_javacc_jflex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier77 import extract_javacc_jflex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gyp_qbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier77 import extract_gyp_qbs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_edn_hocon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier77 import extract_edn_hocon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mak_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier78 import extract_mak_skeleton as _fn

    return _fn(source, path, band=band)


def extract_entitlements_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier78 import extract_entitlements_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wast_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier78 import extract_wast_skeleton as _fn

    return _fn(source, path, band=band)


def extract_midl_odl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier78 import extract_midl_odl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_devrc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier78 import extract_devrc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_sch_brd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier79 import extract_eda_sch_brd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pcf_wcfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier79 import extract_pcf_wcfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier79 import extract_spef_skeleton as _fn

    return _fn(source, path, band=band)


def extract_glyphs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier79 import extract_glyphs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_radare2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier79 import extract_radare2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cabal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier80 import extract_cabal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lilypond_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier80 import extract_lilypond_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rbs_rbi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier80 import extract_rbs_rbi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nft_pf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier80 import extract_nft_pf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_heex_eex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier80 import extract_heex_eex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_typespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier81 import extract_typespec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_godot_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier81 import extract_godot_scene_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rtlil_blif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier81 import extract_rtlil_blif_skeleton as _fn

    return _fn(source, path, band=band)


def extract_win_rc_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier81 import extract_win_rc_manifest_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ocamllex_menhir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier81 import extract_ocamllex_menhir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier82 import extract_asdf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnat_gpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier82 import extract_gnat_gpr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gff_gtf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier82 import extract_gff_gtf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pgn_sgf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier82 import extract_pgn_sgf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quarto_rmd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier82 import extract_quarto_rmd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_udev_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier83 import extract_udev_rules_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shell_vim_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier83 import extract_shell_vim_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pdb_cif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier83 import extract_pdb_cif_skeleton as _fn

    return _fn(source, path, band=band)


def extract_veryl_spade_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier83 import extract_veryl_spade_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kcl_surql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier83 import extract_kcl_surql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aiken_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier84 import extract_aiken_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hare_c3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier84 import extract_hare_c3_skeleton as _fn

    return _fn(source, path, band=band)


def extract_delphi_form_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier84 import extract_delphi_form_skeleton as _fn

    return _fn(source, path, band=band)


def extract_r7rs_mlb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier84 import extract_r7rs_mlb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xonsh_elvish_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier84 import extract_xonsh_elvish_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bond_bebop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier85 import extract_bond_bebop_skeleton as _fn

    return _fn(source, path, band=band)


def extract_msil_cil_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier85 import extract_msil_cil_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aspectj_xtend_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier85 import extract_aspectj_xtend_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cel_polar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier85 import extract_cel_polar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mcfunc_yarn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier85 import extract_mcfunc_yarn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lfe_unison_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier86 import extract_lfe_unison_skeleton as _fn

    return _fn(source, path, band=band)


def extract_roc_mint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier86 import extract_roc_mint_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lhs_hsc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier86 import extract_lhs_hsc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_di_nimble_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier86 import extract_di_nimble_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mxml_vapi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier86 import extract_mxml_vapi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cpp20_module_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier87 import extract_cpp20_module_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hack_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier87 import extract_hack_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ligo_teal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier87 import extract_ligo_teal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nelua_terra_carp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier87 import extract_nelua_terra_carp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_malloy_hql_plsql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier87 import extract_malloy_hql_plsql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pyi_mts_cts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier88 import extract_pyi_mts_cts_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hip_sycl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier88 import extract_hip_sycl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_why_boogie_smt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier88 import extract_why_boogie_smt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gams_ampl_zpl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier88 import extract_gams_ampl_zpl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_firrtl_edif_aag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier88 import extract_firrtl_edif_aag_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gap_sage_maxima_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier89 import extract_gap_sage_maxima_skeleton as _fn

    return _fn(source, path, band=band)


def extract_curry_mercury_clingo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier89 import extract_curry_mercury_clingo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_step_iges_dxf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier89 import extract_step_iges_dxf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fasta_bed_xyz_mol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier89 import extract_fasta_bed_xyz_mol_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pcss_ecr_unreal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier89 import extract_pcss_ecr_unreal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_abc_mei_musicxml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier90 import extract_abc_mei_musicxml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pact_ride_fe_scilla_tolk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier90 import extract_pact_ride_fe_scilla_tolk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gltf_off_kicadpro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier90 import extract_gltf_off_kicadpro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jags_mata_codon_coco_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier90 import extract_jags_mata_codon_coco_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nq_trig_xproc_ion_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier90 import extract_nq_trig_xproc_ion_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kml_gpx_geojson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier91 import extract_kml_gpx_geojson_skeleton as _fn

    return _fn(source, path, band=band)


def extract_re2c_sexp_skylark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier91 import extract_re2c_sexp_skylark_skeleton as _fn

    return _fn(source, path, band=band)


def extract_manpage_troff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier91 import extract_manpage_troff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemd_dbginit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier91 import extract_systemd_dbginit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mumps_pli_jai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier91 import extract_mumps_pli_jai_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier92 import extract_rnc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sentinel_hcl2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier92 import extract_sentinel_hcl2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hpc_batch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier92 import extract_hpc_batch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spice_spectre_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier92 import extract_spice_spectre_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bvh_vrml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier92 import extract_bvh_vrml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sam_fastq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier93 import extract_sam_fastq_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jsonl_tfstate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier93 import extract_jsonl_tfstate_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ssa_xspf_ical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier93 import extract_ssa_xspf_ical_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wixproj_vcproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier93 import extract_wixproj_vcproj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spss_dc_joy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier93 import extract_spss_dc_joy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_snakemake_wdl_cwl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier94 import extract_snakemake_wdl_cwl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opam_rockspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier94 import extract_opam_rockspec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asymptote_metapost_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier94 import extract_asymptote_metapost_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gromacs_nexus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier94 import extract_gromacs_nexus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csl_glade_ged_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier94 import extract_csl_glade_ged_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bst_ris_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier95 import extract_bst_ris_skeleton as _fn

    return _fn(source, path, band=band)


def extract_expect_wsf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier95 import extract_expect_wsf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fxh_mdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier95 import extract_fxh_mdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_texinfo_rdoc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier95 import extract_texinfo_rdoc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dpk_4gl_hlasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier95 import extract_dpk_4gl_hlasm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wig_maf_phy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier96 import extract_wig_maf_phy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rss_atom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier96 import extract_rss_atom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_pdc_ibis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier96 import extract_eda_pdc_ibis_skeleton as _fn

    return _fn(source, path, band=band)


def extract_geo_wkt_qgs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier96 import extract_geo_wkt_qgs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_chordpro_board_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier96 import extract_chordpro_board_skeleton as _fn

    return _fn(source, path, band=band)


def extract_urdf_xacro_mjcf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier97 import extract_urdf_xacro_mjcf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_slint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier97 import extract_slint_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pest_lark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier97 import extract_pest_lark_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csound_chuck_sfz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier97 import extract_csound_chuck_sfz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ipdl_xdr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier97 import extract_ipdl_xdr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_func_zokrates_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier98 import extract_func_zokrates_skeleton as _fn

    return _fn(source, path, band=band)


def extract_austral_vale_carbon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier98 import extract_austral_vale_carbon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_al_apex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier98 import extract_al_apex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scilab_plc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier98 import extract_scilab_plc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tikz_marko_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier98 import extract_tikz_marko_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qchem_mmcif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier99 import extract_qchem_mmcif_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gerber_eagle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier99 import extract_gerber_eagle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stockholm_clustal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier99 import extract_stockholm_clustal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gotmpl_sass_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier99 import extract_gotmpl_sass_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ttml_vcard_eml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier99 import extract_ttml_vcard_eml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unity_godot_uss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier100 import extract_unity_godot_uss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vk_rt_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier100 import extract_vk_rt_shader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pkgconfig_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier100 import extract_pkgconfig_manifest_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hsboot_mir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier100 import extract_hsboot_mir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_json5_jsonld_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier100 import extract_json5_jsonld_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier101 import extract_debian_pkg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_firmware_hex_map_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier101 import extract_firmware_hex_map_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_fa_mol2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier101 import extract_bio_fa_mol2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pd_maxpat_rib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier101 import extract_pd_maxpat_rib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_graphqls_mdx_mermaid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier101 import extract_graphqls_mdx_mermaid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_luau_yue_teal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier102 import extract_luau_yue_teal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_blp_fxml_qtui_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier102 import extract_blp_fxml_qtui_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nextflow_ros_idl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier102 import extract_nextflow_ros_idl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_valve_vdf_qc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier102 import extract_valve_vdf_qc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_obs_query_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier102 import extract_obs_query_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rebol_dm_genie_golo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier103 import extract_rebol_dm_genie_golo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_admx_networkd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier103 import extract_admx_networkd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_genbank_embl_msf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier103 import extract_genbank_embl_msf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dns_zone_squid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier103 import extract_dns_zone_squid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fountain_nyquist_tidal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier103 import extract_fountain_nyquist_tidal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cangjie_modula_self_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier104 import extract_cangjie_modula_self_skeleton as _fn

    return _fn(source, path, band=band)


def extract_phtml_jspx_eta_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier104 import extract_phtml_jspx_eta_skeleton as _fn

    return _fn(source, path, band=band)


def extract_db_ddl_plsql_n1ql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier104 import extract_db_ddl_plsql_n1ql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fpga_mem_srec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier104 import extract_fpga_mem_srec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cad_hpgl_csg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier104 import extract_cad_hpgl_csg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_visualforce_aura_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier105 import extract_visualforce_aura_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shell_earth_mill_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier105 import extract_shell_earth_mill_skeleton as _fn

    return _fn(source, path, band=band)


def extract_music_tab_strudel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier105 import extract_music_tab_strudel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mbox_mdoc_man_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier105 import extract_mbox_mdoc_man_skeleton as _fn

    return _fn(source, path, band=band)


def extract_game_mod_twine_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier105 import extract_game_mod_twine_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hpc_vasp_orca_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier106 import extract_hpc_vasp_orca_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hidl_casbin_polkit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier106 import extract_hidl_casbin_polkit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shadergraph_unity_asset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier106 import extract_shadergraph_unity_asset_skeleton as _fn

    return _fn(source, path, band=band)


def extract_classic_forth_lsp_objc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier106 import extract_classic_forth_lsp_objc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pkgbuild_jenkins_packer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier106 import extract_pkgbuild_jenkins_packer_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asm_dialect_inc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier107 import extract_asm_dialect_inc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spl_yq_xdg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier107 import extract_spl_yq_xdg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pcb_cam_bom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier107 import extract_pcb_cam_bom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_phylo_medline_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier107 import extract_phylo_medline_skeleton as _fn

    return _fn(source, path, band=band)


def extract_raku_rack_fsx_fzn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier107 import extract_raku_rack_fsx_fzn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_devicetree_dts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier108 import extract_devicetree_dts_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kconfig_bbappend_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier108 import extract_kconfig_bbappend_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vtk_xdmf_gmsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier108 import extract_vtk_xdmf_gmsh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_veriloga_ams_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier108 import extract_veriloga_ams_skeleton as _fn

    return _fn(source, path, band=band)


def extract_selinux_cil_vtc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier108 import extract_selinux_cil_vtc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_gfa_xvg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier109 import extract_bio_gfa_xvg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pig_aql_shacl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier109 import extract_pig_aql_shacl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vk_mesh_task_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier109 import extract_vk_mesh_task_shader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_embed_scatter_hex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier109 import extract_embed_scatter_hex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_musescore_metafont_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier109 import extract_musescore_metafont_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zeek_bird_routing_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier110 import extract_zeek_bird_routing_skeleton as _fn

    return _fn(source, path, band=band)


def extract_orbital_astro_las_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier110 import extract_orbital_astro_las_skeleton as _fn

    return _fn(source, path, band=band)


def extract_game_zscript_sqf_wml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier110 import extract_game_zscript_sqf_wml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_graphml_gexf_pajek_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier110 import extract_graphml_gexf_pajek_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pvs_mizar_twelf_hal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier110 import extract_pvs_mizar_twelf_hal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnuradio_rf_nec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier111 import extract_gnuradio_rf_nec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_daw_reaper_ardour_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier111 import extract_daw_reaper_ardour_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mapcss_nmea_igc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier111 import extract_mapcss_nmea_igc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retro_z80_6502_fasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier111 import extract_retro_z80_6502_fasm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_docbook_tei_jats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier111 import extract_docbook_tei_jats_skeleton as _fn

    return _fn(source, path, band=band)


def extract_md_lammps_top_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier112 import extract_md_lammps_top_skeleton as _fn

    return _fn(source, path, band=band)


def extract_font_glif_afm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier112 import extract_font_glif_afm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gtkw_jam_slackbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier112 import extract_gtkw_jam_slackbuild_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gotmpl_sugarss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier112 import extract_gotmpl_sugarss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_objj_b_bf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier112 import extract_objj_b_bf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sbml_obo_sysbio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier113 import extract_sbml_obo_sysbio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pbrt_radiance_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier113 import extract_pbrt_radiance_scene_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ibis_ragel_cartfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier113 import extract_ibis_ragel_cartfile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vpn_wg_netops_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier113 import extract_vpn_wg_netops_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apparmor_rsyslog_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier113 import extract_apparmor_rsyslog_sec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_prism_maude_uppaal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier114 import extract_prism_maude_uppaal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clif_qbe_sil_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier114 import extract_clif_qbe_sil_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arff_pcd_envi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier114 import extract_arff_pcd_envi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clips_icon_simula_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier114 import extract_clips_icon_simula_skeleton as _fn

    return _fn(source, path, band=band)


def extract_djot_markdoc_kern_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier114 import extract_djot_markdoc_kern_skeleton as _fn

    return _fn(source, path, band=band)


def extract_beancount_ledger_hl7_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier115 import extract_beancount_ledger_hl7_skeleton as _fn

    return _fn(source, path, band=band)


def extract_baml_prompty_pbtxt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier115 import extract_baml_prompty_pbtxt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hurl_bruno_robot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier115 import extract_hurl_bruno_robot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_caddy_sieve_dhcpd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier115 import extract_caddy_sieve_dhcpd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_skript_xmgrace_cnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier115 import extract_skript_xmgrace_cnc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bazelrc_dune_work_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier116 import extract_bazelrc_dune_work_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spice_mps_wcnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier116 import extract_spice_mps_wcnf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bpmn_ecore_xmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier116 import extract_bpmn_ecore_xmi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cdl_rinex_sinex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier116 import extract_cdl_rinex_sinex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bend_hvm_koka_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier116 import extract_bend_hvm_koka_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sby_fpga_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier117 import extract_sby_fpga_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jcamp_pdbqt_molden_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier117 import extract_jcamp_pdbqt_molden_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eclass_systemd_aux_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier117 import extract_eclass_systemd_aux_skeleton as _fn

    return _fn(source, path, band=band)


def extract_osu_sm_chart_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier117 import extract_osu_sm_chart_music_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modula3_seed7_lagda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier117 import extract_modula3_seed7_lagda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yara_snort_oval_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier118 import extract_yara_snort_oval_sec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hmmer_meme_chain_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier118 import extract_hmmer_meme_chain_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cartocss_vrt_nastran_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier118 import extract_cartocss_vrt_nastran_skeleton as _fn

    return _fn(source, path, band=band)


def extract_materialx_renderman_fgd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier118 import extract_materialx_renderman_fgd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_inform7_tjs_ibmi_dds_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier118 import extract_inform7_tjs_ibmi_dds_skeleton as _fn

    return _fn(source, path, band=band)


def extract_autosar_a2l_fieldbus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier119 import extract_autosar_a2l_fieldbus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ttx_designspace_ppd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier119 import extract_ttx_designspace_ppd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ttcn3_yin_sdl_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier119 import extract_ttcn3_yin_sdl_telecom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ecsv_spice_mtx_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier119 import extract_ecsv_spice_mtx_astro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_source2_gsc_condor_dvc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier119 import extract_source2_gsc_condor_dvc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ipxe_butane_routeros_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier120 import extract_ipxe_butane_routeros_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nearley_treetop_ttir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier120 import extract_nearley_treetop_ttir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mgf_amber_genbank_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier120 import extract_mgf_amber_genbank_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_blackbird_serpent_tecplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier120 import extract_blackbird_serpent_tecplot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eos_nxos_hba_netacl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier120 import extract_eos_nxos_hba_netacl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zscript_papyrus_unreal_mod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier121 import extract_zscript_papyrus_unreal_mod_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemrdl_ipxact_vlsi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier121 import extract_systemrdl_ipxact_vlsi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plc_l5x_iec61499_scada_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier121 import extract_plc_l5x_iec61499_scada_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modflow_galaxy_grid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier121 import extract_modflow_galaxy_grid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bpftrace_ldap_authpolicy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier121 import extract_bpftrace_ldap_authpolicy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_smali_jasmin_gir_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier122 import extract_smali_jasmin_gir_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gdml_xtce_apdl_aero_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier122 import extract_gdml_xtce_apdl_aero_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dita_sdoc_mets_pub_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier122 import extract_dita_sdoc_mets_pub_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ifc_poly_bim_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier122 import extract_ifc_poly_bim_geo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_chai_ahk2_eql_embed_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier122 import extract_chai_ahk2_eql_embed_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pkg_vm_kickstart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier123 import extract_pkg_vm_kickstart_skeleton as _fn

    return _fn(source, path, band=band)


def extract_chordpro_synth_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier123 import extract_chordpro_synth_patch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_edi_fix_banking_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier123 import extract_edi_fix_banking_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnss_geodesy_nautical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier123 import extract_gnss_geodesy_nautical_skeleton as _fn

    return _fn(source, path, band=band)


def extract_freebasic_gawk_xgmml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier123 import extract_freebasic_gawk_xgmml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_proteomics_biopax_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier124 import extract_proteomics_biopax_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hoa_ltl_fof_stil_automata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier124 import extract_hoa_ltl_fof_stil_automata_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arch_asm_m68k_mips_avr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier124 import extract_arch_asm_m68k_mips_avr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unix_x11_rc_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier124 import extract_unix_x11_rc_config_skeleton as _fn

    return _fn(source, path, band=band)


def extract_schematron_mathml_tcx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier124 import extract_schematron_mathml_tcx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_templ_mako_webtpl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier125 import extract_templ_mako_webtpl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_souffle_jsonata_feel_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier125 import extract_souffle_jsonata_feel_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xcode_scheme_workspace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier125 import extract_xcode_scheme_workspace_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rviz_gazebo_vsh_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier125 import extract_rviz_gazebo_vsh_shader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qchem_cp2k_qe_dft_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier125 import extract_qchem_cp2k_qe_dft_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lookml_dbml_sql_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier126 import extract_lookml_dbml_sql_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hlo_stablehlo_amdgcn_mlir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier126 import extract_hlo_stablehlo_amdgcn_mlir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asmdef_gdextension_rsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier126 import extract_asmdef_gdextension_rsp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_a3m_hhm_uniprot_msa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier126 import extract_a3m_hhm_uniprot_msa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_appstream_flatpak_world_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier126 import extract_appstream_flatpak_world_skeleton as _fn

    return _fn(source, path, band=band)


def extract_candbc_drone_ros_repos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier127 import extract_candbc_drone_ros_repos_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opentofu_tftest_cloud_iac_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier127 import extract_opentofu_tftest_cloud_iac_skeleton as _fn

    return _fn(source, path, band=band)


def extract_conllu_textgrid_usfm_ling_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier127 import extract_conllu_textgrid_usfm_ling_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nmr_nef_bmrb_spectro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier127 import extract_nmr_nef_bmrb_spectro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ipkg_merlin_drat_proof_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier127 import extract_ipkg_merlin_drat_proof_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spdx_sarif_sbom_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier128 import extract_spdx_sarif_sbom_sec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bsdl_svf_rf_jtag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier128 import extract_bsdl_svf_rf_jtag_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pac_usercss_warc_web_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier128 import extract_pac_usercss_warc_web_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tetgen_mesh_eps_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier128 import extract_tetgen_mesh_eps_geo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gift_mediawiki_groff_edu_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier128 import extract_gift_mediawiki_groff_edu_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sigma_osquery_clamav_intel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier129 import extract_sigma_osquery_clamav_intel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cfd_chemkin_nml_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier129 import extract_cfd_chemkin_nml_deck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eagle_ulp_kicad_dru_eda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier129 import extract_eagle_ulp_kicad_dru_eda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vegalite_mscgen_blockdiag_viz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier129 import extract_vegalite_mscgen_blockdiag_viz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scxml_btproj_mde_statechart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier129 import extract_scxml_btproj_mde_statechart_skeleton as _fn

    return _fn(source, path, band=band)


def extract_easybuild_spack_conan_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier130 import extract_easybuild_spack_conan_pkg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fcmacro_jscad_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier130 import extract_fcmacro_jscad_cad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dimacs_gmpl_gams_opt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier130 import extract_dimacs_gmpl_gams_opt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_context_mkiv_eqn_typeset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier130 import extract_context_mkiv_eqn_typeset_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qgc_mission_ccsds_aero_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier130 import extract_qgc_mission_ccsds_aero_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dyalog_apl_link_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier131 import extract_dyalog_apl_link_skeleton as _fn

    return _fn(source, path, band=band)


def extract_algol68_bcpl_bliss_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier131 import extract_algol68_bcpl_bliss_sys_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idtech_ogre_material_game_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier131 import extract_idtech_ogre_material_game_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gel_partiql_yql_epl_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier131 import extract_gel_partiql_yql_epl_query_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sdp_siv_netdaemon_ctl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier131 import extract_sdp_siv_netdaemon_ctl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jsfx_eel2_dspreset_audio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier132 import extract_jsfx_eel2_dspreset_audio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xul_xbl_xrc_ui_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier132 import extract_xul_xbl_xrc_ui_skeleton as _fn

    return _fn(source, path, band=band)


def extract_robot_karate_bdd_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier132 import extract_robot_karate_bdd_test_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cicd_earthly_drone_pipeline_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier132 import extract_cicd_earthly_drone_pipeline_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spirv_ptxas_onnxtxt_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier132 import extract_spirv_ptxas_onnxtxt_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rgbds_65816_retro_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier133 import extract_rgbds_65816_retro_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_beancount_fpml_finance_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier133 import extract_beancount_fpml_finance_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fpga_hwh_qsys_soc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier133 import extract_fpga_hwh_qsys_soc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_extxyz_gromacs_rtp_chem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier133 import extract_extxyz_gromacs_rtp_chem_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ead_onix_ubl_archive_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier133 import extract_ead_onix_ubl_archive_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quadlet_butane_cloudinit_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier134 import extract_quadlet_butane_cloudinit_sys_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jte_pebble_volt_tpl_web_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier134 import extract_jte_pebble_volt_tpl_web_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gabc_pmx_humdrum_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier134 import extract_gabc_pmx_humdrum_music_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ncml_citygml_landxml_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier134 import extract_ncml_citygml_landxml_geo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gimple_ghc_stg_compiler_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier134 import extract_gimple_ghc_stg_compiler_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_warehouse_psql_duckdb_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier135 import extract_warehouse_psql_duckdb_sql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openinventor_x3dv_oogl_scene_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier135 import extract_openinventor_x3dv_oogl_scene_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csp_openssl_websec_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier135 import extract_csp_openssl_websec_policy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_iob_conll03_brat_ml_corpus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier135 import extract_iob_conll03_brat_ml_corpus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gff2_gtf2_menhir_bio_gram_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier135 import extract_gff2_gtf2_menhir_bio_gram_skeleton as _fn

    return _fn(source, path, band=band)


def extract_video_nle_vfx_compositing_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier136 import extract_video_nle_vfx_compositing_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quantum_qec_circuit_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier136 import extract_quantum_qec_circuit_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_automotive_capl_odx_diag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier136 import extract_automotive_capl_odx_diag_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ling_fst_praat_hunspell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier136 import extract_ling_fst_praat_hunspell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_neuroml_bngl_kappa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier136 import extract_bio_neuroml_bngl_kappa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_radio_seismo_epanet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier137 import extract_radio_seismo_epanet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retro_68k_8080_chiptune_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier137 import extract_retro_68k_8080_chiptune_skeleton as _fn

    return _fn(source, path, band=band)


def extract_process_calc_mcrl2_sygus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier137 import extract_process_calc_mcrl2_sygus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_if_zil_tads3_narrative_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier137 import extract_if_zil_tads3_narrative_skeleton as _fn

    return _fn(source, path, band=band)


def extract_net_ios_mikrotik_p4info_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier137 import extract_net_ios_mikrotik_p4info_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cellular_automata_golly_lsys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier138 import extract_cellular_automata_golly_lsys_skeleton as _fn

    return _fn(source, path, band=band)


def extract_linux_init_openrc_dinit_fw_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier138 import extract_linux_init_openrc_dinit_fw_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aviation_openair_fpl_aixm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier138 import extract_aviation_openair_fpl_aixm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_audio_genexpr_nyquist_xiz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier138 import extract_audio_genexpr_nyquist_xiz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mpost_excellon_ipc356_cam_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier138 import extract_mpost_excellon_ipc356_cam_skeleton as _fn

    return _fn(source, path, band=band)


def extract_optics_zemax_codev_lens_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier139 import extract_optics_zemax_codev_lens_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gzdoom_gldefs_dehacked_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier139 import extract_gzdoom_gldefs_dehacked_skeleton as _fn

    return _fn(source, path, band=band)


def extract_finance_iso20022_fixml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier139 import extract_finance_iso20022_fixml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ibm_ims_dbd_psb_mfs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier139 import extract_ibm_ims_dbd_psb_mfs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_waf_modsec_seclang_selinux_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier139 import extract_waf_modsec_seclang_selinux_skeleton as _fn

    return _fn(source, path, band=band)


def extract_uefi_edk2_firmware_vfr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier140 import extract_uefi_edk2_firmware_vfr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cas_gap_maple_singular_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier140 import extract_cas_gap_maple_singular_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gis_overpass_carto_style_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier140 import extract_gis_overpass_carto_style_skeleton as _fn

    return _fn(source, path, band=band)


def extract_uiua_lolcode_forth_esolang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier140 import extract_uiua_lolcode_forth_esolang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lazarus_oberon_pascal_lpi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier140 import extract_lazarus_oberon_pascal_lpi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arm_cmsis_svd_mcu_desc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier141 import extract_arm_cmsis_svd_mcu_desc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_industrial_robot_krl_rapid_ur_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier141 import extract_industrial_robot_krl_rapid_ur_skeleton as _fn

    return _fn(source, path, band=band)


def extract_planning_hddl_xcsp_gringo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier141 import extract_planning_hddl_xcsp_gringo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_daw_qtr_font_cid_metrics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier141 import extract_daw_qtr_font_cid_metrics_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jvm_tagx_facelet_freemarker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier141 import extract_jvm_tagx_facelet_freemarker_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rpc_ice_franca_idl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier142 import extract_rpc_ice_franca_idl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ebook_opf_ncx_alto_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier142 import extract_ebook_opf_ncx_alto_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gpu_cgfx_glslv_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier142 import extract_gpu_cgfx_glslv_shader_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fpga_vivado_xpr_cbp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier142 import extract_fpga_vivado_xpr_cbp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cfd_openfoam_dict_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier142 import extract_cfd_openfoam_dict_cas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_proof_dedukti_lambdapi_ott_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier143 import extract_proof_dedukti_lambdapi_ott_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idtech_md5_ldtk_level_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier143 import extract_idtech_md5_ldtk_level_skeleton as _fn

    return _fn(source, path, band=band)


def extract_autodock_dpf_inchi_ctab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier143 import extract_autodock_dpf_inchi_ctab_skeleton as _fn

    return _fn(source, path, band=band)


def extract_audio_aupreset_h2p_sampler_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier143 import extract_audio_aupreset_h2p_sampler_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pld_stapl_bsdl_jedec_cupl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier143 import extract_pld_stapl_bsdl_jedec_cupl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_omnetpp_ned_network_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier144 import extract_omnetpp_ned_network_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fricas_spad_aldor_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier144 import extract_fricas_spad_aldor_cas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_w3c_vxml_grxml_ssml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier144 import extract_w3c_vxml_grxml_ssml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eclipse_exsd_product_rcp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier144 import extract_eclipse_exsd_product_rcp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xml_xslfo_nvdl_ditaval_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier144 import extract_xml_xslfo_nvdl_ditaval_skeleton as _fn

    return _fn(source, path, band=band)


def extract_powerbi_tmdl_dax_pq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier145 import extract_powerbi_tmdl_dax_pq_skeleton as _fn

    return _fn(source, path, band=band)


def extract_authz_openfga_cedarschema_xacml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier145 import extract_authz_openfga_cedarschema_xacml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dotnet_pubxml_settings_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier145 import extract_dotnet_pubxml_settings_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_android_proguard_renderscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier145 import extract_android_proguard_renderscript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dft_abinit_siesta_papyrus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier145 import extract_dft_abinit_siesta_papyrus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_javaee_tld_xjb_jnlp_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier146 import extract_javaee_tld_xjb_jnlp_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retro_8051_6809_a51_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier146 import extract_retro_8051_6809_a51_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quantum_eqasm_xbb_qobj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier146 import extract_quantum_eqasm_xbb_qobj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_toolchain_asdf_mise_lint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier146 import extract_toolchain_asdf_mise_lint_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lsdyna_explicit_fea_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier146 import extract_lsdyna_explicit_fea_deck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_closure_soy_dust_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier147 import extract_closure_soy_dust_template_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dotnet_slnx_sqlproj_runsettings_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier147 import extract_dotnet_slnx_sqlproj_runsettings_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nasa_pvl_ivoa_adql_sci_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier147 import extract_nasa_pvl_ivoa_adql_sci_skeleton as _fn

    return _fn(source, path, band=band)


def extract_omg_bpmn2_dmn2_sirius_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier147 import extract_omg_bpmn2_dmn2_sirius_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_swig_iface_rockstar_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier147 import extract_swig_iface_rockstar_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cpp_template_impl_ipp_tpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier148 import extract_cpp_template_impl_ipp_tpp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_osgi_bnd_e4xmi_bundle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier148 import extract_osgi_bnd_e4xmi_bundle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sweave_rnw_ox_dynare_stat_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier148 import extract_sweave_rnw_ox_dynare_stat_skeleton as _fn

    return _fn(source, path, band=band)


def extract_atl_rgs_unity_controller_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier148 import extract_atl_rgs_unity_controller_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lisp_arc_picolisp_newlisp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier148 import extract_lisp_arc_picolisp_newlisp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bison_ypp_lpp_jison_sablecc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier149 import extract_bison_ypp_lpp_jison_sablecc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vdm_eventb_kore_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier149 import extract_vdm_eventb_kore_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ocio_clf_osim_sci_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier149 import extract_ocio_clf_osim_sci_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mof_ps1xml_resw_wsc_win_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier149 import extract_mof_ps1xml_resw_wsc_win_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier149 import extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_semweb_shexc_obda_r2rml_doap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier150 import extract_semweb_shexc_obda_r2rml_doap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hpc_x10_upc_sac_dex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier150 import extract_hpc_x10_upc_sac_dex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rddl_smc_jani_fsm_model_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier150 import extract_rddl_smc_jani_fsm_model_skeleton as _fn

    return _fn(source, path, band=band)


def extract_doxygen_alda_kern_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier150 import extract_doxygen_alda_kern_music_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cake_nant_scons_ldraw_bsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier150 import extract_cake_nant_scons_ldraw_bsh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sap_cds_bdef_ddls_rap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier151 import extract_sap_cds_bdef_ddls_rap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csp_fsp_lts_process_algebra_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier151 import extract_csp_fsp_lts_process_algebra_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eiffel_lazarus_vb6_proj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier151 import extract_eiffel_lazarus_vb6_proj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_litcoffee_cjsx_gren_effekt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier151 import extract_litcoffee_cjsx_gren_effekt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_blitzmax_purebasic_monkey2_oz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier151 import extract_blitzmax_purebasic_monkey2_oz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rexx_fgl_jcl_proc_mainframe_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier152 import extract_rexx_fgl_jcl_proc_mainframe_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sml_cm_cakeml_vhdl_sim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier152 import extract_sml_cm_cakeml_vhdl_sim_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nuxmv_ta_castep_vcml_formal_sci_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier152 import extract_nuxmv_ta_castep_vcml_formal_sci_skeleton as _fn

    return _fn(source, path, band=band)


def extract_otio_ale_sbe_jgf_vfx_schema_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier152 import extract_otio_ale_sbe_jgf_vfx_schema_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kicad_table_quadlet_metalink_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier152 import extract_kicad_table_quadlet_metalink_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pyhdl_clash_hardcaml_spark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier153 import extract_pyhdl_clash_hardcaml_spark_skeleton as _fn

    return _fn(source, path, band=band)


def extract_urweb_ecl_dlv_links_logic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier153 import extract_urweb_ecl_dlv_links_logic_skeleton as _fn

    return _fn(source, path, band=band)


def extract_godot_gdn_yyp_hxsl_game_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier153 import extract_godot_gdn_yyp_hxsl_game_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ridl_widl_cda_ocil_idl_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier153 import extract_ridl_widl_cda_ocil_idl_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mkfile_amm_jake_xstate_build_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier153 import extract_mkfile_amm_jake_xstate_build_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vs_polyglot_msbuild_proj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier154 import extract_vs_polyglot_msbuild_proj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cocor_atg_tablegen_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier154 import extract_cocor_atg_tablegen_grammar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hspice_liberty_silice_eda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier154 import extract_hspice_liberty_silice_eda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apple_tbd_msl_pkrvars_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier154 import extract_apple_tbd_msl_pkrvars_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_md_forcefield_qchem_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier154 import extract_md_forcefield_qchem_deck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aspnet_master_inx_isl_jxa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier155 import extract_aspnet_master_inx_isl_jxa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_semweb_rdfxml_turtle_owl2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier155 import extract_semweb_rdfxml_turtle_owl2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gem5_isa_aarch64_baksmali_hdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier155 import extract_gem5_isa_aarch64_baksmali_hdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dtrace_vtk_trc_lapw_sci_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier155 import extract_dtrace_vtk_trc_lapw_sci_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spin_gdmo_postscript_alt_lang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier155 import extract_spin_gdmo_postscript_alt_lang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dotnet_t4_edmx_ruleset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier156 import extract_dotnet_t4_edmx_ruleset_skeleton as _fn

    return _fn(source, path, band=band)


def extract_biblatex_bbx_cbx_lbx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier156 import extract_biblatex_bbx_cbx_lbx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_salesforce_aura_vf_relaxng_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier156 import extract_salesforce_aura_vf_relaxng_skeleton as _fn

    return _fn(source, path, band=band)


def extract_drawio_excalidraw_vrscene_diag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier156 import extract_drawio_excalidraw_vrscene_diag_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dmm_craft_menudef_uncrustify_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier156 import extract_dmm_craft_menudef_uncrustify_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modelica_aadl_ssp_eiffel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier157 import extract_modelica_aadl_ssp_eiffel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lalrpop_parol_alex_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier157 import extract_lalrpop_parol_alex_grammar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tptp_zimpl_gobra_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier157 import extract_tptp_zimpl_gobra_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retro_asm_uxntal_forth_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier157 import extract_retro_asm_uxntal_forth_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_pkg_gnome_schema_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier157 import extract_debian_pkg_gnome_schema_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_vlsi_eblif_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier158 import extract_eda_vlsi_eblif_cad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_stockholm_charmm_qchem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier158 import extract_bio_stockholm_charmm_qchem_skeleton as _fn

    return _fn(source, path, band=band)


def extract_reaper_sal_troff_info_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier158 import extract_reaper_sal_troff_info_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unix_xinetd_rc_daemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier158 import extract_unix_xinetd_rc_daemon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_if_tads_game_formal_alias_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier158 import extract_if_tads_game_formal_alias_skeleton as _fn

    return _fn(source, path, band=band)


def extract_valve_kv3_gzdoom_mod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier159 import extract_valve_kv3_gzdoom_mod_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jvm_jasm_parrot_nxc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier159 import extract_jvm_jasm_parrot_nxc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_routing_httpd_mail_infra_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier159 import extract_routing_httpd_mail_infra_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rpm_provisioning_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier159 import extract_rpm_provisioning_manifest_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rinex_geodesy_metar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier159 import extract_rinex_geodesy_metar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quant_pine_mql_afl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier160 import extract_quant_pine_mql_afl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_keyboard_xkb_terminfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier160 import extract_keyboard_xkb_terminfo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wayland_wm_conky_desktop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier160 import extract_wayland_wm_conky_desktop_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xpp_pta_linker_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier160 import extract_xpp_pta_linker_script_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_neuro_astro_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier160 import extract_bio_neuro_astro_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vsix_dgml_aspnet_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier161 import extract_vsix_dgml_aspnet_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fem_openfoam_pvtk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier161 import extract_fem_openfoam_pvtk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tick_painless_bi_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier161 import extract_tick_painless_bi_query_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sva_fpga_timing_ddf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier161 import extract_sva_fpga_timing_ddf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_music_dsl_vb_designer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier161 import extract_music_dsl_vb_designer_skeleton as _fn

    return _fn(source, path, band=band)


def extract_maya_ies_3d_ascii_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier162 import extract_maya_ies_3d_ascii_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cas_maxima_gauss_spss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier162 import extract_cas_maxima_gauss_spss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sgml_s1000d_avpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier162 import extract_sgml_s1000d_avpr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_devops_iac_ignore_xcode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier162 import extract_devops_iac_ignore_xcode_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mainframe_natural_label_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier162 import extract_mainframe_natural_label_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_netlogo_gaml_energyplus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier163 import extract_netlogo_gaml_energyplus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_seatbelt_sandbox_mobileconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier163 import extract_seatbelt_sandbox_mobileconfig_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jakt_ante_zir_gle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier163 import extract_jakt_ante_zir_gle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fastlane_rake_snake_mlproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier163 import extract_fastlane_rake_snake_mlproj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xmp_spice_kvn_skos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier163 import extract_xmp_spice_kvn_skos_skeleton as _fn

    return _fn(source, path, band=band)


def extract_defold_engine_proto_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier164 import extract_defold_engine_proto_script_skeleton as _fn

    return _fn(source, path, band=band)


def extract_formal_arend_lem_btor_essence_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier164 import extract_formal_arend_lem_btor_essence_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unity_uxml_timeline_shaderinc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier164 import extract_unity_uxml_timeline_shaderinc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idtech_rf_sgdc_elmer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier164 import extract_idtech_rf_sgdc_elmer_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cloud_procfile_coredns_snyk_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier164 import extract_cloud_procfile_coredns_snyk_sys_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asam_opendrive_webots_argos_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier165 import extract_asam_opendrive_webots_argos_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sublime_textmate_vscode_ws_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier165 import extract_sublime_textmate_vscode_ws_skeleton as _fn

    return _fn(source, path, band=band)


def extract_intellij_eclipse_xcode_hocr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier165 import extract_intellij_eclipse_xcode_hocr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_xilinx_cmsis_lihata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier165 import extract_eda_xilinx_cmsis_lihata_skeleton as _fn

    return _fn(source, path, band=band)


def extract_daw_gendsp_carla_hydrogen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier165 import extract_daw_gendsp_carla_hydrogen_skeleton as _fn

    return _fn(source, path, band=band)


def extract_natvis_idc_yaral_re_dbg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier166 import extract_natvis_idc_yaral_re_dbg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kettle_tableau_bpel_traceql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier166 import extract_kettle_tableau_bpel_traceql_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qgis_tldraw_tilejson_vfx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier166 import extract_qgis_tldraw_tilejson_vfx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_iec61850_hla_uorb_industrial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier166 import extract_iec61850_hla_uorb_industrial_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xasm_meep_mpb_quantum_em_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier166 import extract_xasm_meep_mpb_quantum_em_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mjml_web_toolchain_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier167 import extract_mjml_web_toolchain_config_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apple_xcprivacy_testplan_rsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier167 import extract_apple_xcprivacy_testplan_rsh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_biopath_gpml_kgml_rsf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier167 import extract_biopath_gpml_kgml_rsf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vs_wapproj_trx_rproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier167 import extract_vs_wapproj_trx_rproj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_slicer_cura_fff_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier167 import extract_slicer_cura_fff_cad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xtext_mwe2_sysml_reqif_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier168 import extract_xtext_mwe2_sysml_reqif_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kde_kcfg_notify_hwdb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier168 import extract_kde_kcfg_notify_hwdb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jvm_jspf_kte_qute_jad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier168 import extract_jvm_jspf_kte_qute_jad_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lyx_jmd_sweave_wiki_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier168 import extract_lyx_jmd_sweave_wiki_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quakec_con_fomod_decaldef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier168 import extract_quakec_con_fomod_decaldef_skeleton as _fn

    return _fn(source, path, band=band)


def extract_petri_pnml_lola_tina_epml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier169 import extract_petri_pnml_lola_tina_epml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_birt_fop_jdo_talend_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier169 import extract_birt_fop_jdo_talend_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bmfont_gimp_palette_ctf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier169 import extract_bmfont_gimp_palette_ctf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fpga_bmm_mmi_jlink_mxproject_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier169 import extract_fpga_bmm_mmi_jlink_mxproject_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ci_linter_nycrc_url_adm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier169 import extract_ci_linter_nycrc_url_adm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cfml_component_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier170 import extract_cfml_component_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mel_macro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier170 import extract_mel_macro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gemtext_texinfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier170 import extract_gemtext_texinfo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gohtml_install_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier170 import extract_gohtml_install_skeleton as _fn

    return _fn(source, path, band=band)


def extract_formal_gxl_ipe_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier170 import extract_formal_gxl_ipe_skeleton as _fn

    return _fn(source, path, band=band)


def extract_diagram_papyrus_sbgn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier171 import extract_diagram_papyrus_sbgn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tex_clo_fd_tikz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier171 import extract_tex_clo_fd_tikz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_godot_dialogue_aslx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier171 import extract_godot_dialogue_aslx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vax_macro32_bliss_apl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier171 import extract_vax_macro32_bliss_apl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vhost_proxy_xrdml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier171 import extract_vhost_proxy_xrdml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scribble_rhombus_sxp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier172 import extract_scribble_rhombus_sxp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spoofax_rascal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier172 import extract_spoofax_rascal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bicepparam_vsct_delphi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier172 import extract_bicepparam_vsct_delphi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wesl_bh_modest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier172 import extract_wesl_bh_modest_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pmml_wkt2_toolchain_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier172 import extract_pmml_wkt2_toolchain_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sap_hana_abap_rap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier173 import extract_sap_hana_abap_rap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_libreoffice_scribus_icml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier173 import extract_libreoffice_scribus_icml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_quantum_xsf_dftb_mzid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier173 import extract_quantum_xsf_dftb_mzid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_ipc2581_spice_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier173 import extract_eda_ipc2581_spice_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemd_policy_xoml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier173 import extract_systemd_policy_xoml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_erlang_leex_yecc_dtl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier174 import extract_erlang_leex_yecc_dtl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ats_clean_oberon_curry_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier174 import extract_ats_clean_oberon_curry_skeleton as _fn

    return _fn(source, path, band=band)


def extract_luxrender_geometry_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier174 import extract_luxrender_geometry_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_phylo_mrbayes_hmmer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier174 import extract_phylo_mrbayes_hmmer_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jetbrains_sublime_jpdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier174 import extract_jetbrains_sublime_jpdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qml_meta_wxfb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier175 import extract_qml_meta_wxfb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_distro_repo_ignition_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier175 import extract_distro_repo_ignition_skeleton as _fn

    return _fn(source, path, band=band)


def extract_picat_bosque_c2_tonel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier175 import extract_picat_bosque_c2_tonel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scons_bjam_tup_lint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier175 import extract_scons_bjam_tup_lint_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opendap_premis_archival_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier175 import extract_opendap_premis_archival_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cocoon_wsdd_faces_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier176 import extract_cocoon_wsdd_faces_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vrl_logstash_nagios_alfa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier176 import extract_vrl_logstash_nagios_alfa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_satysfi_sile_zim_pub_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier176 import extract_satysfi_sile_zim_pub_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unicon_plm_algol_urbi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier176 import extract_unicon_plm_algol_urbi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_synth_patch_qpj_gis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier176 import extract_synth_patch_qpj_gis_skeleton as _fn

    return _fn(source, path, band=band)


def extract_miniprogram_wxml_wxss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier177 import extract_miniprogram_wxml_wxss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_powerbuilder_abap_easytrieve_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier177 import extract_powerbuilder_abap_easytrieve_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nwscript_lslp_adv3_rgss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier177 import extract_nwscript_lslp_adv3_rgss_skeleton as _fn

    return _fn(source, path, band=band)


def extract_akoma_ruleml_dxl_ixbrl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier177 import extract_akoma_ruleml_dxl_ixbrl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_karel_plcopen_velocity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier177 import extract_karel_plcopen_velocity_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kaitai_txtpb_schema_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier178 import extract_kaitai_txtpb_schema_skeleton as _fn

    return _fn(source, path, band=band)


def extract_swiftiface_dconf_pssc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier178 import extract_swiftiface_dconf_pssc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_soot_jimple_stratego_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier178 import extract_soot_jimple_stratego_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kakoune_rpmspec_shellrc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier178 import extract_kakoune_rpmspec_shellrc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opl_mosel_npl_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier178 import extract_opl_mosel_npl_telecom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arduino_ino_embedded_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier179 import extract_arduino_ino_embedded_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vex_ogre_material_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier179 import extract_vex_ogre_material_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fastbuild_easybuild_sky_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier179 import extract_fastbuild_easybuild_sky_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gauge_tavern_venom_qa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier179 import extract_gauge_tavern_venom_qa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_latexmk_pajek_openfoam_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier179 import extract_latexmk_pajek_openfoam_skeleton as _fn

    return _fn(source, path, band=band)


def extract_avisynth_dctl_jsfx_media_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier180 import extract_avisynth_dctl_jsfx_media_skeleton as _fn

    return _fn(source, path, band=band)


def extract_inko_fantom_umka_cyber_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier180 import extract_inko_fantom_umka_cyber_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wannier_plumed_madx_physics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier180 import extract_wannier_plumed_madx_physics_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scheme_aleo_sophia_contract_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier180 import extract_scheme_aleo_sophia_contract_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cloud_devfile_ci_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier180 import extract_cloud_devfile_ci_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apertium_cg3_nlp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier181 import extract_apertium_cg3_nlp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hpsg_tdl_amr_treebank_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier181 import extract_hpsg_tdl_amr_treebank_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openfl_lime_qsp_quickbms_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier181 import extract_openfl_lime_qsp_quickbms_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retro_asm_graphviz_texmacs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier181 import extract_retro_asm_graphviz_texmacs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gqls_powerquery_bio_xds_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier181 import extract_gqls_powerquery_bio_xds_skeleton as _fn

    return _fn(source, path, band=band)


def extract_codeql_osquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier182 import extract_codeql_osquery_skeleton as _fn

    return _fn(source, path, band=band)


def extract_twincat_plcopen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier182 import extract_twincat_plcopen_skeleton as _fn

    return _fn(source, path, band=band)


def extract_freefem_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier182 import extract_freefem_cas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jass_wurst_game_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier182 import extract_jass_wurst_game_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cmm_kind_frege_logica_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier182 import extract_cmm_kind_frege_logica_skeleton as _fn

    return _fn(source, path, band=band)


def extract_guido_mml_tracker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier183 import extract_guido_mml_tracker_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lofar_spice_radio_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier183 import extract_lofar_spice_radio_astro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_modflow_swan_hydro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier183 import extract_modflow_swan_hydro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_telecom_radius_enterprise_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier183 import extract_telecom_radius_enterprise_skeleton as _fn

    return _fn(source, path, band=band)


def extract_esoteric_robotics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier183 import extract_esoteric_robotics_skeleton as _fn

    return _fn(source, path, band=band)


def extract_catala_concerto_ergo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier184 import extract_catala_concerto_ergo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openehr_kerml_ocl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier184 import extract_openehr_kerml_ocl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qlik_lookml_econ_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier184 import extract_qlik_lookml_econ_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ti_xdc_mcuxpresso_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier184 import extract_ti_xdc_mcuxpresso_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dialog_naninovel_if_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier184 import extract_dialog_naninovel_if_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fusion_vfx_macro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier185 import extract_fusion_vfx_macro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plpgsql_mson_bebop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier185 import extract_plpgsql_mson_bebop_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ctest_vloga_ibis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier185 import extract_ctest_vloga_ibis_skeleton as _fn

    return _fn(source, path, band=band)


def extract_figlet_svgbob_spmd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier185 import extract_figlet_svgbob_spmd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kuka_src_flowgraph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier185 import extract_kuka_src_flowgraph_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bsl_onescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier186 import extract_bsl_onescript_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wenyan_nadeshiko_kumir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier186 import extract_wenyan_nadeshiko_kumir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_calyx_llhd_bluespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier186 import extract_calyx_llhd_bluespec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hyperscript_lasso_netlogo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier186 import extract_hyperscript_lasso_netlogo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qe_abinit_gromacs_db_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier186 import extract_qe_abinit_gromacs_db_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nmap_nse_nasl_cna_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier187 import extract_nmap_nse_nasl_cna_skeleton as _fn

    return _fn(source, path, band=band)


def extract_miller_oils_xonsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier187 import extract_miller_oils_xonsh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_drools_mvel_flora_rules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier187 import extract_drools_mvel_flora_rules_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sparksql_fql_sdlpr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier187 import extract_sparksql_fql_sdlpr_skeleton as _fn

    return _fn(source, path, band=band)


def extract_music_synth_patch_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier187 import extract_music_synth_patch_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_esterel_rebeca_jpf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier188 import extract_esterel_rebeca_jpf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_epics_snl_ioc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier188 import extract_epics_snl_ioc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_amber_vmd_chimerax_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier188 import extract_amber_vmd_chimerax_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qlcplus_dmx_lighting_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier188 import extract_qlcplus_dmx_lighting_skeleton as _fn

    return _fn(source, path, band=band)


def extract_langium_pollen_lout_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier188 import extract_langium_pollen_lout_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asterisk_ael_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier189 import extract_asterisk_ael_telecom_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clarion_4gl_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier189 import extract_clarion_4gl_template_skeleton as _fn

    return _fn(source, path, band=band)


def extract_torque_vjass_geant4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier189 import extract_torque_vjass_geant4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_murex_rawtherapee_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier189 import extract_murex_rawtherapee_skeleton as _fn

    return _fn(source, path, band=band)


def extract_paraview_vms_cbmc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier189 import extract_paraview_vms_cbmc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_klayout_drc_lvs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier190 import extract_klayout_drc_lvs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_verilator_vlt_eda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier190 import extract_verilator_vlt_eda_skeleton as _fn

    return _fn(source, path, band=band)


def extract_valgrind_supp_secrules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier190 import extract_valgrind_supp_secrules_skeleton as _fn

    return _fn(source, path, band=band)


def extract_neuromorpho_swc_prover9_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier190 import extract_neuromorpho_swc_prover9_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tracktion_daw_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier190 import extract_tracktion_daw_patch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_retroarch_shader_preset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier191 import extract_retroarch_shader_preset_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gzdoom_opentoonz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier191 import extract_gzdoom_opentoonz_skeleton as _fn

    return _fn(source, path, band=band)


def extract_drake_gmat_aerospace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier191 import extract_drake_gmat_aerospace_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wrf_wps_njoy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier191 import extract_wrf_wps_njoy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lintian_firejail_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier191 import extract_lintian_firejail_skeleton as _fn

    return _fn(source, path, band=band)


def extract_segger_emproject_dofile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier192 import extract_segger_emproject_dofile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opcua_nodeset_bacnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier192 import extract_opcua_nodeset_bacnet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_motif_uil_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier192 import extract_motif_uil_skeleton as _fn

    return _fn(source, path, band=band)


def extract_installshield_aimms_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier192 import extract_installshield_aimms_skeleton as _fn

    return _fn(source, path, band=band)


def extract_miranda_mesh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier192 import extract_miranda_mesh_skeleton as _fn

    return _fn(source, path, band=band)


def extract_freebsd_ucl_illumos_mog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier193 import extract_freebsd_ucl_illumos_mog_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rpsl_stig_ckl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier193 import extract_rpsl_stig_ckl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tas_emulator_dosbox_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier193 import extract_tas_emulator_dosbox_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vesta_nexml_crystal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier193 import extract_vesta_nexml_crystal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_neomutt_pgbouncer_unix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier193 import extract_neomutt_pgbouncer_unix_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pulseaudio_alsa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier194 import extract_pulseaudio_alsa_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gerris_moose_xspec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier194 import extract_gerris_moose_xspec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vs_filters_keil_uvproj_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier194 import extract_vs_filters_keil_uvproj_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arpa_ngram_htk_mlf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier194 import extract_arpa_ngram_htk_mlf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cvrplib_vrp_pdn_pbn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier194 import extract_cvrplib_vrp_pdn_pbn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_altera_ahdl_quartus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier195 import extract_altera_ahdl_quartus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xilinx_edk_mhs_xco_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier195 import extract_xilinx_edk_mhs_xco_skeleton as _fn

    return _fn(source, path, band=band)


def extract_calibre_svrf_cadence_drf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier195 import extract_calibre_svrf_cadence_drf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unity_inputactions_blockdiag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier195 import extract_unity_inputactions_blockdiag_skeleton as _fn

    return _fn(source, path, band=band)


def extract_monit_vsprops_gimp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier195 import extract_monit_vsprops_gimp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_php_phpt_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier196 import extract_php_phpt_test_skeleton as _fn

    return _fn(source, path, band=band)


def extract_swift_gyb_mintfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier196 import extract_swift_gyb_mintfile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_r_rd_rprofile_namespace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier196 import extract_r_rd_rprofile_namespace_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ruby_jbuilder_rabl_thor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier196 import extract_ruby_jbuilder_rabl_thor_skeleton as _fn

    return _fn(source, path, band=band)


def extract_perl_psgi_ep_mason_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier196 import extract_perl_psgi_ep_mason_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mugen_cns_air_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier197 import extract_mugen_cns_air_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gcov_lcov_valgrind_trace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier197 import extract_gcov_lcov_valgrind_trace_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fluent_jou_qucs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier197 import extract_fluent_jou_qucs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openbve_b3d_msts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier197 import extract_openbve_b3d_msts_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vifm_getmail_ocamlinit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier197 import extract_vifm_getmail_ocamlinit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tptp_progress_p_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier198 import extract_tptp_progress_p_skeleton as _fn

    return _fn(source, path, band=band)


def extract_textx_spoofax_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier198 import extract_textx_spoofax_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_capistrano_cap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier198 import extract_capistrano_cap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_x11_session_keybind_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier198 import extract_x11_session_keybind_skeleton as _fn

    return _fn(source, path, band=band)


def extract_snmp_smiv2_mib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier198 import extract_snmp_smiv2_mib_skeleton as _fn

    return _fn(source, path, band=band)


def extract_metamath_mm0_mm1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier199 import extract_metamath_mm0_mm1_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ocaml_eliom_ocp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier199 import extract_ocaml_eliom_ocp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fortran_fypp_cuf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier199 import extract_fortran_fypp_cuf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cakephp_ctp_ruby_builder_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier199 import extract_cakephp_ctp_ruby_builder_skeleton as _fn

    return _fn(source, path, band=band)


def extract_erlang_escript_stata_smcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier199 import extract_erlang_escript_stata_smcl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cvc_cvc4_smt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier200 import extract_cvc_cvc4_smt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_smalltalk_ston_slate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier200 import extract_smalltalk_ston_slate_skeleton as _fn

    return _fn(source, path, band=band)


def extract_groovy_gvy_bloop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier200 import extract_groovy_gvy_bloop_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yap_kawa_rkts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier200 import extract_yap_kawa_rkts_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nrrd_metaimage_stata_dct_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier200 import extract_nrrd_metaimage_stata_dct_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tera_askama_djhtml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier201 import extract_tera_askama_djhtml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_autoconf_in_make_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier201 import extract_autoconf_in_make_skeleton as _fn

    return _fn(source, path, band=band)


def extract_geda_pcb_drc_lvs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier201 import extract_geda_pcb_drc_lvs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rscript_rpres_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier201 import extract_rscript_rpres_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xbel_sami_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier201 import extract_xbel_sami_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cson_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier202 import extract_cson_config_skeleton as _fn

    return _fn(source, path, band=band)


def extract_js_jst_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier202 import extract_js_jst_template_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ada_gnat_ali_adc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier202 import extract_ada_gnat_ali_adc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_procmail_exim4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier202 import extract_procmail_exim4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_radare2_valgrind_prof_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier202 import extract_radare2_valgrind_prof_skeleton as _fn

    return _fn(source, path, band=band)


def extract_checksum_manifest_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier203 import extract_checksum_manifest_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shotcut_mlt_project_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier203 import extract_shotcut_mlt_project_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cloud_infra_cfn_drizzle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier203 import extract_cloud_infra_cfn_drizzle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cnc_eia_mpt_ncc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier203 import extract_cnc_eia_mpt_ncc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_explicit_kernel_compute_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier203 import extract_explicit_kernel_compute_skeleton as _fn

    return _fn(source, path, band=band)


def extract_netpbm_image_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier204 import extract_netpbm_image_skeleton as _fn

    return _fn(source, path, band=band)


def extract_patch_reject_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier204 import extract_patch_reject_skeleton as _fn

    return _fn(source, path, band=band)


def extract_linker_ver_abi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier204 import extract_linker_ver_abi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arm_scatter_embedded_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier204 import extract_arm_scatter_embedded_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vasp_qe_electronic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier204 import extract_vasp_qe_electronic_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cron_anacron_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier205 import extract_cron_anacron_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ghc_profile_hpc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier205 import extract_ghc_profile_hpc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_gvf_blast_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier205 import extract_bio_gvf_blast_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ilasm_kasm_llvm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier205 import extract_ilasm_kasm_llvm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_toolchain_version_narinfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier205 import extract_toolchain_version_narinfo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qbf_maxsat_aiger_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier206 import extract_qbf_maxsat_aiger_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gis_worldfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier206 import extract_gis_worldfile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sextractor_conv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier206 import extract_sextractor_conv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gaussian_g98_g03_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier206 import extract_gaussian_g98_g03_skeleton as _fn

    return _fn(source, path, band=band)


def extract_infra_terragrunt_paket_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier206 import extract_infra_terragrunt_paket_skeleton as _fn

    return _fn(source, path, band=band)


def extract_iec_plc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier207 import extract_iec_plc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csound_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier207 import extract_csound_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nasdaq_itch_ouch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier207 import extract_nasdaq_itch_ouch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mix_swiftpm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier207 import extract_mix_swiftpm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_perl_header_ph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier207 import extract_perl_header_ph_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fortran_f18_ftn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier208 import extract_fortran_f18_ftn_skeleton as _fn

    return _fn(source, path, band=band)


def extract_csx_vbnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier208 import extract_csx_vbnet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_racket_dat_lpy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier208 import extract_racket_dat_lpy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arch_asm_rv_arm64_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier208 import extract_arch_asm_rv_arm64_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cvc5_byacc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier208 import extract_cvc5_byacc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jshell_groovy_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier209 import extract_jshell_groovy_dsl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pharo_squeak_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier209 import extract_pharo_squeak_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cnc_firmware_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier209 import extract_cnc_firmware_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_java_tpl_thymeleaf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier209 import extract_java_tpl_thymeleaf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opencl_dpcpp_kernel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier209 import extract_opencl_dpcpp_kernel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cminusminus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier210 import extract_cminusminus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cas_maxima_pluto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier210 import extract_cas_maxima_pluto_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ldap_oid_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier210 import extract_ldap_oid_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vfp_plsql_pll_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier210 import extract_vfp_plsql_pll_skeleton as _fn

    return _fn(source, path, band=band)


def extract_elixir_wlt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier210 import extract_elixir_wlt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_raku_pl6_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier211 import extract_raku_pl6_test_skeleton as _fn

    return _fn(source, path, band=band)


def extract_puppet_epp_ops_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier211 import extract_puppet_epp_ops_skeleton as _fn

    return _fn(source, path, band=band)


def extract_borgo_myr_chapel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier211 import extract_borgo_myr_chapel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nimcfg_systemd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier211 import extract_nimcfg_systemd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_contcar_turbomole_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier211 import extract_contcar_turbomole_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vhdl_inst_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier212 import extract_vhdl_inst_template_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pfam_alignment_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier212 import extract_pfam_alignment_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gold_jflex_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier212 import extract_gold_jflex_grammar_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cobol_itk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier212 import extract_cobol_itk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aafig_mpx_changelog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier212 import extract_aafig_mpx_changelog_skeleton as _fn

    return _fn(source, path, band=band)


def extract_citation_cff_bibtex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier213 import extract_citation_cff_bibtex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_openapi_swagger_osv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier213 import extract_openapi_swagger_osv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xyce_kicad_pads_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier213 import extract_xyce_kicad_pads_skeleton as _fn

    return _fn(source, path, band=band)


def extract_trelby_highland_sfen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier213 import extract_trelby_highland_sfen_skeleton as _fn

    return _fn(source, path, band=band)


def extract_latex_aux_index_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier213 import extract_latex_aux_index_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jaxb_ktm_jav_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier214 import extract_jaxb_ktm_jav_skeleton as _fn

    return _fn(source, path, band=band)


def extract_omp_acc_kokkos_raja_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier214 import extract_omp_acc_kokkos_raja_skeleton as _fn

    return _fn(source, path, band=band)


def extract_taichi_triton_kernel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier214 import extract_taichi_triton_kernel_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kea_notmuch_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier214 import extract_kea_notmuch_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stylex_play_rats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier214 import extract_stylex_play_rats_skeleton as _fn

    return _fn(source, path, band=band)


def extract_man_sec469_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier215 import extract_man_sec469_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rakudoc_doxy_yard_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier215 import extract_rakudoc_doxy_yard_skeleton as _fn

    return _fn(source, path, band=band)


def extract_flamegraph_objdump_perf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier215 import extract_flamegraph_objdump_perf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_htmlhelp_hhp_hhc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier215 import extract_htmlhelp_hhp_hhc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_i18n_bio_psv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier215 import extract_i18n_bio_psv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_theme_cursor_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier216 import extract_theme_cursor_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wx_eda_altium_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier216 import extract_wx_eda_altium_skeleton as _fn

    return _fn(source, path, band=band)


def extract_oai_marc_acronym_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier216 import extract_oai_marc_acronym_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fwf_adv_sbx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier216 import extract_fwf_adv_sbx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_plg_at_simulink_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier216 import extract_plg_at_simulink_skeleton as _fn

    return _fn(source, path, band=band)


def extract_noir_reach_lll_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier217 import extract_noir_reach_lll_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ppl_probabilistic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier217 import extract_ppl_probabilistic_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cafeobj_mozart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier217 import extract_cafeobj_mozart_skeleton as _fn

    return _fn(source, path, band=band)


def extract_symvers_ampl_nl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier217 import extract_symvers_ampl_nl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fullname_alt_src_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier217 import extract_fullname_alt_src_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mplus_limdep_sem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier218 import extract_mplus_limdep_sem_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ed_caf_boron_iol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier218 import extract_ed_caf_boron_iol_skeleton as _fn

    return _fn(source, path, band=band)


def extract_babashka_tvm_pymc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier218 import extract_babashka_tvm_pymc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_id_sac_sepia_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier218 import extract_id_sac_sepia_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aml_vv_eft_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier218 import extract_aml_vv_eft_skeleton as _fn

    return _fn(source, path, band=band)


def extract_alt_unix_shell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier219 import extract_alt_unix_shell_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wrap_latexmk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier219 import extract_wrap_latexmk_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cocoa5_giac_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier219 import extract_cocoa5_giac_cas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_veusz_gnuplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier219 import extract_veusz_gnuplot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wannier_vasp_electronic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier219 import extract_wannier_vasp_electronic_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idf_hyperlynx_pcb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier220 import extract_idf_hyperlynx_pcb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_arch_asm_vec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier220 import extract_arch_asm_vec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_libtool_autoinstall_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier220 import extract_libtool_autoinstall_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nbo_vasp_density_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier220 import extract_nbo_vasp_density_skeleton as _fn

    return _fn(source, path, band=band)


def extract_formatter_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier220 import extract_formatter_linter_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zephyr_asdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier221 import extract_zephyr_asdl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ahk2_kix_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier221 import extract_ahk2_kix_script_skeleton as _fn

    return _fn(source, path, band=band)


def extract_man_spec_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier221 import extract_man_spec_sec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qchem_basis_orca_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier221 import extract_qchem_basis_orca_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gsea_phylo_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier221 import extract_gsea_phylo_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clixml_aip_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier222 import extract_clixml_aip_xml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dwt_lbi_edml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier222 import extract_dwt_lbi_edml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_latex_glg_brf_lai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier222 import extract_latex_glg_brf_lai_skeleton as _fn

    return _fn(source, path, band=band)


def extract_chem_can_inchikey_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier222 import extract_chem_can_inchikey_skeleton as _fn

    return _fn(source, path, band=band)


def extract_axd_legend_cnv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier222 import extract_axd_legend_cnv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sanitizer_supp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier223 import extract_sanitizer_supp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sysv_manpage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier223 import extract_sysv_manpage_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_aux_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier223 import extract_debian_aux_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_miranda_hope_ick_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier223 import extract_miranda_hope_ick_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xindy_ipset_boot_lang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier223 import extract_xindy_ipset_boot_lang_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fltk_form_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier224 import extract_fltk_form_cas_skeleton as _fn

    return _fn(source, path, band=band)


def extract_net_tc_routing_cloudinit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier224 import extract_net_tc_routing_cloudinit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_clangd_re_wmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier224 import extract_clangd_re_wmi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_menu_res_parslet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier224 import extract_menu_res_parslet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_py_env_pkg_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier224 import extract_py_env_pkg_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wm_rofi_dunst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier225 import extract_wm_rofi_dunst_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hb_sparse_medit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier225 import extract_hb_sparse_medit_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lut_sxml_bencode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier225 import extract_lut_sxml_bencode_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tinker_hin_rsmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier225 import extract_tinker_hin_rsmi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cdxj_mail_rsync_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier225 import extract_cdxj_mail_rsync_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bazel_puppet_sys_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier226 import extract_bazel_puppet_sys_skeleton as _fn

    return _fn(source, path, band=band)


def extract_unix_svc_desktop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier226 import extract_unix_svc_desktop_skeleton as _fn

    return _fn(source, path, band=band)


def extract_isi_ciw_vcal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier226 import extract_isi_ciw_vcal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_iscas_tek_rinex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier226 import extract_iscas_tek_rinex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fontforge_pe_earley_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier226 import extract_fontforge_pe_earley_skeleton as _fn

    return _fn(source, path, band=band)


def extract_knuth_cweb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier227 import extract_knuth_cweb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cubical_hott_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier227 import extract_cubical_hott_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kbuild_plist_quilt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier227 import extract_kbuild_plist_quilt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_amber_namd_md_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier227 import extract_amber_namd_md_skeleton as _fn

    return _fn(source, path, band=band)


def extract_crystal_xrd_shelx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier227 import extract_crystal_xrd_shelx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_asic_sta_magic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier228 import extract_asic_sta_magic_skeleton as _fn

    return _fn(source, path, band=band)


def extract_seismo_iris_resp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier228 import extract_seismo_iris_resp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hspice_meas_tbl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier228 import extract_hspice_meas_tbl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_doku_trac_weave_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier228 import extract_doku_trac_weave_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jtl_f4m_abidiff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier228 import extract_jtl_f4m_abidiff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_yocto_wic_groff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier229 import extract_yocto_wic_groff_skeleton as _fn

    return _fn(source, path, band=band)


def extract_octo_retro_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier229 import extract_octo_retro_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_fofn_pileup_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier229 import extract_bio_fofn_pileup_skeleton as _fn

    return _fn(source, path, band=band)


def extract_luametatex_glyph_mus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier229 import extract_luametatex_glyph_mus_skeleton as _fn

    return _fn(source, path, band=band)


def extract_emacs_data_ghostty_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier229 import extract_emacs_data_ghostty_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zope_dtml_thyme_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier230 import extract_zope_dtml_thyme_skeleton as _fn

    return _fn(source, path, band=band)


def extract_storm_cafeobj_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier230 import extract_storm_cafeobj_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cfx_nastran_cfd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier230 import extract_cfx_nastran_cfd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_compiler_ir_text_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier230 import extract_compiler_ir_text_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ahdl_netplan_bake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier230 import extract_ahdl_netplan_bake_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_init_logcheck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier231 import extract_debian_init_logcheck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_coverage_test_report_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier231 import extract_coverage_test_report_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sqlfluff_asdf_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier231 import extract_sqlfluff_asdf_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_comppascal_mod2_clu_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier231 import extract_comppascal_mod2_clu_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ibm_s370_ispf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier231 import extract_ibm_s370_ispf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_term_mux_shell_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier232 import extract_term_mux_shell_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nbo_archive_pyscf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier232 import extract_nbo_archive_pyscf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_golf_esolang_array_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier232 import extract_golf_esolang_array_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cicd_pipeline_tool_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier232 import extract_cicd_pipeline_tool_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nzb_synctex_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier232 import extract_nzb_synctex_policy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_rhythm_chart_step_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier233 import extract_rhythm_chart_step_skeleton as _fn

    return _fn(source, path, band=band)


def extract_finance_xhb_peppol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier233 import extract_finance_xhb_peppol_skeleton as _fn

    return _fn(source, path, band=band)


def extract_linux_autofs_boot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier233 import extract_linux_autofs_boot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dns_route_daemon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier233 import extract_dns_route_daemon_skeleton as _fn

    return _fn(source, path, band=band)


def extract_soap_physics_input_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier233 import extract_soap_physics_input_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ldjson_struct_log_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier234 import extract_ldjson_struct_log_skeleton as _fn

    return _fn(source, path, band=band)


def extract_eda_erc_spice3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier234 import extract_eda_erc_spice3_skeleton as _fn

    return _fn(source, path, band=band)


def extract_js_bundler_linter_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier234 import extract_js_bundler_linter_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mol_elec_sim_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier234 import extract_mol_elec_sim_deck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lsys_packrat_tracker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier234 import extract_lsys_packrat_tracker_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kde_konsole_kate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier235 import extract_kde_konsole_kate_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dotnet_wpr_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier235 import extract_dotnet_wpr_config_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sublime_sbnf_b4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier235 import extract_sublime_sbnf_b4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cito_coreimage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier235 import extract_cito_coreimage_skeleton as _fn

    return _fn(source, path, band=band)


def extract_linter_ignore_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier235 import extract_linter_ignore_policy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_proof_proj_elpi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier236 import extract_proof_proj_elpi_skeleton as _fn

    return _fn(source, path, band=band)


def extract_fp_repl_fmt_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier236 import extract_fp_repl_fmt_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_prolog_dialect_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier236 import extract_prolog_dialect_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tool_ignore_shell_policy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier236 import extract_tool_ignore_shell_policy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nek_cfd_dft_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier236 import extract_nek_cfd_dft_deck_skeleton as _fn

    return _fn(source, path, band=band)


def extract_graph_semantic_db_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier237 import extract_graph_semantic_db_skeleton as _fn

    return _fn(source, path, band=band)


def extract_privacy_edge_proxy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier237 import extract_privacy_edge_proxy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ci_merge_quality_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier237 import extract_ci_merge_quality_skeleton as _fn

    return _fn(source, path, band=band)


def extract_astro_sci_plot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier237 import extract_astro_sci_plot_skeleton as _fn

    return _fn(source, path, band=band)


def extract_tiling_wm_proto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier237 import extract_tiling_wm_proto_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zephyr_arm_scatter_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier238 import extract_zephyr_arm_scatter_skeleton as _fn

    return _fn(source, path, band=band)


def extract_shell_editor_login_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier238 import extract_shell_editor_login_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hpc_modulefile_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier238 import extract_hpc_modulefile_pkg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_please_podman_pure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier238 import extract_please_podman_pure_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pdl_muse_scroll_tex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier238 import extract_pdl_muse_scroll_tex_skeleton as _fn

    return _fn(source, path, band=band)


def extract_slam_pose_graph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier239 import extract_slam_pose_graph_skeleton as _fn

    return _fn(source, path, band=band)


def extract_kaldi_thrax_darknet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier239 import extract_kaldi_thrax_darknet_skeleton as _fn

    return _fn(source, path, band=band)


def extract_infra_audit_openocd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier239 import extract_infra_audit_openocd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_compiler_ir_lambda_essl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier239 import extract_compiler_ir_lambda_essl_skeleton as _fn

    return _fn(source, path, band=band)


def extract_zenscript_xbase_qef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier239 import extract_zenscript_xbase_qef_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pedagogical_isa_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier240 import extract_pedagogical_isa_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_funge_subleq_int_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier240 import extract_funge_subleq_int_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ccda_eastadl_mxsd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier240 import extract_ccda_eastadl_mxsd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_dagman_task_runner_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier240 import extract_dagman_task_runner_skeleton as _fn

    return _fn(source, path, band=band)


def extract_carto_ysld_proj4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier240 import extract_carto_ysld_proj4_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bio_phred_sequin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier241 import extract_bio_phred_sequin_skeleton as _fn

    return _fn(source, path, band=band)


def extract_supply_chain_swid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier241 import extract_supply_chain_swid_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemd_repart_rpc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier241 import extract_systemd_repart_rpc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_hls_dahlia_kicadfp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier241 import extract_hls_dahlia_kicadfp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_scene_ascii_art_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier241 import extract_scene_ascii_art_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vql_forensics_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier242 import extract_vql_forensics_query_skeleton as _fn

    return _fn(source, path, band=band)


def extract_idtech_decl_adventure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier242 import extract_idtech_decl_adventure_skeleton as _fn

    return _fn(source, path, band=band)


def extract_jbeam_sim_flight_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier242 import extract_jbeam_sim_flight_skeleton as _fn

    return _fn(source, path, band=band)


def extract_craft_knit_pattern_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier242 import extract_craft_knit_pattern_skeleton as _fn

    return _fn(source, path, band=band)


def extract_puzzle_board_notation_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier242 import extract_puzzle_board_notation_skeleton as _fn

    return _fn(source, path, band=band)


def extract_alan_if_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier243 import extract_alan_if_skeleton as _fn

    return _fn(source, path, band=band)


def extract_marc_uslm_legal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier243 import extract_marc_uslm_legal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mmana_oslo_optics_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier243 import extract_mmana_oslo_optics_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ptp_dbus_appliance_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier243 import extract_ptp_dbus_appliance_skeleton as _fn

    return _fn(source, path, band=band)


def extract_workspace_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier243 import extract_workspace_linter_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_canvas_wiki_archive_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier244 import extract_canvas_wiki_archive_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cc65_linker_retro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier244 import extract_cc65_linker_retro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_geojsonl_spatial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier244 import extract_geojsonl_spatial_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cdisc_odm_proto2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier244 import extract_cdisc_odm_proto2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_esac_chord_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier244 import extract_esac_chord_music_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cubit_aprepro_smarts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier245 import extract_cubit_aprepro_smarts_skeleton as _fn

    return _fn(source, path, band=band)


def extract_opensim_charmm_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier245 import extract_opensim_charmm_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_monorepo_workspace_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier245 import extract_monorepo_workspace_cfg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lammps_dump_dosage_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier245 import extract_lammps_dump_dosage_skeleton as _fn

    return _fn(source, path, band=band)


def extract_legacy_task_brew_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier245 import extract_legacy_task_brew_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_denizen_mythic_wtf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier246 import extract_denizen_mythic_wtf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_step_ap_cadquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier246 import extract_step_ap_cadquery_skeleton as _fn

    return _fn(source, path, band=band)


def extract_spice_lsk_bsx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier246 import extract_spice_lsk_bsx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xrechnung_hl7v2_mt942_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier246 import extract_xrechnung_hl7v2_mt942_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mitre_capec_tuf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier246 import extract_mitre_capec_tuf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nuke_vfx_nle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier247 import extract_nuke_vfx_nle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ensight_pvti_vtkjs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier247 import extract_ensight_pvti_vtkjs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_textx_parser_comb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier247 import extract_textx_parser_comb_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xcix_xcassets_snap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier247 import extract_xcix_xcassets_snap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_neuron_hoc_neuroml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier247 import extract_neuron_hoc_neuroml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nmodl_wfdb_biosignal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier248 import extract_nmodl_wfdb_biosignal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sil_flextext_lift_sfm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier248 import extract_sil_flextext_lift_sfm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_flight_aero_sim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier248 import extract_flight_aero_sim_skeleton as _fn

    return _fn(source, path, band=band)


def extract_seismo_climate_model_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier248 import extract_seismo_climate_model_skeleton as _fn

    return _fn(source, path, band=band)


def extract_optics_openrpc_hol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier248 import extract_optics_openrpc_hol_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sygus_smtlib_xcsp3_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier249 import extract_sygus_smtlib_xcsp3_skeleton as _fn

    return _fn(source, path, band=band)


def extract_systemrdl_cheby_xnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier249 import extract_systemrdl_cheby_xnf_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nuclear_phits_apbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier249 import extract_nuclear_phits_apbs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bioc_pubtator_clinical_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier249 import extract_bioc_pubtator_clinical_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnss_bia_irr_maec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier249 import extract_gnss_bia_irr_maec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_qps_osol_gretl_opt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier250 import extract_qps_osol_gretl_opt_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ms2_qtaim_vasp_chg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier250 import extract_ms2_qtaim_vasp_chg_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gib_sudoku_puzzle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier250 import extract_gib_sudoku_puzzle_skeleton as _fn

    return _fn(source, path, band=band)


def extract_xer_dwarf_din_cnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier250 import extract_xer_dwarf_din_cnc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_show_knx_esf_gen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier250 import extract_show_knx_esf_gen_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pulsar_tim_toa_eph_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier251 import extract_pulsar_tim_toa_eph_skeleton as _fn

    return _fn(source, path, band=band)


def extract_reservoir_grdecl_hydro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier251 import extract_reservoir_grdecl_hydro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pcsx2_pnach_watch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier251 import extract_pcsx2_pnach_watch_skeleton as _fn

    return _fn(source, path, band=band)


def extract_visualsfm_nvm_colmap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier251 import extract_visualsfm_nvm_colmap_skeleton as _fn

    return _fn(source, path, band=band)


def extract_stardict_ifo_awp_met_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier251 import extract_stardict_ifo_awp_met_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nqp_raku_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier252 import extract_nqp_raku_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_energyplus_hbjson_wea_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier252 import extract_energyplus_hbjson_wea_skeleton as _fn

    return _fn(source, path, band=band)


def extract_seismo_isf_gse2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier252 import extract_seismo_isf_gse2_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nastran_vlg_nvvm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier252 import extract_nastran_vlg_nvvm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cartocss_pica_accurip_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier252 import extract_cartocss_pica_accurip_skeleton as _fn

    return _fn(source, path, band=band)


def extract_wai_wasi_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier253 import extract_wai_wasi_spec_skeleton as _fn

    return _fn(source, path, band=band)


def extract_perl_typemap_darcs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier253 import extract_perl_typemap_darcs_skeleton as _fn

    return _fn(source, path, band=band)


def extract_picard_interval_fai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier253 import extract_picard_interval_fai_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nrrd_nhdr_hecras_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier253 import extract_nrrd_nhdr_hecras_skeleton as _fn

    return _fn(source, path, band=band)


def extract_swift_mt103_eleventy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier253 import extract_swift_mt103_eleventy_skeleton as _fn

    return _fn(source, path, band=band)


def extract_beam_caramel_hamler_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier254 import extract_beam_caramel_hamler_skeleton as _fn

    return _fn(source, path, band=band)


def extract_blastxml_bnx_pdbml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier254 import extract_blastxml_bnx_pdbml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_pvtr_crx_mdl_sd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier254 import extract_pvtr_crx_mdl_sd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_polyglot_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier254 import extract_polyglot_linter_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_forth83_parrot_projectile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier254 import extract_forth83_parrot_projectile_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cityjson_railml_3d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier255 import extract_cityjson_railml_3d_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gaussian_gjc_cjson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier255 import extract_gaussian_gjc_cjson_skeleton as _fn

    return _fn(source, path, band=band)


def extract_genpept_mzidentml_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier255 import extract_genpept_mzidentml_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_praat_penman_pfsx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier255 import extract_praat_penman_pfsx_skeleton as _fn

    return _fn(source, path, band=band)


def extract_veripb_uppaal_zshenv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier255 import extract_veripb_uppaal_zshenv_skeleton as _fn

    return _fn(source, path, band=band)


def extract_lustre_sync_dataflow_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier256 import extract_lustre_sync_dataflow_skeleton as _fn

    return _fn(source, path, band=band)


def extract_interlis_sosi_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier256 import extract_interlis_sosi_geo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_speech_rttm_align_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier256 import extract_speech_rttm_align_skeleton as _fn

    return _fn(source, path, band=band)


def extract_apertium_umr_ling_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier256 import extract_apertium_umr_ling_skeleton as _fn

    return _fn(source, path, band=band)


def extract_bmethod_hsail_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier256 import extract_bmethod_hsail_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nmr_cyana_bruker_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier257 import extract_nmr_cyana_bruker_skeleton as _fn

    return _fn(source, path, band=band)


def extract_witsml_gslib_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier257 import extract_witsml_gslib_geo_skeleton as _fn

    return _fn(source, path, band=band)


def extract_mpc_ades_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier257 import extract_mpc_ades_astro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gnss_cdo_xrd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier257 import extract_gnss_cdo_xrd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cli_sci_tool_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier257 import extract_cli_sci_tool_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_impute_beagle_geno_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier258 import extract_impute_beagle_geno_skeleton as _fn

    return _fn(source, path, band=band)


def extract_sally_mcmt_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier258 import extract_sally_mcmt_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_conll12_ccg_nlp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier258 import extract_conll12_ccg_nlp_skeleton as _fn

    return _fn(source, path, band=band)


def extract_debian_renv_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier258 import extract_debian_renv_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_metricsql_vax_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier258 import extract_metricsql_vax_asm_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ccls_ctags_dev_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier259 import extract_ccls_ctags_dev_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_gbf_emblxml_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier259 import extract_gbf_emblxml_bio_skeleton as _fn

    return _fn(source, path, band=band)


def extract_nek5000_pvtm_cfd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier259 import extract_nek5000_pvtm_cfd_skeleton as _fn

    return _fn(source, path, band=band)


def extract_citifile_bap_rf_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier259 import extract_citifile_bap_rf_ir_skeleton as _fn

    return _fn(source, path, band=band)


def extract_vowpal_conll_ml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier259 import extract_vowpal_conll_ml_skeleton as _fn

    return _fn(source, path, band=band)


def extract_freesurfer_afni_neuro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier260 import extract_freesurfer_afni_neuro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_aas_mrt_xspec_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier260 import extract_aas_mrt_xspec_astro_skeleton as _fn

    return _fn(source, path, band=band)


def extract_ignore_ver_pin_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier260 import extract_ignore_ver_pin_rc_skeleton as _fn

    return _fn(source, path, band=band)


def extract_metagenomics_tax_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier260 import extract_metagenomics_tax_formal_skeleton as _fn

    return _fn(source, path, band=band)


def extract_cscope_rubocop_dev_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_tier260 import extract_cscope_rubocop_dev_skeleton as _fn

    return _fn(source, path, band=band)


def extract_whitepaper_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    from prism.lang_whitepaper import extract_whitepaper_skeleton as _fn

    return _fn(source, path, band=band)


def extract_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Entries of a supported source or Markdown file, by its suffix; other files have none."""
    if source.startswith("\ufeff"):
        source = source.lstrip("\ufeff")
    suf = Path(path).suffix.lower()
    if suf == ".py":
        return extract_python_skeleton(source, path, band=band)
    if suf in (".md", ".markdown"):
        return extract_markdown_skeleton(source, path, band=band)
    if suf in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        return extract_ts_skeleton(source, path, band=band)
    if suf == ".rs":
        return extract_rust_skeleton(source, path, band=band)
    if suf == ".sql":
        return extract_sql_skeleton(source, path, band=band)
    if suf in _CPP_SUFFIXES:
        return extract_cpp_skeleton(source, path, band=band)
    if suf == ".go":
        return extract_go_skeleton(source, path, band=band)
    if suf == ".zig":
        return extract_zig_skeleton(source, path, band=band)
    if suf == ".java":
        return extract_java_skeleton(source, path, band=band)
    if suf == ".cs":
        return extract_csharp_skeleton(source, path, band=band)
    if suf in (".kt", ".kts"):
        return extract_kotlin_skeleton(source, path, band=band)
    if suf == ".swift":
        return extract_swift_skeleton(source, path, band=band)
    if path.lower().endswith(".blade.php"):
        return extract_gotmpl_sass_skeleton(source, path, band=band)
    if suf == ".php":
        return extract_php_skeleton(source, path, band=band)
    if suf in _RUBY_SUFFIXES:
        return extract_ruby_skeleton(source, path, band=band)
    if suf in _SHELL_SUFFIXES:
        return extract_shell_skeleton(source, path, band=band)
    if suf in _FORTRAN_SUFFIXES:
        return extract_fortran_skeleton(source, path, band=band)
    if suf == ".m":
        return extract_matlab_skeleton(source, path, band=band)
    if suf in _PERL_SUFFIXES:
        return extract_perl_skeleton(source, path, band=band)
    if suf in (".scala", ".sc"):
        return extract_scala_skeleton(source, path, band=band)
    if suf == ".dart":
        return extract_dart_skeleton(source, path, band=band)
    if suf == ".lua":
        return extract_lua_skeleton(source, path, band=band)
    if suf in (".ex", ".exs"):
        return extract_elixir_skeleton(source, path, band=band)
    if suf == ".jl":
        return extract_julia_skeleton(source, path, band=band)
    if suf == ".r":
        return extract_r_skeleton(source, path, band=band)
    if suf == ".hs":
        return extract_haskell_skeleton(source, path, band=band)
    if suf in (".ml", ".mli"):
        return extract_ocaml_skeleton(source, path, band=band)
    if suf in (".erl", ".hrl"):
        return extract_erlang_skeleton(source, path, band=band)
    if suf in (".clj", ".cljc", ".cljs"):
        return extract_clojure_skeleton(source, path, band=band)
    if suf == ".sol":
        return extract_solidity_skeleton(source, path, band=band)
    if suf in (".sv", ".svh", ".v"):
        return extract_systemverilog_skeleton(source, path, band=band)
    if suf in (".nim", ".nims"):
        return extract_nim_skeleton(source, path, band=band)
    if suf in (".lisp", ".scm", ".ss", ".el", ".rkt"):
        return extract_lisp_skeleton(source, path, band=band)
    if suf in (".groovy", ".gradle"):
        return extract_groovy_skeleton(source, path, band=band)
    if suf in (".fs", ".fsi"):
        return extract_fsharp_skeleton(source, path, band=band)
    if suf in (".vhd", ".vhdl"):
        return extract_vhdl_skeleton(source, path, band=band)
    if suf == ".cr":
        return extract_crystal_skeleton(source, path, band=band)
    if suf in (".adb", ".ads"):
        return extract_ada_skeleton(source, path, band=band)
    if suf == ".gleam":
        return extract_gleam_skeleton(source, path, band=band)
    if suf == ".d":
        return extract_d_skeleton(source, path, band=band)
    if suf == ".odin":
        return extract_odin_skeleton(source, path, band=band)
    if suf == ".wgsl":
        return extract_wgsl_skeleton(source, path, band=band)
    if suf in (".glsl", ".comp", ".vert", ".frag"):
        return extract_glsl_skeleton(source, path, band=band)
    if suf == ".nix":
        return extract_nix_skeleton(source, path, band=band)
    if suf in (".tf", ".hcl"):
        return extract_hcl_skeleton(source, path, band=band)
    if suf == ".proto":
        return extract_proto_skeleton(source, path, band=band)
    if suf in (".ps1", ".psm1"):
        return extract_powershell_skeleton(source, path, band=band)
    if suf == ".lean":
        return extract_lean_skeleton(source, path, band=band)
    if suf == ".cmake":
        return extract_cmake_skeleton(source, path, band=band)
    if suf in (".graphql", ".gql"):
        return extract_graphql_skeleton(source, path, band=band)
    if suf == ".typ":
        return extract_typst_skeleton(source, path, band=band)
    if suf == ".vy":
        return extract_vyper_skeleton(source, path, band=band)
    if suf == ".move":
        return extract_move_skeleton(source, path, band=band)
    if suf == ".cairo":
        return extract_cairo_skeleton(source, path, band=band)
    if suf == ".awk":
        return extract_awk_skeleton(source, path, band=band)
    if suf == ".tcl":
        return extract_tcl_skeleton(source, path, band=band)
    if suf == ".mk" or Path(path).name in ("Makefile", "GNUmakefile", "makefile"):
        return extract_makefile_skeleton(source, path, band=band)
    if suf in (".svelte", ".vue"):
        return extract_sfc_skeleton(source, path, band=band)
    if suf in (".pas", ".pp"):
        return extract_pascal_skeleton(source, path, band=band)
    if suf in (".css", ".scss"):
        return extract_css_skeleton(source, path, band=band)
    if suf == ".elm":
        return extract_elm_skeleton(source, path, band=band)
    if suf == ".vala":
        return extract_vala_skeleton(source, path, band=band)
    if suf == ".wat":
        return extract_wat_skeleton(source, path, band=band)
    if suf == ".mm":
        return extract_objcpp_skeleton(source, path, band=band)
    if suf == ".rego":
        return extract_rego_skeleton(source, path, band=band)
    if suf == ".cue":
        return extract_cue_skeleton(source, path, band=band)
    if suf == ".fbs":
        return extract_fbs_skeleton(source, path, band=band)
    if suf == ".thrift":
        return extract_thrift_skeleton(source, path, band=band)
    if suf == ".purs":
        return extract_purescript_skeleton(source, path, band=band)
    if suf == ".ll":
        return extract_llvm_ir_skeleton(source, path, band=band)
    if suf == ".capnp":
        return extract_capnp_skeleton(source, path, band=band)
    if suf == ".tla":
        return extract_tla_skeleton(source, path, band=band)
    if suf in (".bzl", ".star"):
        return extract_starlark_skeleton(source, path, band=band)
    if suf in (".jsonnet", ".libsonnet"):
        return extract_jsonnet_skeleton(source, path, band=band)
    if suf == ".idr":
        return extract_idris_skeleton(source, path, band=band)
    if suf == ".agda":
        return extract_agda_skeleton(source, path, band=band)
    if suf == ".dhall":
        return extract_dhall_skeleton(source, path, band=band)
    if suf == ".hx":
        return extract_haxe_skeleton(source, path, band=band)
    if suf in (".s", ".asm"):
        return extract_asm_skeleton(source, path, band=band)
    if suf == ".dfy":
        return extract_dafny_skeleton(source, path, band=band)
    if suf == ".kk":
        return extract_koka_skeleton(source, path, band=band)
    if suf == ".bicep":
        return extract_bicep_skeleton(source, path, band=band)
    if suf == ".dockerfile" or Path(path).name in ("Dockerfile", "Containerfile"):
        return extract_dockerfile_skeleton(source, path, band=band)
    if suf == ".meson" or Path(path).name in ("meson.build", "meson_options.txt"):
        return extract_meson_skeleton(source, path, band=band)
    if suf == ".g4":
        return extract_antlr_skeleton(source, path, band=band)
    if suf == ".scad":
        return extract_scad_skeleton(source, path, band=band)
    if suf == ".just" or Path(path).name in ("justfile", "Justfile"):
        return extract_justfile_skeleton(source, path, band=band)
    if suf == ".mlir":
        return extract_mlir_skeleton(source, path, band=band)
    if suf == ".td":
        return extract_tablegen_skeleton(source, path, band=band)
    if suf in (".y", ".yy", ".l"):
        return extract_yacc_skeleton(source, path, band=band)
    if suf in (".raku", ".rakumod"):
        return extract_raku_skeleton(source, path, band=band)
    if suf in (".cob", ".cbl", ".cpy"):
        return extract_cobol_skeleton(source, path, band=band)
    if suf == ".st":
        return extract_smalltalk_skeleton(source, path, band=band)
    if suf in (".fth", ".4th"):
        return extract_forth_skeleton(source, path, band=band)
    if suf == ".wit":
        return extract_wit_skeleton(source, path, band=band)
    if suf in (".hlsl", ".hlsli"):
        return extract_hlsl_skeleton(source, path, band=band)
    if suf in (".webidl", ".idl"):
        return extract_webidl_skeleton(source, path, band=band)
    if suf == ".pony":
        return extract_pony_skeleton(source, path, band=band)
    if suf in (".pro", ".prolog"):
        return extract_prolog_skeleton(source, path, band=band)
    if suf == ".thy":
        return extract_isabelle_skeleton(source, path, band=band)
    if suf == ".gd":
        return extract_gdscript_skeleton(source, path, band=band)
    if suf == ".qml":
        return extract_qml_skeleton(source, path, band=band)
    if suf in (".res", ".resi"):
        return extract_rescript_skeleton(source, path, band=band)
    if suf in (".fst", ".fsti"):
        return extract_fstar_skeleton(source, path, band=band)
    if suf == ".p4":
        return extract_p4_skeleton(source, path, band=band)
    if suf == ".mojo":
        return extract_mojo_skeleton(source, path, band=band)
    if suf == ".chpl":
        return extract_chapel_skeleton(source, path, band=band)
    if suf == ".mo":
        return extract_modelica_skeleton(source, path, band=band)
    if suf == ".nu":
        return extract_nushell_skeleton(source, path, band=band)
    if suf in (".sml", ".sig"):
        return extract_sml_skeleton(source, path, band=band)
    if suf == ".als":
        return extract_alloy_skeleton(source, path, band=band)
    if suf == ".pml":
        return extract_promela_skeleton(source, path, band=band)
    if suf == ".fish":
        return extract_fish_skeleton(source, path, band=band)
    if suf == ".nut":
        return extract_squirrel_skeleton(source, path, band=band)
    if suf == ".cl":
        return extract_opencl_skeleton(source, path, band=band)
    if suf == ".metal":
        return extract_metal_skeleton(source, path, band=band)
    if suf == ".janet":
        return extract_janet_skeleton(source, path, band=band)
    if suf == ".wren":
        return extract_wren_skeleton(source, path, band=band)
    if suf == ".as":
        return extract_actionscript_skeleton(source, path, band=band)
    if suf == ".factor":
        return extract_factor_skeleton(source, path, band=band)
    if suf in (".wl", ".wls"):
        return extract_wolfram_skeleton(source, path, band=band)
    if suf == ".feature":
        return extract_gherkin_skeleton(source, path, band=band)
    if suf == ".bqn":
        return extract_bqn_skeleton(source, path, band=band)
    if suf in (".red", ".reds"):
        return extract_red_skeleton(source, path, band=band)
    if suf in (".dot", ".gv"):
        return extract_dot_skeleton(source, path, band=band)
    if suf == ".ua":
        return extract_uiua_skeleton(source, path, band=band)
    if suf == ".ijs":
        return extract_j_skeleton(source, path, band=band)
    if suf in (".pike", ".pmod"):
        return extract_pike_skeleton(source, path, band=band)
    if suf == ".e":
        return extract_eiffel_skeleton(source, path, band=band)
    if suf == ".io":
        return extract_io_skeleton(source, path, band=band)
    if suf == ".fnl":
        return extract_fennel_skeleton(source, path, band=band)
    if suf == ".bsv":
        return extract_bluespec_skeleton(source, path, band=band)
    if suf == ".bal":
        return extract_ballerina_skeleton(source, path, band=band)
    if suf == ".qs":
        return extract_qsharp_skeleton(source, path, band=band)
    if suf == ".hy":
        return extract_hy_skeleton(source, path, band=band)
    if suf == ".coffee":
        return extract_coffeescript_skeleton(source, path, band=band)
    if suf == ".moon":
        return extract_moonscript_skeleton(source, path, band=band)
    if suf in (".xq", ".xqy", ".xquery", ".xqm", ".xql"):
        return extract_xquery_skeleton(source, path, band=band)
    if suf in (".dats", ".sats"):
        return extract_ats_skeleton(source, path, band=band)
    if suf == ".ceylon":
        return extract_ceylon_skeleton(source, path, band=band)
    if suf == ".slang":
        return extract_slang_skeleton(source, path, band=band)
    if suf == ".ncl":
        return extract_nickel_skeleton(source, path, band=band)
    if suf == ".smithy":
        return extract_smithy_skeleton(source, path, band=band)
    if suf == ".flix":
        return extract_flix_skeleton(source, path, band=band)
    if suf == ".astro":
        return extract_astro_skeleton(source, path, band=band)
    if suf == ".ls":
        return extract_livescript_skeleton(source, path, band=band)
    if suf == ".gr":
        return extract_grain_skeleton(source, path, band=band)
    if suf in (".gp", ".gnuplot"):
        return extract_gnuplot_skeleton(source, path, band=band)
    if suf in (".rex", ".rexx"):
        return extract_rexx_skeleton(source, path, band=band)
    if suf == ".d2":
        return extract_d2_skeleton(source, path, band=band)
    if suf in (".puml", ".plantuml"):
        return extract_plantuml_skeleton(source, path, band=band)
    if suf in (".shader", ".cginc", ".compute"):
        return extract_shaderlab_skeleton(source, path, band=band)
    if suf in (".lgt", ".logtalk"):
        return extract_logtalk_skeleton(source, path, band=band)
    if suf in (".icl", ".dcl"):
        return extract_clean_skeleton(source, path, band=band)
    if suf == ".imba":
        return extract_imba_skeleton(source, path, band=band)
    if suf == ".ahk":
        return extract_ahk_skeleton(source, path, band=band)
    if suf == ".clar":
        return extract_clarity_skeleton(source, path, band=band)
    if suf == ".abap":
        return extract_abap_skeleton(source, path, band=band)
    if suf == ".ptx":
        return extract_ptx_skeleton(source, path, band=band)
    if suf in (".xsl", ".xslt"):
        return extract_xslt_skeleton(source, path, band=band)
    if suf == ".less":
        return extract_less_skeleton(source, path, band=band)
    if suf == ".pde":
        return extract_processing_skeleton(source, path, band=band)
    if suf == ".gml":
        return extract_gml_skeleton(source, path, band=band)
    if suf == ".ink":
        return extract_ink_skeleton(source, path, band=band)
    if suf == ".tact":
        return extract_tact_skeleton(source, path, band=band)
    if suf in (".bb", ".bbclass"):
        return extract_bitbake_skeleton(source, path, band=band)
    if suf in (".asn", ".asn1"):
        return extract_asn1_skeleton(source, path, band=band)
    if suf == ".styl":
        return extract_stylus_skeleton(source, path, band=band)
    if suf in (".pug", ".jade"):
        return extract_pug_skeleton(source, path, band=band)
    if suf in (".twig", ".njk"):
        return extract_twig_skeleton(source, path, band=band)
    if suf == ".qasm":
        return extract_openqasm_skeleton(source, path, band=band)
    if suf == ".dl":
        return extract_datalog_skeleton(source, path, band=band)
    if suf in (".mzn", ".dzn"):
        return extract_minizinc_skeleton(source, path, band=band)
    if suf == ".osl":
        return extract_osl_skeleton(source, path, band=band)
    if suf in (".ld", ".lds"):
        return extract_ldscript_skeleton(source, path, band=band)
    if suf in (".hbs", ".mustache"):
        return extract_handlebars_skeleton(source, path, band=band)
    if suf == ".haml":
        return extract_haml_skeleton(source, path, band=band)
    if suf == ".liquid":
        return extract_liquid_skeleton(source, path, band=band)
    if suf == ".ejs":
        return extract_ejs_skeleton(source, path, band=band)
    if suf in (".j2", ".jinja", ".jinja2"):
        return extract_jinja_skeleton(source, path, band=band)
    if suf == ".erb":
        return extract_erb_skeleton(source, path, band=band)
    if suf == ".spec":
        return extract_rpmspec_skeleton(source, path, band=band)
    if suf == ".kdl":
        return extract_kdl_skeleton(source, path, band=band)
    if suf == ".mlw":
        return extract_why3_skeleton(source, path, band=band)
    if suf == ".mmd":
        return extract_mermaid_skeleton(source, path, band=band)
    if suf == ".spvasm":
        return extract_spvasm_skeleton(source, path, band=band)
    if suf == ".vpr":
        return extract_viper_skeleton(source, path, band=band)
    if suf in (".ob2", ".obn"):
        return extract_oberon_skeleton(source, path, band=band)
    if suf == ".dylan":
        return extract_dylan_skeleton(source, path, band=band)
    if suf == ".lobster":
        return extract_lobster_skeleton(source, path, band=band)
    if suf in (".pyx", ".pxd", ".pxi"):
        return extract_cython_skeleton(source, path, band=band)
    if suf == ".circom":
        return extract_circom_skeleton(source, path, band=band)
    if suf == ".stan":
        return extract_stan_skeleton(source, path, band=band)
    if suf == ".dsp":
        return extract_faust_skeleton(source, path, band=band)
    if suf == ".yang":
        return extract_yang_skeleton(source, path, band=band)
    if suf == ".nr":
        return extract_noir_skeleton(source, path, band=band)
    if suf == ".scd":
        return extract_supercollider_skeleton(source, path, band=band)
    if suf == ".gdshader":
        return extract_gdshader_skeleton(source, path, band=band)
    if suf in (".nsi", ".nsh"):
        return extract_nsis_skeleton(source, path, band=band)
    if suf == ".jq":
        return extract_jq_skeleton(source, path, band=band)
    if suf in (".m4", ".ac"):
        return extract_m4_skeleton(source, path, band=band)
    if suf in (".peg", ".pegjs", ".peggy"):
        return extract_peg_skeleton(source, path, band=band)
    if suf == ".avdl":
        return extract_avdl_skeleton(source, path, band=band)
    if suf == ".cddl":
        return extract_cddl_skeleton(source, path, band=band)
    if suf == ".iss":
        return extract_inno_skeleton(source, path, band=band)
    if suf == ".rst":
        return extract_rst_skeleton(source, path, band=band)
    if suf in (".adoc", ".asciidoc"):
        return extract_asciidoc_skeleton(source, path, band=band)
    if suf in (".bat", ".cmd"):
        return extract_batch_skeleton(source, path, band=band)
    if suf == ".yul":
        return extract_yul_skeleton(source, path, band=band)
    if suf == ".smt2":
        return extract_smt2_skeleton(source, path, band=band)
    if suf == ".org":
        return extract_org_skeleton(source, path, band=band)
    if suf == ".sw":
        return extract_sway_skeleton(source, path, band=band)
    if suf in (".usf", ".ush"):
        return extract_usf_skeleton(source, path, band=band)
    if suf in (".sdc", ".xdc"):
        return extract_sdc_skeleton(source, path, band=band)
    if suf == ".ron":
        return extract_ron_skeleton(source, path, band=band)
    if suf == ".vbs":
        return extract_vbscript_skeleton(source, path, band=band)
    if suf == ".au3":
        return extract_autoit_skeleton(source, path, band=band)
    if suf == ".leo":
        return extract_leo_skeleton(source, path, band=band)
    if suf == ".huff":
        return extract_huff_skeleton(source, path, band=band)
    if suf in (".ebnf", ".abnf"):
        return extract_ebnf_skeleton(source, path, band=band)
    if suf in (".re", ".rei"):
        return extract_reasonml_skeleton(source, path, band=band)
    if suf in (".gcode", ".ngc"):
        return extract_gcode_skeleton(source, path, band=band)
    if suf == ".sed":
        return extract_sed_skeleton(source, path, band=band)
    if suf == ".texi":
        return extract_texinfo_skeleton(source, path, band=band)
    if suf == ".bc":
        return extract_bc_skeleton(source, path, band=band)
    if suf == ".ispc":
        return extract_ispc_skeleton(source, path, band=band)
    if suf == ".fut":
        return extract_futhark_skeleton(source, path, band=band)
    if suf == ".vcl":
        return extract_vcl_skeleton(source, path, band=band)
    if suf in (".gn", ".gni"):
        return extract_gn_skeleton(source, path, band=band)
    if suf == ".bpl":
        return extract_boogie_skeleton(source, path, band=band)
    if suf == ".cdc":
        return extract_cadence_skeleton(source, path, band=band)
    if suf == ".rpy":
        return extract_renpy_skeleton(source, path, band=band)
    if suf == ".pddl":
        return extract_pddl_skeleton(source, path, band=band)
    if suf == ".bt":
        return extract_bpftrace_skeleton(source, path, band=band)
    if suf == ".sail":
        return extract_sail_skeleton(source, path, band=band)
    if suf == ".applescript":
        return extract_applescript_skeleton(source, path, band=band)
    if suf == ".fir":
        return extract_firrtl_skeleton(source, path, band=band)
    if suf == ".smv":
        return extract_nusmv_skeleton(source, path, band=band)
    if suf in (".stap", ".stp"):
        return extract_systemtap_skeleton(source, path, band=band)
    if suf == ".lp":
        return extract_clingo_skeleton(source, path, band=band)
    if suf == ".sas":
        return extract_sas_skeleton(source, path, band=band)
    if suf == ".ado":
        return extract_stata_skeleton(source, path, band=band)
    if suf == ".ps":
        return extract_postscript_skeleton(source, path, band=band)
    if suf == ".ninja":
        return extract_ninja_skeleton(source, path, band=band)
    if suf == ".pov":
        return extract_povray_skeleton(source, path, band=band)
    if suf in (".sp", ".cir"):
        return extract_spice_skeleton(source, path, band=band)
    if suf == ".te":
        return extract_selinux_te_skeleton(source, path, band=band)
    if suf == ".asl":
        return extract_asl_skeleton(source, path, band=band)
    if suf == ".cf":
        return extract_cfengine_skeleton(source, path, band=band)
    if suf in (".man", ".roff"):
        return extract_roff_skeleton(source, path, band=band)
    if suf == ".sls":
        return extract_salt_sls_skeleton(source, path, band=band)
    if suf in (".kicad_sch", ".kicad_pcb"):
        return extract_kicad_skeleton(source, path, band=band)
    if suf == ".xcconfig":
        return extract_xcconfig_skeleton(source, path, band=band)
    if suf == ".zon":
        return extract_zon_skeleton(source, path, band=band)
    if suf in (".mch", ".ref", ".imp"):
        return extract_bmethod_skeleton(source, path, band=band)
    if suf in (".rq", ".sparql"):
        return extract_sparql_skeleton(source, path, band=band)
    if suf == ".ttl":
        return extract_turtle_skeleton(source, path, band=band)
    if suf in (".cypher", ".cql"):
        return extract_cypher_skeleton(source, path, band=band)
    if suf == ".prql":
        return extract_prql_skeleton(source, path, band=band)
    if suf in (".service", ".timer", ".socket"):
        return extract_systemd_skeleton(source, path, band=band)
    if suf == ".vim":
        return extract_vimscript_skeleton(source, path, band=band)
    if suf == ".prisma":
        return extract_prisma_skeleton(source, path, band=band)
    if suf == ".pkl":
        return extract_pkl_skeleton(source, path, band=band)
    if suf == ".am":
        return extract_automake_skeleton(source, path, band=band)
    if suf == ".usda":
        return extract_usda_skeleton(source, path, band=band)
    if suf in (".po", ".pot"):
        return extract_gettext_po_skeleton(source, path, band=band)
    if suf == ".ftl":
        return extract_fluent_ftl_skeleton(source, path, band=band)
    if suf in (".ini", ".cfg"):
        return extract_ini_cfg_skeleton(source, path, band=band)
    if suf in (".plist", ".pbxproj"):
        return extract_plist_pbxproj_skeleton(source, path, band=band)
    if suf == ".nginx":
        return extract_nginx_skeleton(source, path, band=band)
    if suf == ".desktop":
        return extract_desktop_entry_skeleton(source, path, band=band)
    if suf == ".reg":
        return extract_winreg_skeleton(source, path, band=band)
    if suf == ".bazel":
        return extract_bazel_skeleton(source, path, band=band)
    if suf == ".hxml":
        return extract_hxml_skeleton(source, path, band=band)
    if suf in (".csproj", ".props", ".targets"):
        return extract_msbuild_skeleton(source, path, band=band)
    if suf == ".svg":
        return extract_svg_skeleton(source, path, band=band)
    if suf in (".patch", ".diff"):
        return extract_diff_patch_skeleton(source, path, band=band)
    if suf == ".sln":
        return extract_vs_sln_skeleton(source, path, band=band)
    if suf in (".csh", ".tcsh", ".ksh"):
        return extract_csh_ksh_skeleton(source, path, band=band)
    if suf in (".pri", ".qmake"):
        return extract_qmake_skeleton(source, path, band=band)
    if suf == ".podspec":
        return extract_podspec_skeleton(source, path, band=band)
    if suf in (".vtt", ".srt"):
        return extract_subtitles_skeleton(source, path, band=band)
    if suf == ".pod":
        return extract_perl_pod_skeleton(source, path, band=band)
    if suf in (".sty", ".cls"):
        return extract_latex_pkg_skeleton(source, path, band=band)
    if suf in (".tptp", ".ax"):
        return extract_tptp_skeleton(source, path, band=band)
    if suf in (".lef", ".def", ".sdf"):
        return extract_lef_def_sdf_skeleton(source, path, band=band)
    if suf in (".haproxy", ".caddy"):
        return extract_haproxy_caddy_skeleton(source, path, band=band)
    if suf in (".razor", ".cshtml"):
        return extract_razor_skeleton(source, path, band=band)
    if suf == ".xliff":
        return extract_xliff_skeleton(source, path, band=band)
    if suf == ".avsc":
        return extract_avsc_skeleton(source, path, band=band)
    if suf in (".owl", ".rdf"):
        return extract_owl_rdf_skeleton(source, path, band=band)
    if suf == ".n3":
        return extract_n3_skeleton(source, path, band=band)
    if suf == ".ass":
        return extract_ass_subtitle_skeleton(source, path, band=band)
    if suf == ".tmux":
        return extract_tmux_skeleton(source, path, band=band)
    if suf == ".nuspec":
        return extract_nuspec_skeleton(source, path, band=band)
    if suf == ".tfvars":
        return extract_tfvars_skeleton(source, path, band=band)
    if suf == ".strings":
        return extract_apple_strings_skeleton(source, path, band=band)
    if suf in (".vcxproj", ".fsproj", ".vbproj"):
        return extract_vs_proj_skeleton(source, path, band=band)
    if suf == ".iuml":
        return extract_plantuml_iuml_skeleton(source, path, band=band)
    if suf in (".yacc", ".lex", ".bnf"):
        return extract_yacc_bnf_skeleton(source, path, band=band)
    if suf in (".vm", ".vtl"):
        return extract_velocity_skeleton(source, path, band=band)
    if suf == ".lib":
        return extract_liberty_skeleton(source, path, band=band)
    if suf == ".upf":
        return extract_upf_skeleton(source, path, band=band)
    if suf in (".dtx", ".ins"):
        return extract_docstrip_skeleton(source, path, band=band)
    if suf == ".jsp":
        return extract_jsp_skeleton(source, path, band=band)
    if suf in (".xaml", ".axaml"):
        return extract_xaml_skeleton(source, path, band=band)
    if suf in (".textproto", ".prototxt"):
        return extract_textproto_skeleton(source, path, band=band)
    if suf == ".rl":
        return extract_ragel_skeleton(source, path, band=band)
    if suf == ".fea":
        return extract_opentype_fea_skeleton(source, path, band=band)
    if suf in (".vb", ".bas"):
        return extract_vbnet_skeleton(source, path, band=band)
    if suf in (".q", ".k"):
        return extract_q_kdb_skeleton(source, path, band=band)
    if suf in (".apl", ".dyalog"):
        return extract_apl_skeleton(source, path, band=band)
    if suf == ".jcl":
        return extract_jcl_skeleton(source, path, band=band)
    if suf in (".rpgle", ".rpg"):
        return extract_rpgle_skeleton(source, path, band=band)
    if suf == ".qss":
        return extract_qss_skeleton(source, path, band=band)
    if suf in (".conf", ".htaccess") or Path(path).name == ".htaccess":
        return extract_server_conf_skeleton(source, path, band=band)
    if suf == ".editorconfig" or Path(path).name == ".editorconfig":
        return extract_editorconfig_skeleton(source, path, band=band)
    if suf == ".resx":
        return extract_resx_skeleton(source, path, band=band)
    if suf in (".xib", ".storyboard"):
        return extract_apple_ib_skeleton(source, path, band=band)
    if suf in (".ucf", ".qsf", ".lpf"):
        return extract_fpga_constraints_skeleton(source, path, band=band)
    if suf in (".aspx", ".asp"):
        return extract_aspx_skeleton(source, path, band=band)
    if suf == ".gsp":
        return extract_gsp_skeleton(source, path, band=band)
    if suf == ".slim":
        return extract_slim_skeleton(source, path, band=band)
    if suf == ".inf":
        return extract_win_inf_skeleton(source, path, band=band)
    if suf in (".sfd", ".bdf"):
        return extract_sfd_bdf_skeleton(source, path, band=band)
    if suf in (".kicad_mod", ".kicad_sym"):
        return extract_kicad_lib_skeleton(source, path, band=band)
    if suf in (".gbr", ".drl"):
        return extract_gerber_skeleton(source, path, band=band)
    if suf == ".vcd":
        return extract_vcd_skeleton(source, path, band=band)
    if suf == ".arb":
        return extract_arb_skeleton(source, path, band=band)
    if suf in (".prg", ".ch"):
        return extract_xbase_skeleton(source, path, band=band)
    if suf == ".properties":
        return extract_properties_skeleton(source, path, band=band)
    if suf == ".bp":
        return extract_soong_bp_skeleton(source, path, band=band)
    if suf == ".ebuild" or Path(path).name == "PKGBUILD":
        return extract_ebuild_pkgbuild_skeleton(source, path, band=band)
    if suf in (".obj", ".mtl"):
        return extract_wavefront_obj_skeleton(source, path, band=band)
    if suf == ".nasm":
        return extract_nasm_skeleton(source, path, band=band)
    if suf in (".gitignore", ".gitattributes", ".dockerignore") or Path(path).name.lower() in (".gitignore", ".gitattributes", ".dockerignore"):
        return extract_git_rules_skeleton(source, path, band=band)
    if suf in (".vba", ".frm", ".ctl"):
        return extract_vba_form_skeleton(source, path, band=band)
    if suf in (".dae", ".wrl", ".x3d"):
        return extract_scene3d_skeleton(source, path, band=band)
    if suf in (".ics", ".vcf", ".ldif"):
        return extract_rfc_pim_ldif_skeleton(source, path, band=band)
    if suf == ".psd1":
        return extract_psd1_skeleton(source, path, band=band)
    if suf in (".xlf", ".tmx"):
        return extract_xlf_tmx_skeleton(source, path, band=band)
    if suf in (".latte", ".rhtml"):
        return extract_latte_rhtml_skeleton(source, path, band=band)
    if suf in (".ply", ".stl"):
        return extract_ply_stl_skeleton(source, path, band=band)
    if suf in (".m3u", ".m3u8", ".pls"):
        return extract_m3u_pls_skeleton(source, path, band=band)
    if suf == ".cnf":
        return extract_cnf_skeleton(source, path, band=band)
    if suf in (".xsd", ".dtd", ".rng"):
        return extract_xsd_dtd_skeleton(source, path, band=band)
    if suf == ".mib":
        return extract_snmp_mib_skeleton(source, path, band=band)
    if suf == ".cedar":
        return extract_cedar_skeleton(source, path, band=band)
    if suf in (".wxs", ".wxi"):
        return extract_wix_skeleton(source, path, band=band)
    if suf == ".nomad":
        return extract_nomad_skeleton(source, path, band=band)
    if suf in (".fx", ".cg"):
        return extract_fx_shader_skeleton(source, path, band=band)
    if suf in (".wsdl", ".wadl"):
        return extract_wsdl_wadl_skeleton(source, path, band=band)
    if suf in (".gdb", ".lldb"):
        return extract_gdb_lldb_skeleton(source, path, band=band)
    if suf == ".ohm":
        return extract_ohm_grammar_skeleton(source, path, band=band)
    if suf in (".raml", ".apib"):
        return extract_raml_apib_skeleton(source, path, band=band)
    if suf in (".pom", ".ivy", ".ant"):
        return extract_maven_pom_skeleton(source, path, band=band)
    if suf in (".g", ".g3", ".lemon"):
        return extract_antlr_lemon_skeleton(source, path, band=band)
    if suf in (".mediawiki", ".wiki", ".textile"):
        return extract_wiki_markup_skeleton(source, path, band=band)
    if suf in (".clang-format", ".clang-tidy", ".flake8", ".pylintrc") or Path(path).name.lower() in (".clang-format", ".clang-tidy", ".flake8", ".pylintrc"):
        return extract_linter_rc_skeleton(source, path, band=band)
    if suf in (".vh", ".do"):
        return extract_verilog_hdr_do_skeleton(source, path, band=band)
    if suf == ".dsc":
        return extract_debian_dsc_skeleton(source, path, band=band)
    if Path(path).name.lower() in ("gemfile", "rakefile", "vagrantfile", "brewfile", "fastfile", "procfile"):
        return extract_ruby_devops_dsl_skeleton(source, path, band=band)
    if suf == ".sbt":
        return extract_sbt_skeleton(source, path, band=band)
    if suf in (".nc", ".tap"):
        return extract_cnc_nc_skeleton(source, path, band=band)
    if suf in (".npmrc", ".yarnrc", ".mailmap") or Path(path).name.lower() in (".npmrc", ".yarnrc", ".mailmap"):
        return extract_npmrc_mailmap_skeleton(source, path, band=band)
    if suf in (".mojom", ".fidl", ".aidl"):
        return extract_ipc_idl_skeleton(source, path, band=band)
    if suf in (".modulemap", ".apinotes"):
        return extract_modulemap_skeleton(source, path, band=band)
    if suf in (".jj", ".jjt", ".jflex", ".cup"):
        return extract_javacc_jflex_skeleton(source, path, band=band)
    if suf in (".gyp", ".gypi", ".qbs"):
        return extract_gyp_qbs_skeleton(source, path, band=band)
    if suf in (".edn", ".hocon", ".neon"):
        return extract_edn_hocon_skeleton(source, path, band=band)
    if suf == ".mak":
        return extract_mak_skeleton(source, path, band=band)
    if suf in (".entitlements", ".xcent"):
        return extract_entitlements_skeleton(source, path, band=band)
    if suf == ".wast":
        return extract_wast_skeleton(source, path, band=band)
    if suf in (".midl", ".odl"):
        return extract_midl_odl_skeleton(source, path, band=band)
    if suf in (".eslintrc", ".prettierrc", ".babelrc", ".coveragerc") or Path(path).name.lower() in (".eslintrc", ".prettierrc", ".babelrc", ".coveragerc"):
        return extract_devrc_skeleton(source, path, band=band)
    if suf in (".sch", ".brd"):
        return extract_eda_sch_brd_skeleton(source, path, band=band)
    if suf in (".pcf", ".wcfg"):
        return extract_pcf_wcfg_skeleton(source, path, band=band)
    if suf == ".spef":
        return extract_spef_skeleton(source, path, band=band)
    if suf == ".glyphs":
        return extract_glyphs_skeleton(source, path, band=band)
    if suf == ".r2":
        return extract_radare2_skeleton(source, path, band=band)
    if suf == ".cabal":
        return extract_cabal_skeleton(source, path, band=band)
    if suf in (".ly", ".ily"):
        return extract_lilypond_skeleton(source, path, band=band)
    if suf in (".rbs", ".rbi"):
        return extract_rbs_rbi_skeleton(source, path, band=band)
    if suf in (".nft", ".pf"):
        return extract_nft_pf_skeleton(source, path, band=band)
    if suf in (".heex", ".eex", ".leex"):
        return extract_heex_eex_skeleton(source, path, band=band)
    if suf in (".tsp", ".cadl"):
        return extract_typespec_skeleton(source, path, band=band)
    if suf in (".tscn", ".tres"):
        return extract_godot_scene_skeleton(source, path, band=band)
    if suf in (".rtlil", ".blif", ".bench"):
        return extract_rtlil_blif_skeleton(source, path, band=band)
    if suf in (".rc", ".manifest"):
        return extract_win_rc_manifest_skeleton(source, path, band=band)
    if suf in (".mll", ".mly", ".flex", ".bison"):
        return extract_ocamllex_menhir_skeleton(source, path, band=band)
    if suf == ".asd":
        return extract_asdf_skeleton(source, path, band=band)
    if suf == ".gpr":
        return extract_gnat_gpr_skeleton(source, path, band=band)
    if suf in (".gff", ".gff3", ".gtf"):
        return extract_gff_gtf_skeleton(source, path, band=band)
    if suf in (".pgn", ".sgf"):
        return extract_pgn_sgf_skeleton(source, path, band=band)
    if suf in (".qmd", ".rmd"):
        return extract_quarto_rmd_skeleton(source, path, band=band)
    if suf == ".rules":
        return extract_udev_rules_skeleton(source, path, band=band)
    if suf in (".vimrc", ".bashrc", ".zshrc", ".gitconfig") or Path(path).name.lower() in (".vimrc", ".bashrc", ".zshrc", ".gitconfig"):
        return extract_shell_vim_rc_skeleton(source, path, band=band)
    if suf in (".pdb", ".cif"):
        return extract_pdb_cif_skeleton(source, path, band=band)
    if suf in (".veryl", ".spade"):
        return extract_veryl_spade_skeleton(source, path, band=band)
    if suf in (".kcl", ".surql", ".esdl", ".edgeql"):
        return extract_kcl_surql_skeleton(source, path, band=band)
    if suf == ".ak":
        return extract_aiken_skeleton(source, path, band=band)
    if suf in (".ha", ".c3", ".c3i"):
        return extract_hare_c3_skeleton(source, path, band=band)
    if suf in (".dpr", ".lpr", ".dfm", ".lfm"):
        return extract_delphi_form_skeleton(source, path, band=band)
    if suf in (".sld", ".mlb"):
        return extract_r7rs_mlb_skeleton(source, path, band=band)
    if suf in (".xsh", ".elv", ".xcstrings"):
        return extract_xonsh_elvish_skeleton(source, path, band=band)
    if suf in (".bond", ".bebop"):
        return extract_bond_bebop_skeleton(source, path, band=band)
    if suf == ".il":
        return extract_msil_cil_skeleton(source, path, band=band)
    if suf in (".aj", ".xtend"):
        return extract_aspectj_xtend_skeleton(source, path, band=band)
    if suf in (".cel", ".polar"):
        return extract_cel_polar_skeleton(source, path, band=band)
    if suf in (".mcfunction", ".yarn", ".twee"):
        return extract_mcfunc_yarn_skeleton(source, path, band=band)
    if suf in (".lfe", ".u"):
        return extract_lfe_unison_skeleton(source, path, band=band)
    if suf in (".roc", ".mint"):
        return extract_roc_mint_skeleton(source, path, band=band)
    if suf in (".lhs", ".hsc", ".chs"):
        return extract_lhs_hsc_skeleton(source, path, band=band)
    if suf in (".di", ".nimble"):
        return extract_di_nimble_skeleton(source, path, band=band)
    if suf in (".mxml", ".vapi"):
        return extract_mxml_vapi_skeleton(source, path, band=band)
    if suf in (".ixx", ".cppm"):
        return extract_cpp20_module_skeleton(source, path, band=band)
    if suf in (".hack", ".hhi"):
        return extract_hack_skeleton(source, path, band=band)
    if suf in (".mligo", ".jsligo", ".tz", ".teal"):
        return extract_ligo_teal_skeleton(source, path, band=band)
    if suf in (".nelua", ".terra", ".carp"):
        return extract_nelua_terra_carp_skeleton(source, path, band=band)
    if suf in (".malloy", ".hql", ".plsql"):
        return extract_malloy_hql_plsql_skeleton(source, path, band=band)
    if suf in (".pyi", ".mts", ".cts"):
        return extract_pyi_mts_cts_skeleton(source, path, band=band)
    if suf in (".hip", ".sycl"):
        return extract_hip_sycl_skeleton(source, path, band=band)
    if suf in (".why", ".boogie", ".smt"):
        return extract_why_boogie_smt_skeleton(source, path, band=band)
    if suf in (".gms", ".ampl", ".zpl"):
        return extract_gams_ampl_zpl_skeleton(source, path, band=band)
    if suf in (".firrtl", ".edif", ".aag"):
        return extract_firrtl_edif_aag_skeleton(source, path, band=band)
    if suf in (".gap", ".sage", ".wxm", ".mac"):
        return extract_gap_sage_maxima_skeleton(source, path, band=band)
    if suf in (".curry", ".mercury", ".clingo"):
        return extract_curry_mercury_clingo_skeleton(source, path, band=band)
    if suf in (".step", ".iges", ".igs", ".dxf"):
        return extract_step_iges_dxf_skeleton(source, path, band=band)
    if suf in (".fasta", ".bed", ".xyz", ".mol"):
        return extract_fasta_bed_xyz_mol_skeleton(source, path, band=band)
    if suf in (".pcss", ".postcss", ".ecr", ".uproject", ".uplugin"):
        return extract_pcss_ecr_unreal_skeleton(source, path, band=band)
    if suf in (".abc", ".mei", ".musicxml"):
        return extract_abc_mei_musicxml_skeleton(source, path, band=band)
    if suf in (".pact", ".ride", ".fe", ".scilla", ".tolk"):
        return extract_pact_ride_fe_scilla_tolk_skeleton(source, path, band=band)
    if suf in (".gltf", ".off", ".kicad_pro"):
        return extract_gltf_off_kicadpro_skeleton(source, path, band=band)
    if suf in (".jags", ".bugs", ".mata", ".codon", ".coco"):
        return extract_jags_mata_codon_coco_skeleton(source, path, band=band)
    if suf in (".nq", ".trig", ".xproc", ".xpl", ".ion"):
        return extract_nq_trig_xproc_ion_skeleton(source, path, band=band)
    if suf in (".kml", ".gpx", ".geojson", ".topojson"):
        return extract_kml_gpx_geojson_skeleton(source, path, band=band)
    if suf in (".re2c", ".sexp", ".skylark"):
        return extract_re2c_sexp_skylark_skeleton(source, path, band=band)
    if suf in (".troff", ".1", ".3", ".5"):
        return extract_manpage_troff_skeleton(source, path, band=band)
    if suf in (".mount", ".target", ".gdbinit", ".lldbinit"):
        return extract_systemd_dbginit_skeleton(source, path, band=band)
    if suf in (".mumps", ".pli", ".jai", ".flx", ".eff"):
        return extract_mumps_pli_jai_skeleton(source, path, band=band)
    if suf == ".rnc":
        return extract_rnc_skeleton(source, path, band=band)
    if suf in (".sentinel", ".hcl2", ".pkr"):
        return extract_sentinel_hcl2_skeleton(source, path, band=band)
    if suf in (".slurm", ".sbatch", ".pbs", ".condor"):
        return extract_hpc_batch_skeleton(source, path, band=band)
    if suf in (".spi", ".scs", ".ngspice"):
        return extract_spice_spectre_skeleton(source, path, band=band)
    if suf in (".bvh", ".vrml"):
        return extract_bvh_vrml_skeleton(source, path, band=band)
    if suf in (".sam", ".fastq", ".fq"):
        return extract_sam_fastq_skeleton(source, path, band=band)
    if suf in (".jsonl", ".ndjson", ".tfstate"):
        return extract_jsonl_tfstate_skeleton(source, path, band=band)
    if suf in (".ssa", ".xspf", ".ical"):
        return extract_ssa_xspf_ical_skeleton(source, path, band=band)
    if suf in (".wixproj", ".vcproj"):
        return extract_wixproj_vcproj_skeleton(source, path, band=band)
    if suf in (".sps", ".dc", ".joy"):
        return extract_spss_dc_joy_skeleton(source, path, band=band)
    if suf in (".smk", ".snakemake", ".wdl", ".cwl"):
        return extract_snakemake_wdl_cwl_skeleton(source, path, band=band)
    if suf in (".opam", ".rockspec"):
        return extract_opam_rockspec_skeleton(source, path, band=band)
    if suf in (".asy", ".mp"):
        return extract_asymptote_metapost_skeleton(source, path, band=band)
    if suf in (".mdp", ".itp", ".gro", ".nex", ".nwk"):
        return extract_gromacs_nexus_skeleton(source, path, band=band)
    if suf in (".csl", ".glade", ".ged", ".opml"):
        return extract_csl_glade_ged_skeleton(source, path, band=band)
    if suf in (".bst", ".ris", ".enw"):
        return extract_bst_ris_skeleton(source, path, band=band)
    if suf in (".exp", ".wsf", ".hta"):
        return extract_expect_wsf_skeleton(source, path, band=band)
    if suf in (".fxh", ".mdl"):
        return extract_fxh_mdl_skeleton(source, path, band=band)
    if suf in (".texinfo", ".rdoc", ".creole", ".bbcode"):
        return extract_texinfo_rdoc_skeleton(source, path, band=band)
    if suf in (".dpk", ".fmx", ".4gl", ".hlasm", ".clle"):
        return extract_dpk_4gl_hlasm_skeleton(source, path, band=band)
    if suf in (".wig", ".bedgraph", ".maf", ".phy"):
        return extract_wig_maf_phy_skeleton(source, path, band=band)
    if suf in (".rss", ".atom"):
        return extract_rss_atom_skeleton(source, path, band=band)
    if suf in (".pdc", ".ibs", ".cpf", ".dsn", ".ses"):
        return extract_eda_pdc_ibis_skeleton(source, path, band=band)
    if suf in (".wkt", ".prj", ".qgs", ".osm"):
        return extract_geo_wkt_qgs_skeleton(source, path, band=band)
    if suf in (".cho", ".chopro", ".crd", ".fen", ".kif"):
        return extract_chordpro_board_skeleton(source, path, band=band)
    if suf in (".urdf", ".xacro", ".mjcf", ".launch", ".world"):
        return extract_urdf_xacro_mjcf_skeleton(source, path, band=band)
    if suf == ".slint":
        return extract_slint_skeleton(source, path, band=band)
    if suf in (".pest", ".lark"):
        return extract_pest_lark_skeleton(source, path, band=band)
    if suf in (".csd", ".orc", ".sco", ".ck", ".sfz"):
        return extract_csound_chuck_sfz_skeleton(source, path, band=band)
    if suf in (".ipdl", ".xdr"):
        return extract_ipdl_xdr_skeleton(source, path, band=band)
    if suf in (".fc", ".func", ".zok"):
        return extract_func_zokrates_skeleton(source, path, band=band)
    if suf in (".aum", ".aui", ".vale", ".carbon"):
        return extract_austral_vale_carbon_skeleton(source, path, band=band)
    if suf in (".al", ".apex", ".trigger"):
        return extract_al_apex_skeleton(source, path, band=band)
    if suf in (".sci", ".sce", ".scl", ".awl", ".pou"):
        return extract_scilab_plc_skeleton(source, path, band=band)
    if suf in (".tikz", ".pgf", ".pikchr", ".marko", ".riot"):
        return extract_tikz_marko_skeleton(source, path, band=band)
    if suf in (".gjf", ".nw", ".cml", ".mmcif", ".inp"):
        return extract_qchem_mmcif_skeleton(source, path, band=band)
    if suf in (".gtl", ".gbl", ".gts", ".gbs", ".lbr", ".xln"):
        return extract_gerber_eagle_skeleton(source, path, band=band)
    if suf in (".sto", ".stockholm", ".aln", ".clustal", ".narrowpeak"):
        return extract_stockholm_clustal_skeleton(source, path, band=band)
    if suf in (".gotmpl", ".smarty", ".blade", ".sass", ".stylus"):
        return extract_gotmpl_sass_skeleton(source, path, band=band)
    if suf in (".ttml", ".dfxp", ".lrc", ".vcard", ".eml"):
        return extract_ttml_vcard_eml_skeleton(source, path, band=band)
    if suf in (".unity", ".prefab", ".godot", ".uss"):
        return extract_unity_godot_uss_skeleton(source, path, band=band)
    if suf in (".rgen", ".rmiss", ".rchit", ".rahit", ".tesc", ".tese", ".geom"):
        return extract_vk_rt_shader_skeleton(source, path, band=band)
    if suf in (".pc", ".stringsdict", ".appxmanifest", ".dlg"):
        return extract_pkgconfig_manifest_skeleton(source, path, band=band)
    if suf in (".hs-boot", ".mir", ".chisel", ".spinal"):
        return extract_hsboot_mir_skeleton(source, path, band=band)
    if suf in (".json5", ".jsonc", ".hjson", ".jsonld"):
        return extract_json5_jsonld_skeleton(source, path, band=band)
    if suf in (".control", ".changes"):
        return extract_debian_pkg_skeleton(source, path, band=band)
    if suf in (".ihex", ".s19", ".map"):
        return extract_firmware_hex_map_skeleton(source, path, band=band)
    if suf in (".fa", ".faa", ".fna", ".mol2", ".smi", ".smiles"):
        return extract_bio_fa_mol2_skeleton(source, path, band=band)
    if suf in (".pd", ".maxpat", ".rib"):
        return extract_pd_maxpat_rib_skeleton(source, path, band=band)
    if suf in (".graphqls", ".mdx", ".mermaid", ".wsd"):
        return extract_graphqls_mdx_mermaid_skeleton(source, path, band=band)
    if suf in (".luau", ".yue", ".tl"):
        return extract_luau_yue_teal_skeleton(source, path, band=band)
    if suf in (".blp", ".fxml", ".jrxml", ".ui", ".qrc"):
        return extract_blp_fxml_qtui_skeleton(source, path, band=band)
    if suf in (".nf", ".msg", ".srv", ".action", ".srdf"):
        return extract_nextflow_ros_idl_skeleton(source, path, band=band)
    if suf in (".vdf", ".vmt", ".vmf", ".qc", ".smd"):
        return extract_valve_vdf_qc_skeleton(source, path, band=band)
    if suf in (".promql", ".logql", ".kql", ".flux", ".soql", ".sosl"):
        return extract_obs_query_dsl_skeleton(source, path, band=band)
    if suf in (".reb", ".rebol", ".dm", ".dme", ".gs", ".golo"):
        return extract_rebol_dm_genie_golo_skeleton(source, path, band=band)
    if suf in (".admx", ".adml", ".network", ".netdev", ".link", ".slice", ".path"):
        return extract_admx_networkd_skeleton(source, path, band=band)
    if suf in (".gb", ".gbk", ".embl", ".msf", ".pir"):
        return extract_genbank_embl_msf_skeleton(source, path, band=band)
    if suf in (".zone", ".rpz", ".squid", ".htpasswd"):
        return extract_dns_zone_squid_skeleton(source, path, band=band)
    if suf in (".fountain", ".fdx", ".smil", ".sbv", ".ny", ".tidal"):
        return extract_fountain_nyquist_tidal_skeleton(source, path, band=band)
    if suf in (".cj", ".mod", ".ada", ".self"):
        return extract_cangjie_modula_self_skeleton(source, path, band=band)
    if suf in (".phtml", ".jspx", ".vbhtml", ".eta"):
        return extract_phtml_jspx_eta_skeleton(source, path, band=band)
    if suf in (".ddl", ".dml", ".pks", ".pkb", ".trg", ".vw", ".prc", ".fnc", ".n1ql", ".cyp"):
        return extract_db_ddl_plsql_n1ql_skeleton(source, path, band=band)
    if suf in (".coe", ".mif", ".mem", ".srec", ".saif", ".qpf", ".ccf"):
        return extract_fpga_mem_srec_skeleton(source, path, band=band)
    if suf in (".3mf", ".amf", ".hpgl", ".plt", ".csg", ".openscad", ".brep"):
        return extract_cad_hpgl_csg_skeleton(source, path, band=band)
    if suf in (".page", ".component", ".cmp", ".evt", ".intf", ".app"):
        return extract_visualforce_aura_skeleton(source, path, band=band)
    if suf in (".ash", ".dash", ".oil", ".ysh", ".earthfile", ".buck", ".mill"):
        return extract_shell_earth_mill_skeleton(source, path, band=band)
    if suf in (".mxl", ".tab", ".ptb", ".tg", ".strudel", ".faust"):
        return extract_music_tab_strudel_skeleton(source, path, band=band)
    if suf in (".mbox", ".mime", ".mdoc", ".me", ".ms", ".2", ".7", ".8"):
        return extract_mbox_mdoc_man_skeleton(source, path, band=band)
    if suf in (".mcmeta", ".tw", ".ks", ".celtx", ".nfo", ".ase"):
        return extract_game_mod_twine_skeleton(source, path, band=band)
    if suf in (".vasp", ".poscar", ".incar", ".kpoints", ".orca", ".gamess", ".qchem", ".prm"):
        return extract_hpc_vasp_orca_skeleton(source, path, band=band)
    if suf in (".hidl", ".xpcom", ".casbin", ".oscal", ".polkit", ".rev", ".la"):
        return extract_hidl_casbin_polkit_skeleton(source, path, band=band)
    if suf in (".shadergraph", ".hlslinc", ".mat", ".anim", ".asset", ".meta"):
        return extract_shadergraph_unity_asset_skeleton(source, path, band=band)
    if suf in (".forth", ".lsp", ".gst", ".objc", ".eiffel"):
        return extract_classic_forth_lsp_objc_skeleton(source, path, band=band)
    if suf in (".apkbuild", ".pkgbuild", ".pkgproj", ".containerfile", ".jenkinsfile", ".justfile", ".vagrantfile", ".packer"):
        return extract_pkgbuild_jenkins_packer_skeleton(source, path, band=band)
    if suf in (".masm", ".gas", ".yasm", ".arm", ".riscv", ".inc"):
        return extract_asm_dialect_inc_skeleton(source, path, band=band)
    if suf in (".spl", ".yq", ".directory", ".menu", ".net", ".ent"):
        return extract_spl_yq_xdg_skeleton(source, path, band=band)
    if suf in (".bom", ".cpl", ".pos", ".ncd", ".gerber", ".gto", ".gbo", ".gko", ".gm1"):
        return extract_pcb_cam_bom_skeleton(source, path, band=band)
    if suf in (".newick", ".nexus", ".tre", ".tree", ".broadpeak", ".sth", ".genbank", ".nbib", ".medline", ".endnote"):
        return extract_phylo_medline_skeleton(source, path, band=band)
    if suf in (".p6", ".pm6", ".ru", ".tk", ".itcl", ".expect", ".ltx", ".fsx", ".lidr", ".fzn"):
        return extract_raku_rack_fsx_fzn_skeleton(source, path, band=band)
    if suf in (".dts", ".dtsi", ".dtso", ".its"):
        return extract_devicetree_dts_skeleton(source, path, band=band)
    if suf in (".kconfig", ".defconfig", ".bbappend", ".scc"):
        return extract_kconfig_bbappend_skeleton(source, path, band=band)
    if suf in (".vtk", ".vtu", ".vtp", ".vti", ".vtr", ".vts", ".pvd", ".xdmf", ".xmf", ".geo", ".msh"):
        return extract_vtk_xdmf_gmsh_skeleton(source, path, band=band)
    if suf in (".va", ".vams", ".ckt"):
        return extract_veriloga_ams_skeleton(source, path, band=band)
    if suf in (".cil", ".if", ".policy", ".pkla", ".vtc", ".ferm"):
        return extract_selinux_cil_vtc_skeleton(source, path, band=band)
    if suf in (".gfa", ".gfa2", ".paf", ".gvcf", ".bedpe", ".xvg", ".ndx"):
        return extract_bio_gfa_xvg_skeleton(source, path, band=band)
    if suf in (".pig", ".aql", ".gremlin", ".shacl", ".shex", ".nt", ".rdfs"):
        return extract_pig_aql_shacl_skeleton(source, path, band=band)
    if suf in (".mesh", ".task", ".rint", ".rcall"):
        return extract_vk_mesh_task_shader_skeleton(source, path, band=band)
    if suf in (".sct", ".icf", ".lkr", ".s28", ".s37", ".ihx", ".hex"):
        return extract_embed_scatter_hex_skeleton(source, path, band=band)
    if suf in (".mscx", ".epd", ".ki2", ".mf", ".mom"):
        return extract_musescore_metafont_skeleton(source, path, band=band)
    if suf in (".zeek", ".bro", ".bird", ".frr", ".ipf", ".unbound", ".acl"):
        return extract_zeek_bird_routing_skeleton(source, path, band=band)
    if suf in (".tle", ".sp3", ".vot", ".ssc", ".stc", ".las"):
        return extract_orbital_astro_las_skeleton(source, path, band=band)
    if suf in (".sqf", ".pwn", ".zsc", ".acs", ".decorate", ".lsl", ".wml"):
        return extract_game_zscript_sqf_wml_skeleton(source, path, band=band)
    if suf in (".graphml", ".gexf", ".pajek", ".tgf", ".ncol", ".sif"):
        return extract_graphml_gexf_pajek_skeleton(source, path, band=band)
    if suf in (".pvs", ".acl2", ".mizar", ".miz", ".lf", ".twelf", ".hal"):
        return extract_pvs_mizar_twelf_hal_skeleton(source, path, band=band)
    if suf in (".grc", ".s1p", ".s2p", ".s4p", ".snp", ".nec", ".ez", ".sub"):
        return extract_gnuradio_rf_nec_skeleton(source, path, band=band)
    if suf in (".rpp", ".ardour", ".mmp", ".kbm", ".pat"):
        return extract_daw_reaper_ardour_skeleton(source, path, band=band)
    if suf in (".mapcss", ".osc", ".nmea", ".igc", ".proj"):
        return extract_mapcss_nmea_igc_skeleton(source, path, band=band)
    if suf in (".z80", ".6502", ".68k", ".s65", ".a65", ".ca65", ".rgbds", ".dasm", ".fasm", ".qb"):
        return extract_retro_z80_6502_fasm_skeleton(source, path, band=band)
    if suf in (".docbook", ".dbk", ".tei", ".jats", ".nxml", ".fb2"):
        return extract_docbook_tei_jats_skeleton(source, path, band=band)
    if suf in (".top", ".lmp", ".lammps", ".pw", ".zmat", ".car", ".mdf", ".amber", ".charmm", ".namd"):
        return extract_md_lammps_top_skeleton(source, path, band=band)
    if suf in (".glif", ".ufo", ".afm", ".vpl"):
        return extract_font_glif_afm_skeleton(source, path, band=band)
    if suf in (".gtkw", ".flist", ".bluespec", ".jam", ".slackbuild"):
        return extract_gtkw_jam_slackbuild_skeleton(source, path, band=band)
    if suf in (".tmpl", ".sss", ".avro"):
        return extract_gotmpl_sugarss_skeleton(source, path, band=band)
    if suf in (".j", ".b", ".bf"):
        return extract_objj_b_bf_skeleton(source, path, band=band)
    if suf in (".sbml", ".cellml", ".sedml", ".obo", ".gaf", ".mzml", ".cdxml"):
        return extract_sbml_obo_sysbio_skeleton(source, path, band=band)
    if suf in (".pbrt", ".rad", ".mi", ".usd"):
        return extract_pbrt_radiance_scene_skeleton(source, path, band=band)
    if suf in (".ibis", ".spf", ".ragel", ".cartfile"):
        return extract_ibis_ragel_cartfile_skeleton(source, path, band=band)
    if suf in (".ovpn", ".wg", ".ipsec", ".hosts", ".resolv", ".fstab"):
        return extract_vpn_wg_netops_skeleton(source, path, band=band)
    if suf in (".apparmor", ".aa", ".sudoers", ".crontab", ".logrotate", ".rsyslog", ".audit"):
        return extract_apparmor_rsyslog_sec_skeleton(source, path, band=band)
    if suf in (".prism", ".maude", ".uppaal", ".xta", ".promela", ".nusmv", ".casl", ".zed"):
        return extract_prism_maude_uppaal_skeleton(source, path, band=band)
    if suf in (".clif", ".qbe", ".sil", ".hir", ".tir", ".bir", ".gimple", ".rtl"):
        return extract_clif_qbe_sil_ir_skeleton(source, path, band=band)
    if suf in (".arff", ".pcd", ".pts", ".grd", ".hdr", ".ewkt", ".libsvm"):
        return extract_arff_pcd_envi_skeleton(source, path, band=band)
    if suf in (".clp", ".jess", ".icn", ".icon", ".sno", ".snobol", ".sim", ".simula", ".alg", ".pl1"):
        return extract_clips_icon_simula_skeleton(source, path, band=band)
    if suf in (".dj", ".djot", ".markdoc", ".tid", ".t2t", ".krn", ".mml"):
        return extract_djot_markdoc_kern_skeleton(source, path, band=band)
    if suf in (".beancount", ".ledger", ".hledger", ".journal", ".hl7", ".x12", ".edi", ".ofx", ".qif", ".xbrl"):
        return extract_beancount_ledger_hl7_skeleton(source, path, band=band)
    if suf in (".baml", ".prompty", ".prompt", ".lmql", ".pbtxt"):
        return extract_baml_prompty_pbtxt_skeleton(source, path, band=band)
    if suf in (".hurl", ".bru", ".http", ".rest", ".robot", ".jmx", ".gherkin", ".story"):
        return extract_hurl_bruno_robot_skeleton(source, path, band=band)
    if suf in (".caddyfile", ".sieve", ".dovecot", ".exim", ".postfix", ".dhcpd", ".named", ".tinydns"):
        return extract_caddy_sieve_dhcpd_skeleton(source, path, band=band)
    if suf in (".sk", ".snbt", ".agr", ".xmgr", ".cnc", ".mpf", ".apt"):
        return extract_skript_xmgrace_cnc_skeleton(source, path, band=band)
    if suf in (".bazelrc", ".buckconfig", ".dune", ".brewfile", ".work", ".esy", ".pants", ".stack"):
        return extract_bazelrc_dune_work_skeleton(source, path, band=band)
    if suf in (".spice", ".edf", ".pla", ".qdimacs", ".wcnf", ".mps", ".opb"):
        return extract_spice_mps_wcnf_skeleton(source, path, band=band)
    if suf in (".bpmn", ".dmn", ".cmmn", ".uml", ".xmi", ".ecore", ".genmodel", ".emf", ".fo"):
        return extract_bpmn_ecore_xmi_skeleton(source, path, band=band)
    if suf in (".cdl", ".rinex", ".rnx", ".ionex", ".antex", ".sinex", ".snx", ".votable"):
        return extract_cdl_rinex_sinex_skeleton(source, path, band=band)
    if suf in (".bend", ".hvm", ".koka", ".unison", ".austral", ".grain", ".fennel", ".coconut", ".\U0001f525"):
        return extract_bend_hvm_koka_skeleton(source, path, band=band)
    if suf in (".sby", ".cst", ".fdc", ".viper", ".dafny"):
        return extract_sby_fpga_formal_skeleton(source, path, band=band)
    if suf in (".jdx", ".jcamp", ".pdbqt", ".psf", ".fchk", ".molden", ".wfn", ".wfx", ".cube"):
        return extract_jcamp_pdbqt_molden_skeleton(source, path, band=band)
    if suf in (".eclass", ".automount", ".swap", ".nspawn", ".preset", ".tmpfiles", ".sysusers", ".udev", ".flatpakref"):
        return extract_eclass_systemd_aux_skeleton(source, path, band=band)
    if suf in (".sm", ".bms", ".bme", ".bml", ".osu", ".chart", ".tun", ".pae"):
        return extract_osu_sm_chart_music_skeleton(source, path, band=band)
    if suf in (".m3", ".i3", ".ig", ".mg", ".sd7", ".s7i", ".lagda", ".txr", ".shen", ".lil", ".r3", ".bel", ".lid", ".hats"):
        return extract_modula3_seed7_lagda_skeleton(source, path, band=band)
    if suf in (".yar", ".yara", ".snort", ".suricata", ".oval", ".xccdf", ".iptables"):
        return extract_yara_snort_oval_sec_skeleton(source, path, band=band)
    if suf in (".hmm", ".meme", ".jaspar", ".pfm", ".pwm", ".phylip", ".axt", ".chain"):
        return extract_hmmer_meme_chain_bio_skeleton(source, path, band=band)
    if suf in (".mss", ".vrt", ".qlr", ".mapfile", ".nas", ".fem", ".dyn", ".unv"):
        return extract_cartocss_vrt_nastran_skeleton(source, path, band=band)
    if suf in (".mtlx", ".sl", ".fgd", ".asf", ".amc"):
        return extract_materialx_renderman_fgd_skeleton(source, path, band=band)
    if suf in (".i7x", ".ni", ".t3m", ".tjs", ".dds", ".dspf", ".prtf", ".clist"):
        return extract_inform7_tjs_ibmi_dds_skeleton(source, path, band=band)
    if suf in (".arxml", ".a2l", ".kcd", ".ldf", ".eds", ".xdd", ".esi", ".gsd", ".gsdml", ".odx", ".dcm"):
        return extract_autosar_a2l_fieldbus_skeleton(source, path, band=band)
    if suf in (".ttx", ".designspace", ".ppd", ".cmap", ".enc", ".pfa"):
        return extract_ttx_designspace_ppd_skeleton(source, path, band=band)
    if suf in (".ttcn", ".ttcn3", ".yin", ".sdl", ".msc", ".sipp", ".radius"):
        return extract_ttcn3_yin_sdl_telecom_skeleton(source, path, band=band)
    if suf in (".ecsv", ".ipac", ".ds9", ".wcs", ".tls", ".tpc", ".fk", ".ik", ".mtx", ".phyloxml", ".nxs"):
        return extract_ecsv_spice_mtx_astro_skeleton(source, path, band=band)
    if suf in (".vmat", ".vmdl", ".dmx", ".gsc", ".csc", ".acf", ".submit", ".dag", ".lsf", ".dvc", ".bpipe"):
        return extract_source2_gsc_condor_dvc_skeleton(source, path, band=band)
    if suf in (".ipxe", ".pxe", ".grub", ".syslinux", ".preseed", ".autoyast", ".bu", ".fcc", ".rsc", ".junos", ".vyos", ".slapd", ".sysctl"):
        return extract_ipxe_butane_routeros_skeleton(source, path, band=band)
    if suf in (".ne", ".nearley", ".treetop", ".happy", ".alex", ".sexpr", ".ttir"):
        return extract_nearley_treetop_ttir_skeleton(source, path, band=band)
    if suf in (".mgf", ".msp", ".pqr", ".prmtop", ".frcmod", ".rtf", ".rxn", ".gbff", ".ffn", ".ped", ".bim", ".fam"):
        return extract_mgf_amber_genbank_bio_skeleton(source, path, band=band)
    if suf in (".blackbird", ".jaqal", ".xir", ".mcnp", ".serpent", ".tec", ".neu", ".mae"):
        return extract_blackbird_serpent_tecplot_skeleton(source, path, band=band)
    if suf in (".hba", ".bind", ".shorewall", ".eos", ".nxos", ".modprobe", ".plb"):
        return extract_eos_nxos_hba_netacl_skeleton(source, path, band=band)
    if suf in (".zs", ".zscript", ".psc", ".uc", ".uci", ".mapinfo", ".sndinfo", ".animdefs", ".modeldef", ".deh", ".bex", ".rvmat", ".bikb", ".rbxmx", ".rbxlx"):
        return extract_zscript_papyrus_unreal_mod_skeleton(source, path, band=band)
    if suf in (".rdl", ".sysrdl", ".ipxact", ".spirit", ".xci", ".bd", ".mag", ".ocn", ".ils", ".evcd"):
        return extract_systemrdl_ipxact_vlsi_skeleton(source, path, band=band)
    if suf in (".l5x", ".l5k", ".fbt", ".fboot", ".gvl", ".dut", ".plcopen", ".stx", ".dcf", ".knxprod", ".twincat"):
        return extract_plc_l5x_iec61499_scada_skeleton(source, path, band=band)
    if suf in (".nam", ".dis", ".sfr", ".wel", ".rch", ".upw", ".tcf", ".tgc", ".tbc", ".swmm", ".ga", ".gxformat2", ".sge", ".bsub", ".qsub", ".jdl", ".rsl"):
        return extract_modflow_galaxy_grid_skeleton(source, path, band=band)
    if suf in (".bpftrace", ".schema", ".pam", ".krb5", ".kdc", ".nftables", ".pfconf", ".ip6tables", ".ebtables", ".seccomp", ".fw", ".pib"):
        return extract_bpftrace_ldap_authpolicy_skeleton(source, path, band=band)
    if suf in (".smali", ".jasmin", ".msil", ".chirrtl", ".gir", ".pil", ".witx"):
        return extract_smali_jasmin_gir_ir_skeleton(source, path, band=band)
    if suf in (".gdml", ".xtce", ".ccsds", ".oem", ".opm", ".omm", ".cdm", ".apdl", ".ans", ".cdb", ".abq", ".sigmf-meta"):
        return extract_gdml_xtce_apdl_aero_skeleton(source, path, band=band)
    if suf in (".dita", ".ditamap", ".sdoc", ".mets", ".mods", ".omdoc", ".fodt", ".fods", ".fodp", ".fodg", ".tbx"):
        return extract_dita_sdoc_mets_pub_skeleton(source, path, band=band)
    if suf in (".ifc", ".poly", ".eagle", ".bzlmod", ".p4i"):
        return extract_ifc_poly_bim_geo_skeleton(source, path, band=band)
    if suf in (".chai", ".ahk2", ".lpc", ".eql", ".ppl", ".esql", ".sqlrpgle", ".nat", ".nsp", ".nsn", ".rtn"):
        return extract_chai_ahk2_eql_embed_skeleton(source, path, band=band)
    if suf in (".srcinfo", ".pkginfo", ".mtree", ".postinst", ".prerm", ".triggers", ".buildinfo", ".vmx", ".ovf", ".vbox", ".kickstart", ".mock", ".rpmlintrc", ".xbps"):
        return extract_pkg_vm_kickstart_skeleton(source, path, band=band)
    if suf in (".chordpro", ".sng", ".bww", ".vital", ".vcv", ".lv2", ".lmms", ".xrns", ".amxd"):
        return extract_chordpro_synth_patch_skeleton(source, path, band=band)
    if suf in (".edifact", ".fix", ".mt940", ".camt", ".pain", ".qfx", ".qbo", ".iif", ".gnucash", ".kmymoney", ".blueprint"):
        return extract_edi_fix_banking_xml_skeleton(source, path, band=band)
    if suf in (".atx", ".tro", ".clk", ".erp", ".bias", ".orb", ".bsb", ".kap", ".s57", ".exo", ".cgns", ".med"):
        return extract_gnss_geodesy_nautical_skeleton(source, path, band=band)
    if suf in (".bi", ".gawk", ".mawk", ".wsn", ".btm", ".arexx", ".gpad", ".gpi", ".xgmml", ".gdf", ".cytoscape"):
        return extract_freebasic_gawk_xgmml_skeleton(source, path, band=band)
    if suf in (".idxml", ".featurexml", ".consensusxml", ".trafoxml", ".pepxml", ".protxml", ".mzxml", ".qcml", ".imzml", ".biopax", ".nhx", ".omex"):
        return extract_proteomics_biopax_xml_skeleton(source, path, band=band)
    if suf in (".hoa", ".ltl", ".ba", ".fof", ".aut", ".stil", ".wgl", ".isc", ".kiss", ".kiss2", ".spf2"):
        return extract_hoa_ltl_fof_stil_automata_skeleton(source, path, band=band)
    if suf in (".m68k", ".mips", ".avr", ".pic", ".sparc", ".ppc", ".thumb", ".8051", ".tasm", ".x86", ".mot"):
        return extract_arch_asm_m68k_mips_avr_skeleton(source, path, band=band)
    if suf in (".muttrc", ".screenrc", ".nanorc", ".inputrc", ".gvimrc", ".xinitrc", ".xresources", ".xdefaults", ".mailcap", ".crypttab", ".anacrontab"):
        return extract_unix_x11_rc_config_skeleton(source, path, band=band)
    if suf in (".schematron", ".mathml", ".tcx", ".gmsh", ".collada"):
        return extract_schematron_mathml_tcx_skeleton(source, path, band=band)
    if suf in (".templ", ".mako", ".cheetah", ".chameleon", ".pt", ".tal", ".nunjucks", ".handlebars", ".ascx", ".ashx", ".asmx", ".etlua", ".slime", ".imba2", ".htmx"):
        return extract_templ_mako_webtpl_skeleton(source, path, band=band)
    if suf in (".souffle", ".datalog", ".jsonata", ".jmespath", ".feel", ".chr"):
        return extract_souffle_jsonata_feel_dsl_skeleton(source, path, band=band)
    if suf in (".xcscheme", ".xcworkspacedata"):
        return extract_xcode_scheme_workspace_skeleton(source, path, band=band)
    if suf in (".rviz", ".gazebo", ".vsh", ".fsh", ".gsh"):
        return extract_rviz_gazebo_vsh_shader_skeleton(source, path, band=band)
    if suf in (".qcin", ".dal", ".molcas", ".qe", ".cp2k", ".potcar"):
        return extract_qchem_cp2k_qe_dft_skeleton(source, path, band=band)
    if suf in (".lkml", ".lookml", ".dbml", ".tsql", ".pgsql", ".mysql", ".dql"):
        return extract_lookml_dbml_sql_dsl_skeleton(source, path, band=band)
    if suf in (".hlo", ".mhlo", ".stablehlo", ".tosa", ".linalg", ".amdgcn", ".nvptx", ".gcn", ".dxil", ".tblgen", ".llir"):
        return extract_hlo_stablehlo_amdgcn_mlir_skeleton(source, path, band=band)
    if suf in (".asmdef", ".asmref", ".gdextension", ".raytrace", ".rsp", ".scene"):
        return extract_asmdef_gdextension_rsp_skeleton(source, path, band=band)
    if suf in (".a3m", ".a2m", ".hhr", ".hhm", ".pssm", ".clustalw", ".selex", ".swiss", ".uniprot", ".ena"):
        return extract_a3m_hhm_uniprot_msa_skeleton(source, path, band=band)
    if suf in (".appdata", ".metainfo", ".flatpakrepo", ".snapcraft", ".scope", ".dnssd", ".lin", ".wld", ".tfw", ".lyrx"):
        return extract_appstream_flatpak_world_skeleton(source, path, band=band)
    if suf in (".dbc", ".param", ".parm", ".waypoints", ".px4", ".rosinstall", ".repos", ".mavlink", ".blf"):
        return extract_candbc_drone_ros_repos_skeleton(source, path, band=band)
    if suf in (".tofu", ".tftest", ".vault", ".consul", ".helmfile", ".kustomize", ".tiltfile", ".skaffold", ".werf", ".dagger"):
        return extract_opentofu_tftest_cloud_iac_skeleton(source, path, band=band)
    if suf in (".conllu", ".conll", ".conllx", ".textgrid", ".eaf", ".cha", ".ann", ".usfm", ".usx", ".osis", ".folia", ".naf"):
        return extract_conllu_textgrid_usfm_ling_skeleton(source, path, band=band)
    if suf in (".nef", ".bmrb", ".tbl", ".mr", ".xye", ".gsa", ".dx", ".sparky"):
        return extract_nmr_nef_bmrb_spectro_skeleton(source, path, band=band)
    if suf in (".ipkg", ".merlin", ".drat", ".lrat", ".grat", ".glob", ".coq", ".isabelle"):
        return extract_ipkg_merlin_drat_proof_skeleton(source, path, band=band)
    if suf in (".spdx", ".sarif", ".cdx", ".cyclonedx", ".vex", ".csaf", ".slsa", ".intoto", ".falco", ".semgrep", ".gitleaks"):
        return extract_spdx_sarif_sbom_sec_skeleton(source, path, band=band)
    if suf in (".bsdl", ".svf", ".ami", ".s3p", ".touchstone", ".citi", ".mdif", ".mcs"):
        return extract_bsdl_svf_rf_jtag_skeleton(source, path, band=band)
    if suf in (".pac", ".wpad", ".usercss", ".abp", ".ublock", ".adblock", ".har", ".warc", ".mhtml", ".mht", ".vcs"):
        return extract_pac_usercss_warc_web_skeleton(source, path, band=band)
    if suf in (".node", ".ele", ".face", ".edge", ".neigh", ".smf", ".ply2", ".tri", ".tet", ".eps"):
        return extract_tetgen_mesh_eps_geo_skeleton(source, path, band=band)
    if suf in (".gift", ".aiken", ".qti", ".tiddly", ".mw", ".groff", ".nroff"):
        return extract_gift_mediawiki_groff_edu_skeleton(source, path, band=band)
    if suf in (".sigma", ".osquery", ".ndb", ".ldb", ".hdb", ".ioc", ".stix", ".misp", ".openioc", ".ftm", ".attck"):
        return extract_sigma_osquery_clamav_intel_skeleton(source, path, band=band)
    if suf in (".su2", ".rea", ".nek", ".foam", ".cti", ".chem", ".mech", ".therm", ".trans", ".pqi", ".phrq", ".phreeqc", ".mfix", ".nml", ".namelist"):
        return extract_cfd_chemkin_nml_deck_skeleton(source, path, band=band)
    if suf in (".gbrjob", ".ulp", ".sym", ".footprint", ".netlist", ".bxl", ".ipc", ".odb", ".pnp", ".kicad_wks", ".kicad_dru"):
        return extract_eagle_ulp_kicad_dru_eda_skeleton(source, path, band=band)
    if suf in (".vl", ".vg", ".vegalite", ".graphviz", ".nomnoml", ".ditaa", ".mscgen", ".seqdiag", ".blockdiag", ".nwdiag", ".actdiag"):
        return extract_vegalite_mscgen_blockdiag_viz_skeleton(source, path, band=band)
    if suf in (".scxml", ".btproj", ".archimate", ".xpdl", ".atl", ".qvto", ".eol", ".etl", ".evl"):
        return extract_scxml_btproj_mde_statechart_skeleton(source, path, band=band)
    if suf in (".eb", ".spack", ".conanfile", ".guix", ".vcpkg", ".rebar", ".flake", ".shard"):
        return extract_easybuild_spack_conan_pkg_skeleton(source, path, band=band)
    if suf in (".fcmacro", ".jscad"):
        return extract_fcmacro_jscad_cad_skeleton(source, path, band=band)
    if suf in (".dimacs", ".gmpl", ".gams", ".dat", ".hdd", ".nm", ".pct"):
        return extract_dimacs_gmpl_gams_opt_skeleton(source, path, band=band)
    if suf in (".ctx", ".mkiv", ".mkxl", ".eqn", ".refer"):
        return extract_context_mkiv_eqn_typeset_skeleton(source, path, band=band)
    if suf in (".plan", ".mission", ".fence", ".rally", ".ardupilot", ".aem", ".tdm", ".ephem"):
        return extract_qgc_mission_ccsds_aero_skeleton(source, path, band=band)
    if suf in (".aplf", ".apln", ".aplc", ".apli", ".aplo", ".apla"):
        return extract_dyalog_apl_link_skeleton(source, path, band=band)
    if suf in (".a68", ".bcpl", ".bli", ".b32", ".r32", ".m2", ".sather", ".clu", ".mesa", ".setl"):
        return extract_algol68_bcpl_bliss_sys_skeleton(source, path, band=band)
    if suf in (".mtr", ".sndshd", ".compositor", ".overlay", ".fontdef", ".sqm", ".pu", ".program"):
        return extract_idtech_ogre_material_game_skeleton(source, path, band=band)
    if suf in (".gel", ".cypherl", ".partiql", ".yql", ".sqlpp", ".uql", ".oql", ".epl"):
        return extract_gel_partiql_yql_epl_query_skeleton(source, path, band=band)
    if suf in (".sdp", ".siv", ".radvd", ".hostapd", ".swanctl", ".vtysh", ".chrony", ".keepalived"):
        return extract_sdp_siv_netdaemon_ctl_skeleton(source, path, band=band)
    if suf in (".jsfx", ".eel", ".eel2", ".dspreset", ".txprog", ".reabank", ".reascale", ".sfz2"):
        return extract_jsfx_eel2_dspreset_audio_skeleton(source, path, band=band)
    if suf in (".xul", ".xbl", ".xrc", ".rc2", ".wxl", ".rxml"):
        return extract_xul_xbl_xrc_ui_skeleton(source, path, band=band)
    if suf in (".resource", ".karate", ".bdd", ".specflow", ".gatling", ".locust"):
        return extract_robot_karate_bdd_test_skeleton(source, path, band=band)
    if suf in (".buildkite", ".circleci", ".travis", ".appveyor", ".drone", ".woodpecker", ".concourse", ".earthly"):
        return extract_cicd_earthly_drone_pipeline_skeleton(source, path, band=band)
    if suf in (".spirv", ".ptxas", ".onnxtxt", ".torchscript", ".wgsl_ir", ".mlmodel_spec"):
        return extract_spirv_ptxas_onnxtxt_ir_skeleton(source, path, band=band)
    if suf in (".rgbasm", ".rgbinc", ".gbz80", ".nesasm", ".asm6", ".65c02", ".65816", ".armasm"):
        return extract_rgbds_65816_retro_asm_skeleton(source, path, band=band)
    if suf in (".bean", ".fpml", ".bai2", ".nacha", ".ach"):
        return extract_beancount_fpml_finance_skeleton(source, path, band=band)
    if suf in (".hwh", ".qsys", ".sopcinfo", ".ipx", ".ldc", ".prf", ".gao"):
        return extract_fpga_hwh_qsys_soc_skeleton(source, path, band=band)
    if suf in (".extxyz", ".rtp", ".ff", ".hdb_gmx"):
        return extract_extxyz_gromacs_rtp_chem_skeleton(source, path, band=band)
    if suf in (".ead", ".onix", ".nitf", ".newsml", ".ubl", ".sitemap"):
        return extract_ead_onix_ubl_archive_xml_skeleton(source, path, band=band)
    if suf in (".container", ".kube", ".butane", ".ignition", ".cloudinit", ".uenv"):
        return extract_quadlet_butane_cloudinit_sys_skeleton(source, path, band=band)
    if suf in (".jte", ".peb", ".volt", ".tpl", ".eta_html", ".eta_js"):
        return extract_jte_pebble_volt_tpl_web_skeleton(source, path, band=band)
    if suf in (".gabc", ".pmx", ".mup", ".humdrum", ".lytex"):
        return extract_gabc_pmx_humdrum_music_skeleton(source, path, band=band)
    if suf in (".ncml", ".citygml", ".landxml", ".ifcxml", ".fgdc", ".grads"):
        return extract_ncml_citygml_landxml_geo_skeleton(source, path, band=band)
    if suf in (".gim", ".core_hs", ".stg", ".s_expr", ".wat2", ".bc_ll"):
        return extract_gimple_ghc_stg_compiler_ir_skeleton(source, path, band=band)
    if suf in (".psql", ".duckdb", ".clickhouse", ".trino", ".presto", ".snowflake", ".bigquery", ".redshift", ".vw_sql"):
        return extract_warehouse_psql_duckdb_sql_skeleton(source, path, band=band)
    if suf in (".iv", ".x3dv", ".vrml2", ".ac3d", ".oogl", ".inc_pov"):
        return extract_openinventor_x3dv_oogl_scene_skeleton(source, path, band=band)
    if suf in (".csp", ".openssl", ".acme", ".extfile", ".ca_cnf", ".hsts", ".robots", ".humans"):
        return extract_csp_openssl_websec_policy_skeleton(source, path, band=band)
    if suf in (".iob", ".iob2", ".conll03", ".brat", ".standoff", ".fasttext", ".svmlight", ".bio_ner"):
        return extract_iob_conll03_brat_ml_corpus_skeleton(source, path, band=band)
    if suf in (".gff2", ".gtf2", ".bed12", ".gcg", ".frn", ".menhir", ".bnfc"):
        return extract_gff2_gtf2_menhir_bio_gram_skeleton(source, path, band=band)
    if suf in (".nk", ".gizmo", ".mlt", ".kdenlive", ".fcpxml", ".edl", ".xges", ".aepx", ".ntp"):
        return extract_video_nle_vfx_compositing_skeleton(source, path, band=band)
    if suf in (".stim", ".dem", ".qasm2", ".qasm3", ".openqasm", ".cq", ".cqasm", ".quil", ".qir"):
        return extract_quantum_qec_circuit_ir_skeleton(source, path, band=band)
    if suf in (".capl", ".cin", ".odx-d", ".odx-c", ".odx-e", ".odx-f", ".odx-v", ".fibex", ".cdd", ".ecuc", ".ncf"):
        return extract_automotive_capl_odx_diag_skeleton(source, path, band=band)
    if suf in (".lexc", ".twolc", ".xfst", ".foma", ".praat", ".aff", ".dic"):
        return extract_ling_fst_praat_hunspell_skeleton(source, path, band=band)
    if suf in (".neuroml", ".lems", ".bngl", ".bnl", ".kappa", ".ka", ".antimony", ".copasi", ".cps"):
        return extract_bio_neuroml_bngl_kappa_skeleton(source, path, band=band)
    if suf in (".adif", ".adi", ".cabrillo", ".cbr", ".quakeml", ".stationxml", ".fdsn", ".epanet"):
        return extract_radio_seismo_epanet_skeleton(source, path, band=band)
    if suf in (".s68", ".x68", ".m68", ".a80", ".i80", ".asm68k", ".vasm", ".ppmck", ".tic"):
        return extract_retro_68k_8080_chiptune_skeleton(source, path, band=band)
    if suf in (".mcrl2", ".lnt", ".svl", ".fm", ".hol", ".z3", ".sygus"):
        return extract_process_calc_mcrl2_sygus_skeleton(source, path, band=band)
    if suf in (".zil", ".t3", ".tw2", ".cscript", ".chscript", ".quest", ".qsp", ".inform", ".mud"):
        return extract_if_zil_tads3_narrative_skeleton(source, path, band=band)
    if suf in (".ios", ".quagga", ".mikrotik", ".p4info", ".rpki", ".roa"):
        return extract_net_ios_mikrotik_p4info_skeleton(source, path, band=band)
    if suf in (".rle", ".mc", ".cells", ".lif", ".life", ".lsys", ".rule", ".apg"):
        return extract_cellular_automata_golly_lsys_skeleton(source, path, band=band)
    if suf in (".openrc", ".runit", ".ufw", ".ipfw", ".upstart", ".dinit", ".s6", ".shepherd", ".confd"):
        return extract_linux_init_openrc_dinit_fw_skeleton(source, path, band=band)
    if suf in (".openair", ".fpl", ".lnmpln", ".aixm", ".iwxxm", ".nmea0183", ".arinc"):
        return extract_aviation_openair_fpl_aixm_skeleton(source, path, band=band)
    if suf in (".genexpr", ".rnbo", ".nyq", ".xiz", ".alga", ".orc2", ".sco2"):
        return extract_audio_genexpr_nyquist_xiz_skeleton(source, path, band=band)
    if suf in (".mpost", ".excellon", ".ipc356", ".kicad_jobset", ".gbr2", ".drl2"):
        return extract_mpost_excellon_ipc356_cam_skeleton(source, path, band=band)
    if suf in (".zmx", ".seq", ".len", ".ray", ".cgm"):
        return extract_optics_zemax_codev_lens_skeleton(source, path, band=band)
    if suf in (".gldefs", ".sbarinfo", ".dehacked", ".wadinfo", ".fmf"):
        return extract_gzdoom_gldefs_dehacked_skeleton(source, path, band=band)
    if suf in (".iso20022", ".pacs", ".fixml", ".fpml2"):
        return extract_finance_iso20022_fixml_skeleton(source, path, band=band)
    if suf in (".dbd", ".psb", ".mfs", ".cob2", ".cbl2"):
        return extract_ibm_ims_dbd_psb_mfs_skeleton(source, path, band=band)
    if suf in (".modsec", ".seclang", ".selinux", ".cpe", ".cve", ".yara2", ".yar2"):
        return extract_waf_modsec_seclang_selinux_skeleton(source, path, band=band)
    if suf in (".dec", ".fdf", ".vfr", ".uni", ".edk2", ".ldscript", ".xcl"):
        return extract_uefi_edk2_firmware_vfr_skeleton(source, path, band=band)
    if suf in (".gi", ".mpl", ".magma", ".pari", ".reduce", ".sing", ".spyx", ".nb"):
        return extract_cas_gap_maple_singular_skeleton(source, path, band=band)
    if suf in (".overpassql", ".carto", ".style", ".qml2", ".mxs"):
        return extract_gis_overpass_carto_style_skeleton(source, path, band=band)
    if suf in (".uiua", ".lol", ".lci", ".b93", ".b98", ".frt", ".cat", ".chef"):
        return extract_uiua_lolcode_forth_esolang_skeleton(source, path, band=band)
    if suf in (".lpi", ".oberon", ".pas2", ".ada2", ".adb2", ".ads2"):
        return extract_lazarus_oberon_pascal_lpi_skeleton(source, path, band=band)
    if suf in (".svd", ".atdf", ".pdsc", ".uvprojx", ".ewp", ".cproject", ".syscfg"):
        return extract_arm_cmsis_svd_mcu_desc_skeleton(source, path, band=band)
    if suf in (".krl", ".rapid", ".urscript", ".urp", ".jbi", ".tp", ".cldata"):
        return extract_industrial_robot_krl_rapid_ur_skeleton(source, path, band=band)
    if suf in (".hddl", ".strips", ".xcsp", ".pb", ".gringo", ".lp2", ".cnf2"):
        return extract_planning_hddl_xcsp_gringo_skeleton(source, path, band=band)
    if suf in (".qtr", ".song", ".otd", ".cid", ".metrics", ".mml2"):
        return extract_daw_qtr_font_cid_metrics_skeleton(source, path, band=band)
    if suf in (".tagx", ".facelet", ".freemarker", ".jsp2", ".xhtml2", ".twig2", ".njk2"):
        return extract_jvm_tagx_facelet_freemarker_skeleton(source, path, band=band)
    if suf in (".ice", ".fdepl", ".franca", ".rpcl", ".someip", ".fidl2", ".aidl2"):
        return extract_rpc_ice_franca_idl_skeleton(source, path, band=band)
    if suf in (".opf", ".ncx", ".alto", ".pagexml", ".marcxml", ".opds", ".webvtt"):
        return extract_ebook_opf_ncx_alto_xml_skeleton(source, path, band=band)
    if suf in (".cgfx", ".glsli", ".glslv", ".glslf", ".hlsl2"):
        return extract_gpu_cgfx_glslv_shader_skeleton(source, path, band=band)
    if suf in (".xpr", ".vqm", ".cbp", ".sdc2", ".xdc2"):
        return extract_fpga_vivado_xpr_cbp_skeleton(source, path, band=band)
    if suf in (".dict", ".cas", ".blockmesh", ".msh2", ".inp2", ".mac2"):
        return extract_cfd_openfoam_dict_cas_skeleton(source, path, band=band)
    if suf in (".dedukti", ".dk", ".lambdapi", ".lprolog", ".abella", ".beluga", ".ott", ".thm", ".metamath", ".mm2"):
        return extract_proof_dedukti_lambdapi_ott_skeleton(source, path, band=band)
    if suf in (".md5mesh", ".md5anim", ".md5camera", ".ldtk", ".ogmo"):
        return extract_idtech_md5_ldtk_level_skeleton(source, path, band=band)
    if suf in (".dpf", ".gpf", ".inchi", ".ctab"):
        return extract_autodock_dpf_inchi_ctab_skeleton(source, path, band=band)
    if suf in (".aupreset", ".h2p", ".decentsampler", ".xpm"):
        return extract_audio_aupreset_h2p_sampler_skeleton(source, path, band=band)
    if suf in (".stapl", ".bsd", ".jed", ".jedec", ".cupl", ".pld", ".abel", ".abl", ".tt2"):
        return extract_pld_stapl_bsdl_jedec_cupl_skeleton(source, path, band=band)
    if suf in (".ned", ".omnet", ".ini2"):
        return extract_omnetpp_ned_network_skeleton(source, path, band=band)
    if suf in (".spad", ".aldor", ".axiom", ".fri"):
        return extract_fricas_spad_aldor_cas_skeleton(source, path, band=band)
    if suf in (".vxml", ".ccxml", ".grxml", ".srgs", ".ssml"):
        return extract_w3c_vxml_grxml_ssml_skeleton(source, path, band=band)
    if suf in (".exsd", ".product", ".classpath", ".epf", ".p2f"):
        return extract_eclipse_exsd_product_rcp_skeleton(source, path, band=band)
    if suf in (".xslfo", ".nvdl", ".ditaval", ".pdp11", ".hc11", ".tms"):
        return extract_xml_xslfo_nvdl_ditaval_skeleton(source, path, band=band)
    if suf in (".tmdl", ".dax", ".pq", ".rdlc", ".bim2"):
        return extract_powerbi_tmdl_dax_pq_skeleton(source, path, band=band)
    if suf in (".fga", ".openfga", ".cedarschema", ".xacml", ".zanzibar"):
        return extract_authz_openfga_cedarschema_xacml_skeleton(source, path, band=band)
    if suf in (".pubxml", ".settings", ".xaml2"):
        return extract_dotnet_pubxml_settings_xml_skeleton(source, path, band=band)
    if suf in (".proguard", ".renderscript"):
        return extract_android_proguard_renderscript_skeleton(source, path, band=band)
    if suf in (".abinit", ".siesta", ".fdf2", ".psf2", ".papyrus", ".skript"):
        return extract_dft_abinit_siesta_papyrus_skeleton(source, path, band=band)
    if suf in (".tld", ".xjb", ".jnlp", ".hbm", ".orm", ".persistence"):
        return extract_javaee_tld_xjb_jnlp_xml_skeleton(source, path, band=band)
    if suf in (".a51", ".6809", ".6800", ".8085", ".z8a", ".snes"):
        return extract_retro_8051_6809_a51_asm_skeleton(source, path, band=band)
    if suf in (".eqasm", ".xbb", ".qobj", ".qsharp", ".braket", ".ionq"):
        return extract_quantum_eqasm_xbb_qobj_skeleton(source, path, band=band)
    if suf in (".tool-versions", ".mise", ".goreleaser", ".yamllint", ".rubocop"):
        return extract_toolchain_asdf_mise_lint_skeleton(source, path, band=band)
    if suf in (".lsdyna", ".key2", ".dat2", ".inp3", ".gmapping"):
        return extract_lsdyna_explicit_fea_deck_skeleton(source, path, band=band)
    if suf in (".soy", ".dust"):
        return extract_closure_soy_dust_template_skeleton(source, path, band=band)
    if suf in (".slnx", ".sqlproj", ".runsettings", ".shfbproj", ".vdproj"):
        return extract_dotnet_slnx_sqlproj_runsettings_skeleton(source, path, band=band)
    if suf in (".pvl", ".adql", ".ncdump", ".iraf", ".ucd"):
        return extract_nasa_pvl_ivoa_adql_sci_skeleton(source, path, band=band)
    if suf in (".bpmn2", ".dmn2", ".aird"):
        return extract_omg_bpmn2_dmn2_sirius_xml_skeleton(source, path, band=band)
    if suf in (".i", ".rock", ".lolcode", ".befunge", ".intercal"):
        return extract_swig_iface_rockstar_dsl_skeleton(source, path, band=band)
    if suf in (".ipp", ".tpp", ".tcc", ".icc", ".tlh", ".tli"):
        return extract_cpp_template_impl_ipp_tpp_skeleton(source, path, band=band)
    if suf in (".bnd", ".bndrun", ".tpd", ".e4xmi", ".category"):
        return extract_osgi_bnd_e4xmi_bundle_skeleton(source, path, band=band)
    if suf in (".rnw", ".ox", ".dynare", ".gretl"):
        return extract_sweave_rnw_ox_dynare_stat_skeleton(source, path, band=band)
    if suf in (".rgs", ".controller"):
        return extract_atl_rgs_unity_controller_skeleton(source, path, band=band)
    if suf in (".arc", ".picolisp", ".newlisp", ".qi"):
        return extract_lisp_arc_picolisp_newlisp_skeleton(source, path, band=band)
    if suf in (".ypp", ".lpp", ".jison", ".sablecc"):
        return extract_bison_ypp_lpp_jison_sablecc_skeleton(source, path, band=band)
    if suf in (".vdmsl", ".vdmpp", ".vdmrt", ".vdm", ".bum", ".buc", ".kore"):
        return extract_vdm_eventb_kore_formal_skeleton(source, path, band=band)
    if suf in (".ocio", ".clf", ".spi1d", ".spi3d", ".3dl", ".osim"):
        return extract_ocio_clf_osim_sci_skeleton(source, path, band=band)
    if suf in (".mof", ".ps1xml", ".resw", ".wsc"):
        return extract_mof_ps1xml_resw_wsc_win_skeleton(source, path, band=band)
    if suf in (".ftlh", ".ftlx", ".tag", ".xhtml", ".zpt", ".sface", ".qweb", ".genshi"):
        return extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton(source, path, band=band)
    if suf in (".shexc", ".shexj", ".r2rml", ".rml", ".obda", ".doap", ".foaf", ".earl"):
        return extract_semweb_shexc_obda_r2rml_doap_skeleton(source, path, band=band)
    if suf in (".x10", ".upc", ".sac", ".dex", ".coarray", ".futhark"):
        return extract_hpc_x10_upc_sac_dex_skeleton(source, path, band=band)
    if suf in (".rddl", ".smc", ".jani", ".fsm", ".alloy", ".pluscal"):
        return extract_rddl_smc_jani_fsm_model_skeleton(source, path, band=band)
    if suf in (".dox", ".doxyfile", ".doxygen", ".alda", ".kern", ".hum", ".sonicpi"):
        return extract_doxygen_alda_kern_music_skeleton(source, path, band=band)
    if suf in (".scons", ".wscript", ".taskfile", ".nant", ".cake", ".ldr", ".mpd", ".bsh"):
        return extract_cake_nant_scons_ldraw_bsh_skeleton(source, path, band=band)
    if suf in (".cds", ".bdef", ".ddls", ".dcls", ".ddlx", ".srvd"):
        return extract_sap_cds_bdef_ddls_rap_skeleton(source, path, band=band)
    if suf in (".cspm", ".fdr", ".fsp", ".lts", ".lotos", ".cadp"):
        return extract_csp_fsp_lts_process_algebra_skeleton(source, path, band=band)
    if suf in (".ecf", ".lpk", ".vbp", ".vbg", ".pbp", ".pbf"):
        return extract_eiffel_lazarus_vb6_proj_skeleton(source, path, band=band)
    if suf in (".litcoffee", ".cjsx", ".iced", ".gren", ".effekt", ".lsc"):
        return extract_litcoffee_cjsx_gren_effekt_skeleton(source, path, band=band)
    if suf in (".bmx", ".pbi", ".mx2", ".cxs", ".oz"):
        return extract_blitzmax_purebasic_monkey2_oz_skeleton(source, path, band=band)
    if suf in (".nrx", ".netrexx", ".oorexx", ".fgl", ".per", ".proc", ".cntl", ".alc"):
        return extract_rexx_fgl_jcl_proc_mainframe_skeleton(source, path, band=band)
    if suf in (".cm", ".fun", ".cakeml", ".mlton", ".polyml", ".nir", ".vho", ".vht"):
        return extract_sml_cm_cakeml_vhdl_sim_skeleton(source, path, band=band)
    if suf in (".nuxmv", ".fstar", ".idris", ".dtmc", ".ctmc", ".pta", ".ta", ".castep", ".cell", ".vcml"):
        return extract_nuxmv_ta_castep_vcml_formal_sci_skeleton(source, path, band=band)
    if suf in (".otio", ".ale", ".ccc", ".sbe", ".csa", ".usi", ".jgf", ".gedcom", ".gramps"):
        return extract_otio_ale_sbe_jgf_vfx_schema_skeleton(source, path, band=band)
    if suf in (".fp-lib-table", ".sym-lib-table", ".quadlet", ".volume", ".procmailrc", ".psqlrc", ".curlrc", ".wgetrc", ".gemrc", ".pypirc", ".meta4", ".metalink"):
        return extract_kicad_table_quadlet_metalink_rc_skeleton(source, path, band=band)
    if suf in (".amaranth", ".nmigen", ".migen", ".myhdl", ".clash", ".lava", ".hardcaml", ".spark"):
        return extract_pyhdl_clash_hardcaml_spark_skeleton(source, path, band=band)
    if suf in (".ur", ".urs", ".ecl", ".dlv", ".links", ".pakcs", ".frank", ".alice"):
        return extract_urweb_ecl_dlv_links_logic_skeleton(source, path, band=band)
    if suf in (".gdnlib", ".gdns", ".escn", ".yyp", ".hxsl", ".as3", ".monkey", ".monkey2", ".cerberus"):
        return extract_godot_gdn_yyp_hxsl_game_skeleton(source, path, band=band)
    if suf in (".ridl", ".widl", ".xidl", ".cda", ".fhir", ".ocil", ".oas", ".edql", ".cyjs", ".sioc", ".xpath"):
        return extract_ridl_widl_cda_ocil_idl_xml_skeleton(source, path, band=band)
    if suf in (".mkfile", ".gnumakefile", ".amm", ".jake", ".fake", ".mage", ".xstate", ".nickel", ".hare", ".ponyc", ".cone", ".c3t"):
        return extract_mkfile_amm_jake_xstate_build_skeleton(source, path, band=band)
    if suf in (".pyproj", ".njsproj", ".esproj", ".shproj", ".dcproj", ".dtproj", ".rptproj", ".dbproj", ".ccproj", ".nfproj", ".ilproj"):
        return extract_vs_polyglot_msbuild_proj_skeleton(source, path, band=band)
    if suf in (".atg", ".g2", ".ocamllex", ".ocamlyacc", ".tablegen", ".citrus"):
        return extract_cocor_atg_tablegen_grammar_skeleton(source, path, band=band)
    if suf in (".hsp", ".hspice", ".spectre", ".ltspice", ".liberty", ".silice", ".balsa", ".handelc", ".xsvf"):
        return extract_hspice_liberty_silice_eda_skeleton(source, path, band=band)
    if suf in (".tbd", ".msl", ".pkrvars", ".blazerc", ".eslintignore", ".prettierignore", ".helmignore"):
        return extract_apple_tbd_msl_pkrvars_cfg_skeleton(source, path, band=band)
    if suf in (".eam", ".meam", ".reax", ".tersoff", ".nwchem", ".psi4", ".molpro", ".gau", ".dalton", ".adf", ".fleur"):
        return extract_md_forcefield_qchem_deck_skeleton(source, path, band=band)
    if suf in (".master", ".jsf", ".lzx", ".inx", ".isl", ".isp", ".osascript", ".jxa", ".osa"):
        return extract_aspnet_master_inx_isl_jxa_skeleton(source, path, band=band)
    if suf in (".ntriples", ".nquads", ".rdfxml", ".turtle", ".owl2", ".pddl2"):
        return extract_semweb_rdfxml_turtle_owl2_skeleton(source, path, band=band)
    if suf in (".isa", ".aarch64", ".msp430", ".baksmali", ".systemc", ".vla", ".ger"):
        return extract_gem5_isa_aarch64_baksmali_hdl_skeleton(source, path, band=band)
    if suf in (".dtrace", ".kprobe", ".bpf", ".trc", ".vtm", ".elk", ".exciting", ".wien2k", ".vcell"):
        return extract_dtrace_vtk_trc_lapw_sci_skeleton(source, path, band=band)
    if suf in (".spin", ".gdmo", ".postscript", ".metapost", ".reason", ".fsharp", ".hylang", ".fortress", ".halide", ".taco"):
        return extract_spin_gdmo_postscript_alt_lang_skeleton(source, path, band=band)
    if suf in (".tt", ".ttinclude", ".t4", ".edmx", ".xamlx", ".ruleset", ".globalconfig", ".dotsettings", ".svc"):
        return extract_dotnet_t4_edmx_ruleset_skeleton(source, path, band=band)
    if suf in (".bbx", ".cbx", ".lbx", ".dbx", ".ist"):
        return extract_biblatex_bbx_cbx_lbx_skeleton(source, path, band=band)
    if suf in (".aura", ".vf", ".design", ".tokens", ".wsdl2", ".xsd2", ".xsl2", ".relaxng"):
        return extract_salesforce_aura_vf_relaxng_skeleton(source, path, band=band)
    if suf in (".drawio", ".excalidraw", ".dia", ".fig", ".xfig", ".vrscene", ".mitsuba", ".xbm"):
        return extract_drawio_excalidraw_vrscene_diag_skeleton(source, path, band=band)
    if suf in (".dmm", ".craft", ".sfs", ".menudef", ".kos", ".pawn", ".denizen", ".uncrustify", ".astylerc", ".gitmodules", ".codeowners"):
        return extract_dmm_craft_menudef_uncrustify_cfg_skeleton(source, path, band=band)
    if suf in (".mos", ".om", ".aadl", ".emv2", ".ssd", ".ssp", ".eif", ".ace"):
        return extract_modelica_aadl_ssp_eiffel_skeleton(source, path, band=band)
    if suf in (".lalrpop", ".parol", ".x", ".grm", ".syn", ".fspec"):
        return extract_lalrpop_parol_alex_grammar_skeleton(source, path, band=band)
    if suf in (".thf", ".tff", ".dfg", ".spass", ".zimpl", ".osil", ".flatzinc", ".qbf", ".wbo", ".elf", ".gobra", ".acsl", ".jml", ".run"):
        return extract_tptp_zimpl_gobra_formal_skeleton(source, path, band=band)
    if suf in (".kick", ".kickasm", ".sjasm", ".wla", ".tass", ".pasmo", ".xa", ".zasm", ".65s", ".a86", ".uxntal", ".gforth", ".pforth", ".mecrisp", ".amforth", ".cforth", ".eforth", ".retro"):
        return extract_retro_asm_uxntal_forth_skeleton(source, path, band=band)
    if suf in (".symbols", ".shlibs", ".maintscript", ".lintian-overrides", ".postrm", ".preinst", ".gschema", ".gresource", ".gtkrc", ".copyright", ".watch", ".templates", ".conffiles", ".manpages"):
        return extract_debian_pkg_gnome_schema_skeleton(source, path, band=band)
    if suf in (".eblif", ".irsim", ".dru", ".cam", ".scr", ".ext", ".x_t", ".sat", ".exc", ".gtp", ".gbp"):
        return extract_eda_vlsi_eblif_cad_skeleton(source, path, band=band)
    if suf in (".stk", ".str", ".gam", ".mop", ".mopac", ".pwscf"):
        return extract_bio_stockholm_charmm_qchem_skeleton(source, path, band=band)
    if suf in (".rfxchain", ".reapermenu", ".reapertheme", ".sal", ".grap", ".soelim", ".info"):
        return extract_reaper_sal_troff_info_skeleton(source, path, band=band)
    if suf in (".xinetd", ".inetd", ".inittab", ".exports", ".syslog", ".mbsyncrc", ".offlineimaprc", ".fetchmailrc", ".irbrc", ".pryrc", ".rspec", ".stylelintrc", ".profile"):
        return extract_unix_xinetd_rc_daemon_skeleton(source, path, band=band)
    if suf in (".tads", ".moo", ".mush", ".angelscript", ".squirrel", ".renpy", ".why3", ".lean4", ".verus", ".creusot", ".prusti", ".kani", ".daf"):
        return extract_if_tads_game_formal_alias_skeleton(source, path, band=band)
    if suf in (".kv", ".kv3", ".qci", ".vdata", ".vpost", ".vtex", ".cvarinfo", ".keyconf", ".lockdefs", ".terrain", ".voxeldef", ".trnslate"):
        return extract_valve_kv3_gzdoom_mod_skeleton(source, path, band=band)
    if suf in (".jasm", ".jcod", ".krakatau", ".pasm", ".imc", ".nxc", ".nqc", ".nbc"):
        return extract_jvm_jasm_parrot_nxc_skeleton(source, path, band=band)
    if suf in (".bgpd", ".ospfd", ".knot", ".lighttpd", ".httpd", ".apache", ".varnish", ".rspamd", ".clamd", ".freshclam", ".opendkim", ".amavis", ".sendmail", ".spamassassin"):
        return extract_routing_httpd_mail_infra_skeleton(source, path, band=band)
    if suf in (".rpmmacros", ".specfile", ".copr", ".cloud-config", ".autoinst", ".webmanifest", ".appcache", ".asx", ".wpl", ".idx"):
        return extract_rpm_provisioning_manifest_skeleton(source, path, band=band)
    if suf in (".obs", ".nav", ".metar", ".taf", ".synop", ".ros"):
        return extract_rinex_geodesy_metar_skeleton(source, path, band=band)
    if suf in (".pine", ".mq4", ".mq5", ".mqh", ".mql", ".afl", ".easylanguage", ".ela", ".els", ".thinkscript"):
        return extract_quant_pine_mql_afl_skeleton(source, path, band=band)
    if suf in (".kmn", ".kps", ".kvks", ".keylayout", ".klc", ".kbd", ".xkb", ".xmodmap", ".xcompose", ".kmap", ".terminfo", ".termcap", ".ti", ".dircolors", ".itermcolors"):
        return extract_keyboard_xkb_terminfo_skeleton(source, path, band=band)
    if suf in (".conky", ".conkyrc", ".fvwm", ".fvwm2rc", ".jwm", ".jwmrc", ".hyprland", ".sway", ".niri", ".sxhkd", ".polybar", ".rofi", ".wofi", ".waybar", ".dunst", ".kitty", ".alacritty", ".wezterm"):
        return extract_wayland_wm_conky_desktop_skeleton(source, path, band=band)
    if suf in (".xpp", ".xpo", ".axpp", ".cal", ".timedot", ".timeclock", ".prices", ".price", ".gld", ".lcf", ".dld", ".gal", ".pal"):
        return extract_xpp_pta_linker_script_skeleton(source, path, band=band)
    if suf in (".vhdr", ".vmrk", ".agp", ".psl", ".lav", ".domtbl", ".afg", ".srx", ".gdl", ".sex", ".swarp", ".scamp", ".psfex"):
        return extract_bio_neuro_astro_spec_skeleton(source, path, band=band)
    if suf in (".vsixmanifest", ".vstemplate", ".snippet", ".dgml", ".cd", ".asax", ".asa", ".skin", ".browser", ".htc"):
        return extract_vsix_dgml_aspnet_xml_skeleton(source, path, band=band)
    if suf in (".fbd", ".frd", ".pvtu", ".pvtp", ".pvts", ".smesh", ".case", ".nastran", ".abaqus", ".dyna", ".pch", ".blockmeshdict", ".snappyhexmeshdict", ".controldict", ".fvschemes", ".fvsolution"):
        return extract_fem_openfoam_pvtk_skeleton(source, path, band=band)
    if suf in (".tick", ".kapacitor", ".painless", ".kusto", ".xmla", ".malloynb", ".rel", ".pbip", ".pbir", ".elastic", ".solr"):
        return extract_tick_painless_bi_query_skeleton(source, path, band=band)
    if suf in (".sva", ".twr", ".twx", ".ddf", ".cdf", ".wsh", ".rbt"):
        return extract_sva_fpga_timing_ddf_skeleton(source, path, band=band)
    if suf in (".chuck", ".supercollider", ".lilypond", ".dsr", ".dob", ".pag", ".dca", ".vbe"):
        return extract_music_dsl_vb_designer_skeleton(source, path, band=band)
    if suf in (".ma", ".ies", ".ldt", ".eulumdat", ".vta", ".iqe", ".nff", ".vismat", ".vrmat", ".lws"):
        return extract_maya_ies_3d_ascii_skeleton(source, path, band=band)
    if suf in (".maxima", ".maple", ".mathematica", ".singular", ".fricas", ".cadabra", ".gss", ".gauss", ".spss", ".stata", ".eviews", ".sagews", ".mws"):
        return extract_cas_maxima_gauss_spss_skeleton(source, path, band=band)
    if suf in (".sgml", ".sgm", ".s1000d", ".bits", ".avpr", ".netconf", ".restconf", ".gnmi"):
        return extract_sgml_s1000d_avpr_skeleton(source, path, band=band)
    if suf in (".podfile", ".berksfile", ".cheffile", ".puppetfile", ".eyaml", ".hiera", ".inspec", ".kitchen", ".molecule", ".playbook", ".inventory", ".waypoint", ".vsconfig", ".xcbkptlist", ".xccheckout", ".xcworkspace", ".pbxuser", ".npmignore", ".hgignore", ".cvsignore", ".bzrignore", ".p4ignore", ".rgignore", ".fdignore", ".agignore", ".stignore"):
        return extract_devops_iac_ignore_xcode_skeleton(source, path, band=band)
    if suf in (".natural", ".nsl", ".nsd", ".focus", ".focexec", ".ispf", ".pco", ".sqb", ".exec", ".tspl", ".cpcl", ".lftp", ".rclone"):
        return extract_mainframe_natural_label_dsl_skeleton(source, path, band=band)
    if suf in (".nlogo", ".nlogo3d", ".netlogo", ".gaml", ".gama", ".idf", ".epw", ".ddy", ".gbxml", ".xcos"):
        return extract_netlogo_gaml_energyplus_skeleton(source, path, band=band)
    if suf in (".sb", ".sandbox", ".mobileconfig", ".entitlement", ".coraza", ".crs", ".waf", ".tomoyo", ".smack", ".arptables"):
        return extract_seatbelt_sandbox_mobileconfig_skeleton(source, path, band=band)
    if suf in (".jakt", ".ante", ".zir", ".gle", ".yorick", ".logo", ".lgo", ".bds", ".asymptote", ".pstricks"):
        return extract_jakt_ante_zir_gle_skeleton(source, path, band=band)
    if suf in (".fastfile", ".appfile", ".matchfile", ".gymfile", ".scanfile", ".deliverfile", ".snapfile", ".pluginfile", ".rakefile", ".gemfile", ".guardfile", ".capfile", ".thorfile", ".snakefile", ".nextflow", ".mlproject", ".pipfile", ".buildfile", ".composefile"):
        return extract_fastlane_rake_snake_mlproj_skeleton(source, path, band=band)
    if suf in (".xmp", ".tm", ".metakernel", ".kvn", ".ndm", ".skos", ".xcal", ".xcard", ".icalendar", ".ifb"):
        return extract_xmp_spice_kvn_skos_skeleton(source, path, band=band)
    if suf in (".collection", ".atlas", ".gui", ".gui_script", ".render_script", ".script_api", ".fp", ".vp", ".tilemap", ".tilesource", ".display_profiles", ".gamepads", ".input_binding", ".render", ".sprite", ".particlefx", ".collisionobject", ".factory", ".collectionfactory", ".collectionproxy"):
        return extract_defold_engine_proto_script_skeleton(source, path, band=band)
    if suf in (".ard", ".lem", ".essence", ".eprime", ".btor", ".btor2", ".ttgir", ".ced", ".drn", ".jprf"):
        return extract_formal_arend_lem_btor_essence_skeleton(source, path, band=band)
    if suf in (".uxml", ".tss", ".shadersubgraph", ".playable", ".spriteatlas", ".shadervariants", ".lighting", ".rendertexture", ".physicmaterial", ".physicsmaterial2d", ".mixer", ".overridecontroller", ".guiskin", ".fontsettings", ".terrainlayer", ".signal", ".timeline", ".vfx", ".gdshaderinc", ".glslinc"):
        return extract_unity_uxml_timeline_shaderinc_skeleton(source, path, band=band)
    if suf in (".rmf", ".prt", ".pda", ".af", ".xr", ".s6p", ".s8p", ".sgdc", ".ldac", ".elmer"):
        return extract_idtech_rf_sgdc_elmer_skeleton(source, path, band=band)
    if suf in (".procfile", ".snyk", ".coredns", ".dnsmasq", ".ntpd", ".ptp4l", ".gpsd", ".limits", ".nsswitch", ".dracut", ".refind", ".multipath", ".sepa", ".bazelignore", ".stylelintignore", ".cfignore", ".gcloudignore", ".vercelignore", ".slugignore", ".ebignore"):
        return extract_cloud_procfile_coredns_snyk_sys_skeleton(source, path, band=band)
    if suf in (".xodr", ".xosc", ".wbt", ".argos", ".htr", ".vsk"):
        return extract_asam_opendrive_webots_argos_skeleton(source, path, band=band)
    if suf in (".sublime-syntax", ".sublime-build", ".sublime-project", ".sublime-keymap", ".sublime-settings", ".sublime-snippet", ".sublime-completions", ".tmlanguage", ".tmtheme", ".tmpreferences", ".tmsnippet", ".vscodeignore", ".code-workspace", ".code-snippets"):
        return extract_sublime_textmate_vscode_ws_skeleton(source, path, band=band)
    if suf in (".iml", ".ipr", ".iws", ".project", ".factorypath", ".prefs", ".xcsettings", ".xccolortheme", ".dvtcolortheme", ".idekeybindings", ".webloc", ".hocr", ".bookmap"):
        return extract_intellij_eclipse_xcode_hocr_skeleton(source, path, band=band)
    if suf in (".xise", ".cprj", ".csolution", ".uvoptx", ".eww", ".lht", ".qsch", ".kicad_prl", ".titxt"):
        return extract_eda_xilinx_cmsis_lihata_skeleton(source, path, band=band)
    if suf in (".gendsp", ".maxhelp", ".carxp", ".aup", ".h2song", ".h2drumkit", ".h2pattern", ".xmz", ".kx"):
        return extract_daw_gendsp_carla_hydrogen_skeleton(source, path, band=band)
    if suf in (".natvis", ".natstepfilter", ".idc", ".rz", ".wds", ".yaral", ".tm7", ".wazuh"):
        return extract_natvis_idc_yaral_re_dbg_skeleton(source, path, band=band)
    if suf in (".ktr", ".kjb", ".dtsx", ".twb", ".tds", ".bpel", ".wsbpel", ".traceql"):
        return extract_kettle_tableau_bpel_traceql_skeleton(source, path, band=band)
    if suf in (".qpt", ".tldraw", ".tilejson", ".osp", ".3dtiles", ".bgeo", ".hda"):
        return extract_qgis_tldraw_tilejson_vfx_skeleton(source, path, band=band)
    if suf in (".icd", ".fom", ".omd", ".uorb", ".pdx"):
        return extract_iec61850_hla_uorb_industrial_skeleton(source, path, band=band)
    if suf in (".xasm", ".meep", ".mpb"):
        return extract_xasm_meep_mpb_quantum_em_skeleton(source, path, band=band)
    if suf in (".mjml", ".browserslistrc", ".browserslist", ".swcrc", ".postcssrc", ".importmap", ".pnpmfile", ".nvmrc", ".node-version", ".ruby-version", ".python-version", ".java-version", ".go-version"):
        return extract_mjml_web_toolchain_config_skeleton(source, path, band=band)
    if suf in (".xcprivacy", ".xctestplan", ".intentdefinition", ".xcdatamodel", ".xcmappingmodel", ".xctemplate", ".r8", ".rsh"):
        return extract_apple_xcprivacy_testplan_rsh_skeleton(source, path, band=band)
    if suf in (".gpml", ".kgml", ".ucinet", ".vna", ".eda", ".noa", ".rsf"):
        return extract_biopath_gpml_kgml_rsf_skeleton(source, path, band=band)
    if suf in (".wapproj", ".trx", ".testsettings", ".rproj", ".xproj", ".kproj", ".stylecop", ".msbuildproj", ".deployproj", ".smproj", ".ghostdoc"):
        return extract_vs_wapproj_trx_rproj_skeleton(source, path, band=band)
    if suf in (".curaprofile", ".fff", ".prusa", ".bambu", ".build123d", ".fas"):
        return extract_slicer_cura_fff_cad_skeleton(source, path, band=band)
    if suf in (".xtext", ".mwe2", ".xcore", ".sysml", ".reqif", ".egl", ".emg", ".flock", ".odesign", ".sirius", ".oml", ".ssv", ".xforms"):
        return extract_xtext_mwe2_sysml_reqif_skeleton(source, path, band=band)
    if suf in (".kcfg", ".kcfgc", ".knsrc", ".notifyrc", ".hwdb", ".binfmt", ".modules-load"):
        return extract_kde_kcfg_notify_hwdb_skeleton(source, path, band=band)
    if suf in (".jspf", ".kte", ".qute", ".pebble", ".facelets", ".jpql", ".jad"):
        return extract_jvm_jspf_kte_qute_jad_skeleton(source, path, band=band)
    if suf in (".lyx", ".jmd", ".snw", ".pweave", ".dokuwiki", ".twiki", ".tiki", ".csljson", ".biblatex", ".xmcd"):
        return extract_lyx_jmd_sweave_wiki_skeleton(source, path, band=band)
    if suf in (".qh", ".con", ".fomod", ".modinfo", ".decaldef", ".vscript", ".lscripts"):
        return extract_quakec_con_fomod_decaldef_skeleton(source, path, band=band)
    if suf in (".pnml", ".lola", ".tpn", ".ndr", ".tina", ".epml"):
        return extract_petri_pnml_lola_tina_epml_skeleton(source, path, band=band)
    if suf in (".rptdesign", ".rptlibrary", ".fop", ".jdo", ".item"):
        return extract_birt_fop_jdo_talend_xml_skeleton(source, path, band=band)
    if suf in (".fnt", ".bmfont", ".gpl", ".soc", ".ctf", ".kpl"):
        return extract_bmfont_gimp_palette_ctf_skeleton(source, path, band=band)
    if suf in (".bmm", ".mmi", ".jlink", ".jflash", ".mxproject", ".fragment", ".ti-txt"):
        return extract_fpga_bmm_mmi_jlink_mxproject_skeleton(source, path, band=band)
    if suf in (
        ".nycrc", ".mocharc", ".jestrc", ".phpcs", ".checkstyle", ".pmd", ".spotbugs", ".findbugs",
        ".sonar-project", ".cirrus", ".bitrise", ".codemagic", ".renovate", ".dependabot", ".codecov",
        ".url", ".mfl", ".adm",
    ):
        return extract_ci_linter_nycrc_url_adm_skeleton(source, path, band=band)
    if suf in (".cfm", ".cfc", ".cfml", ".cfs", ".lucee", ".cfscript", ".cfconfig"):
        return extract_cfml_component_skeleton(source, path, band=band)
    if suf in (".mel", ".mcr", ".msx", ".maxscript", ".shelves"):
        return extract_mel_macro_skeleton(source, path, band=band)
    if suf in (".gmi", ".gemtext", ".txi", ".tiddlywiki", ".twee3", ".owlx"):
        return extract_gemtext_texinfo_skeleton(source, path, band=band)
    if suf in (
        ".gohtml", ".gotext", ".blazor", ".shtml", ".dhtml", ".jhtml",
        ".thtml", ".vsl", ".ftl2", ".fsscript", ".install", ".hpack",
    ):
        return extract_gohtml_install_skeleton(source, path, band=band)
    if suf in (
        ".mcf", ".pctl", ".rodin", ".bpo", ".bpr", ".gxl", ".eqntott",
        ".ipe", ".asyncapi", ".candump", ".ers", ".e00", ".bna",
    ):
        return extract_formal_gxl_ipe_skeleton(source, path, band=band)
    if suf in (".dio", ".notation", ".uml2", ".sbgn", ".cx", ".cx2", ".vcg", ".xgml", ".xu", ".emx", ".epx"):
        return extract_diagram_papyrus_sbgn_skeleton(source, path, band=band)
    if suf in (".clo", ".fd", ".lco", ".mkii", ".tkz", ".gplt", ".grace"):
        return extract_tex_clo_fd_tikz_skeleton(source, path, band=band)
    if suf in (".dialogue", ".aslx", ".import", ".rpym", ".i6", ".overridecontroller", ".physicmaterial"):
        return extract_godot_dialogue_aslx_skeleton(source, path, band=band)
    if suf in (".mar", ".m32", ".bliss", ".mms", ".cld", ".apls", ".ijt"):
        return extract_vax_macro32_bliss_apl_skeleton(source, path, band=band)
    if suf in (".vhost", ".aliases", ".firewalld", ".envoy", ".traefik", ".qmail", ".xrdml", ".fcf"):
        return extract_vhost_proxy_xrdml_skeleton(source, path, band=band)
    if suf in (".scrbl", ".rhombus", ".sxp"):
        return extract_scribble_rhombus_sxp_skeleton(source, path, band=band)
    if suf in (".sdf3", ".str2", ".statix", ".nabl2", ".nabl", ".spt", ".esv", ".rascal"):
        return extract_spoofax_rascal_skeleton(source, path, band=band)
    if suf in (".bicepparam", ".vsct", ".pkgdef", ".dproj", ".cbproj", ".groupproj", ".bdsproj", ".dsw"):
        return extract_bicepparam_vsct_delphi_skeleton(source, path, band=band)
    if suf in (".wesl", ".bh", ".modest", ".pgcl", ".pbes", ".lps", ".pnpro", ".gspn"):
        return extract_wesl_bh_modest_skeleton(source, path, band=band)
    if suf in (".pmml", ".xrff", ".exb", ".trs", ".kaf", ".wkt2", ".ecql", ".rust-toolchain", ".sdkmanrc", ".resolved"):
        return extract_pmml_wkt2_toolchain_skeleton(source, path, band=band)
    if suf in (
        ".asddls", ".asbdef", ".acds", ".hdbtable", ".hdbview", ".hdbprocedure",
        ".hdbcalculationview", ".xsjs", ".xsjslib", ".xsodata", ".hdiconfig", ".hdinamespace",
    ):
        return extract_sap_hana_abap_rap_skeleton(source, path, band=band)
    if suf in (".xcu", ".xcs", ".xcd", ".xba", ".xdl", ".sla", ".abw", ".icml", ".xliff2"):
        return extract_libreoffice_scribus_icml_skeleton(source, path, band=band)
    if suf in (".xsf", ".axsf", ".bxsf", ".hsd", ".g09", ".g16", ".mzid", ".mztab"):
        return extract_quantum_xsf_dftb_mzid_skeleton(source, path, band=band)
    if suf in (".ipc2581", ".d356", ".meas", ".tran", ".noise", ".stat"):
        return extract_eda_ipc2581_spice_skeleton(source, path, band=band)
    if suf in (
        ".journald", ".logind", ".timesyncd", ".coredump", ".strongswan",
        ".wireguard", ".kyverno", ".trivy", ".checkov", ".xoml", ".obojson",
    ):
        return extract_systemd_policy_xoml_skeleton(source, path, band=band)
    if suf in (".xrl", ".yrl", ".dtl"):
        return extract_erlang_leex_yecc_dtl_skeleton(source, path, band=band)
    if suf in (".ats", ".cats", ".clean", ".ob", ".i2", ".lcurry", ".fcurry", ".alp", ".fss", ".sa"):
        return extract_ats_clean_oberon_curry_skeleton(source, path, band=band)
    if suf in (".lxs", ".lxm", ".lxo", ".lux", ".ocs", ".kig", ".drgeo", ".fgeo", ".cdy"):
        return extract_luxrender_geometry_dsl_skeleton(source, path, band=band)
    if suf in (".mrbayes", ".paml", ".bpp", ".beast", ".iqtree", ".hmmer", ".tblout", ".domtblout", ".nbrf"):
        return extract_phylo_mrbayes_hmmer_skeleton(source, path, band=band)
    if suf in (
        ".icls", ".sublime-menu", ".sublime-commands", ".sublime-theme",
        ".sublime-macro", ".sublime-mousemap", ".jpdl", ".jbpm", ".emma", ".imsc", ".wmls",
    ):
        return extract_jetbrains_sublime_jpdl_skeleton(source, path, band=band)
    if suf in (".qmltypes", ".qmlproject", ".qmlmodule", ".qmldir", ".fbp", ".jxb", ".jaxws"):
        return extract_qml_meta_wxfb_skeleton(source, path, band=band)
    if suf in (".repo", ".ign", ".comps", ".mirrorlist", ".sources", ".list", ".thumbnailer"):
        return extract_distro_repo_ignition_skeleton(source, path, band=band)
    if suf in (
        ".pi", ".picat", ".bsq", ".bosque", ".c2", ".c2i", ".jdn",
        ".ns", ".newspeak", ".chaiscript", ".gravity", ".ioke", ".tonel", ".mrb",
    ):
        return extract_picat_bosque_c2_tonel_skeleton(source, path, band=band)
    if suf in (
        ".sconstruct", ".sconscript", ".bjam", ".tup", ".shellcheckrc", ".hadolint",
        ".commitlintrc", ".lintstagedrc", ".releaserc", ".markdownlint", ".bandit", ".pydocstyle",
    ):
        return extract_scons_bjam_tup_lint_skeleton(source, path, band=band)
    if suf in (".das", ".dmr", ".thredds", ".premis", ".eac", ".nlm", ".pubmed", ".blq", ".otl"):
        return extract_opendap_premis_archival_skeleton(source, path, band=band)
    if suf in (".xmap", ".xconf", ".xsp", ".wsdd", ".wddx", ".faces", ".taglib", ".struts", ".portlet", ".xreg"):
        return extract_cocoon_wsdd_faces_xml_skeleton(source, path, band=band)
    if suf in (
        ".vrl", ".logstash", ".fluentbit", ".supervisord", ".nagios", ".icinga",
        ".zabbix", ".alfa", ".scap", ".sbom", ".taxii",
    ):
        return extract_vrl_logstash_nagios_alfa_skeleton(source, path, band=band)
    if suf in (".saty", ".satyh", ".sile", ".myst", ".zim", ".kdev4", ".mrss", ".aria2", ".sfv", ".diz"):
        return extract_satysfi_sile_zim_pub_skeleton(source, path, band=band)
    if suf in (
        ".unicon", ".plm", ".algol", ".urbi", ".kona", ".ngn", ".false", ".fractran",
        ".thue", ".shakespeare", ".lols", ".unlambda", ".ook", ".malbolge",
    ):
        return extract_unicon_plm_algol_urbi_skeleton(source, path, band=band)
    if suf in (
        ".synth", ".rack", ".fms", ".tfi", ".sunvox", ".vstpreset", ".fxp",
        ".qpj", ".epsg", ".tm2", ".lyr", ".cpg", ".o5m",
    ):
        return extract_synth_patch_qpj_gis_skeleton(source, path, band=band)
    if suf in (".wxml", ".wxss", ".axml", ".acss", ".swan"):
        return extract_miniprogram_wxml_wxss_skeleton(source, path, band=band)
    if suf in (
        ".sru", ".srw", ".srd", ".srf", ".srm", ".sra", ".4fd",
        ".axclass", ".easytrieve", ".ezt", ".fob", ".fugr", ".clas", ".prog", ".skl",
    ):
        return extract_powerbuilder_abap_easytrieve_skeleton(source, path, band=band)
    if suf in (".nss", ".nwscript", ".lslp", ".adv3", ".rgss", ".bisurf"):
        return extract_nwscript_lslp_adv3_rgss_skeleton(source, path, band=band)
    if suf in (
        ".akn", ".akomantoso", ".legalxml", ".ruleml", ".swrl", ".rif",
        ".dxl", ".doors", ".eastadl", ".ixbrl", ".txf",
    ):
        return extract_akoma_ruleml_dxl_ixbrl_skeleton(source, path, band=band)
    if suf in (".kl", ".tc6", ".udt", ".fb", ".sfc", ".vcstool", ".eco", ".ect", ".etajs", ".velocity"):
        return extract_karel_plcopen_velocity_skeleton(source, path, band=band)
    if suf in (
        ".ksy", ".kaitai", ".txtpb", ".prototext", ".proto3", ".flatbuffers",
        ".hive", ".piglatin", ".pql", ".splunk",
    ):
        return extract_kaitai_txtpb_schema_skeleton(source, path, band=band)
    if suf in (".swiftinterface", ".pssc", ".dconf", ".nsis", ".pol", ".mobileprovision", ".appimage"):
        return extract_swiftiface_dconf_pssc_skeleton(source, path, band=band)
    if suf in (".jimple", ".shimple", ".grimp", ".baf", ".thir", ".stratego", ".sdf2"):
        return extract_soot_jimple_stratego_skeleton(source, path, band=band)
    if suf in (
        ".kak", ".rpmspec", ".cshrc", ".tcshrc", ".kshrc", ".spacemacs",
        ".formula", ".cask", ".scoop", ".choco", ".drv",
    ):
        return extract_kakoune_rpmspec_shellrc_skeleton(source, path, band=band)
    if suf in (
        ".opl", ".mosel", ".modelica", ".scilab", ".octave", ".npl",
        ".svtest", ".dmarc", ".dkim", ".sip", ".rtsp", ".diameter", ".yang-patch",
    ):
        return extract_opl_mosel_npl_telecom_skeleton(source, path, band=band)
    if suf in (".ino", ".lst", ".atstart", ".mplab", ".modules", ".ethers", ".networks", ".gai"):
        return extract_arduino_ino_embedded_skeleton(source, path, band=band)
    if suf in (".vfl", ".material", ".particle", ".script", ".scn"):
        return extract_vex_ogre_material_skeleton(source, path, band=band)
    if suf in (
        ".bff", ".fastbuild", ".premake", ".premake5", ".xmake", ".sharpmake",
        ".genie", ".easyconfig", ".sky", ".soong", ".kati", ".tilt", ".earth",
    ):
        return extract_fastbuild_easybuild_sky_skeleton(source, path, band=band)
    if suf in (
        ".cpt", ".gauge", ".side", ".tavern", ".venom", ".fitnesse",
        ".concordion", ".k6", ".insomnia", ".postman",
    ):
        return extract_gauge_tavern_venom_qa_skeleton(source, path, band=band)
    if suf in (
        ".latexmkrc", ".chktexrc", ".kilepr", ".bbl", ".glo", ".gls",
        ".ind", ".bcf", ".paj", ".openfoam", ".snappy",
    ):
        return extract_latexmk_pajek_openfoam_skeleton(source, path, band=band)
    if suf in (
        ".avs", ".avsi", ".vpy", ".dctl", ".fuse", ".jsfx-inc",
        ".reaconfig", ".reapreset", ".rpl", ".toc", ".elrc", ".mcc", ".ism", ".ismc",
    ):
        return extract_avisynth_dctl_jsfx_media_skeleton(source, path, band=band)
    if suf in (
        ".inko", ".fan", ".fantom", ".boo", ".cobra", ".nemerle",
        ".gosu", ".gsx", ".felix", ".umka", ".cyber", ".beef", ".cxy", ".frege", ".bl",
    ):
        return extract_inko_fantom_umka_cyber_skeleton(source, path, band=band)
    if suf in (
        ".win", ".pw2wan", ".plumed", ".colvars", ".madx", ".elegant", ".lte",
        ".lhe", ".slha", ".hepmc", ".ferret", ".jnl", ".fluka", ".geant4", ".warpx", ".smilei",
    ):
        return extract_wannier_plumed_madx_physics_skeleton(source, path, band=band)
    if suf in (
        ".gerbil", ".guile", ".chez", ".chicken", ".gambit", ".bigloo", ".r5rs", ".r6rs", ".r7rs",
        ".aes", ".sophia", ".aleo", ".clarity", ".cadence", ".ligo", ".religo", ".michelson", ".tealish", ".marlowe", ".plutus",
    ):
        return extract_scheme_aleo_sophia_contract_skeleton(source, path, band=band)
    if suf in (
        ".devfile", ".kustomization", ".buildspec", ".appspec", ".cloudbuild", ".compose",
        ".wrangler", ".serverless", ".kong", ".apisix", ".krakend", ".boundary", ".cfengine",
    ):
        return extract_cloud_devfile_ci_spec_skeleton(source, path, band=band)
    if suf in (".dix", ".metadix", ".t1x", ".t2x", ".t3x", ".rtx", ".lsx", ".acx", ".cg3", ".rlx"):
        return extract_apertium_cg3_nlp_skeleton(source, path, band=band)
    if suf in (
        ".tdl", ".hpsg", ".lfg", ".amr", ".mrg", ".psd", ".ccg",
        ".conll09", ".conll2003", ".elan", ".chat", ".hfst", ".att",
    ):
        return extract_hpsg_tdl_amr_treebank_skeleton(source, path, band=band)
    if suf in (
        ".lime", ".nmml", ".qsrc", ".kag", ".nscripter", ".onscripter",
        ".quickbms", ".uhtmanifest", ".tw3", ".twine", ".ink2", ".yarn2",
    ):
        return extract_openfl_lime_qsp_quickbms_skeleton(source, path, band=band)
    if suf in (
        ".a09", ".asm65", ".s51", ".z80a", ".neato", ".circo",
        ".fdp", ".sfdp", ".twopi", ".texmacs", ".freemind", ".swiftmt",
    ):
        return extract_retro_asm_graphviz_texmacs_skeleton(source, path, band=band)
    if suf in (
        ".gqls", ".cqlsh", ".liquibase", ".flyway", ".alembic", ".knex",
        ".dbt", ".powerquery", ".bdg", ".tped", ".tfam", ".vcf4", ".xds",
    ):
        return extract_gqls_powerquery_bio_xds_skeleton(source, path, band=band)
    if suf in (".ql", ".qll", ".qls", ".qlref", ".qhelp", ".qlpack", ".osq"):
        return extract_codeql_osquery_skeleton(source, path, band=band)
    if suf in (
        ".tcpou", ".tcgvl", ".tcdut", ".tcitf", ".tcio", ".tcapp", ".tcproj", ".tsproj",
        ".plcxml", ".tcvis", ".tcmethod", ".tcprop", ".tcact", ".tcglobal", ".tcget", ".tcset", ".tctto",
    ):
        return extract_twincat_plcopen_skeleton(source, path, band=band)
    if suf in (
        ".edp", ".idp", ".comm", ".cpkg5", ".cpkg", ".mgm", ".cgx", ".ccx",
        ".ufl", ".macaulay2", ".tst", ".input", ".freefem", ".calculix", ".aster", ".cocoa",
    ):
        return extract_freefem_cas_skeleton(source, path, band=band)
    if suf in (
        ".jass", ".vjass", ".zinc", ".wurst", ".galaxy", ".bolt", ".tdn",
        ".nbtdoc", ".sqs", ".sc2bank", ".trident", ".byond",
    ):
        return extract_jass_wurst_game_skeleton(source, path, band=band)
    if suf in (
        ".cmm", ".kind", ".kind2", ".fr", ".logica", ".malloysql", ".core",
        ".hcr", ".flambda", ".minizinc", ".ballerina", ".kics2",
    ):
        return extract_cmm_kind_frege_logica_skeleton(source, path, band=band)
    if suf in (".gmn", ".guido", ".mck", ".mucom", ".amk", ".ald", ".famistudio", ".dnm", ".furnace"):
        return extract_guido_mml_tracker_skeleton(source, path, band=band)
    if suf in (
        ".parset", ".skymodel", ".bbs", ".lsm", ".crtf", ".sclk", ".nnw",
        ".kepler", ".aips", ".gildas", ".greg", ".clic", ".miriad", ".parseltongue",
    ):
        return extract_lofar_spice_radio_astro_skeleton(source, path, band=band)
    if suf in (
        ".mfsim", ".tdis", ".npf", ".ic", ".chd", ".riv", ".ghb",
        ".rcha", ".evta", ".ims", ".oc", ".swn", ".pcg", ".nwt",
    ):
        return extract_modflow_swan_hydro_skeleton(source, path, band=band)
    if suf in (".raddict", ".asddlsx", ".asfc", ".auradoc", ".bnddir", ".pnlgrp", ".mnucmd", ".cim", ".lwc"):
        return extract_telecom_radius_enterprise_skeleton(source, path, band=band)
    if suf in (
        ".ws", ".snusp", ".arnoldc", ".cow", ".ski", ".iota", ".jot",
        ".kfd", ".melfa", ".mb4", ".mb5", ".pg",
    ):
        return extract_esoteric_robotics_skeleton(source, path, band=band)
    if suf in (".catala_en", ".catala_fr", ".catala_pl", ".cto", ".ergo", ".tem", ".quickfix"):
        return extract_catala_concerto_ergo_skeleton(source, path, band=band)
    if suf in (".adl", ".adls", ".adlt", ".oet", ".opt", ".kerml", ".ocl", ".emof", ".mig"):
        return extract_openehr_kerml_ocl_skeleton(source, path, band=band)
    if suf in (".qvs", ".view", ".model", ".explore", ".dashboard", ".rpf", ".oxh"):
        return extract_qlik_lookml_econ_skeleton(source, path, band=band)
    if suf in (".xs", ".bld", ".rov", ".mex", ".pinmux", ".pincfg", ".cgen", ".mc3"):
        return extract_ti_xdc_mcuxpresso_skeleton(source, path, band=band)
    if suf in (".dg", ".nani", ".hug", ".dendry", ".squiffy", ".ags", ".choicescript", ".dialog", ".lpmud"):
        return extract_dialog_naninovel_if_skeleton(source, path, band=band)
    if suf in (".setting", ".vcc", ".oso", ".slo"):
        return extract_fusion_vfx_macro_skeleton(source, path, band=band)
    if suf in (".plpgsql", ".pck", ".mson", ".bop", ".asam"):
        return extract_plpgsql_mson_bebop_skeleton(source, path, band=band)
    if suf in (".ctest", ".cpack", ".vloga", ".crg", ".pkg", ".ebd"):
        return extract_ctest_vloga_ibis_skeleton(source, path, band=band)
    if suf in (".flf", ".tlf", ".svgbob", ".spmd"):
        return extract_figlet_svgbob_spmd_skeleton(source, path, band=band)
    if suf in (".src", ".flowgraph"):
        return extract_kuka_src_flowgraph_skeleton(source, path, band=band)
    if suf in (".bsl", ".os"):
        return extract_bsl_onescript_skeleton(source, path, band=band)
    if suf in (".wy", ".wenyan", ".nako3", ".nako", ".kum", ".kumir"):
        return extract_wenyan_nadeshiko_kumir_skeleton(source, path, band=band)
    if suf in (".futil", ".calyx", ".llhd", ".bs", ".bvi", ".qdf"):
        return extract_calyx_llhd_bluespec_skeleton(source, path, band=band)
    if suf in ("._hs", ".hyperscript", ".lasso", ".kitten", ".nls", ".portfile"):
        return extract_hyperscript_lasso_netlogo_skeleton(source, path, band=band)
    if suf in (".pwi", ".pwo", ".abi", ".tdb", ".atp", ".n2t", ".gen", ".klist", ".nnkp"):
        return extract_qe_abinit_gromacs_db_skeleton(source, path, band=band)
    if suf in (".nse", ".nasl", ".cna", ".malleable"):
        return extract_nmap_nse_nasl_cna_skeleton(source, path, band=band)
    if suf in (".mlr", ".miller", ".osh", ".xonsh", ".nawk", ".vifm", ".vd", ".vdj"):
        return extract_miller_oils_xonsh_skeleton(source, path, band=band)
    if suf in (".dsl", ".dslr", ".rf", ".mvel", ".spel", ".ognl", ".jexl", ".flr", ".flora", ".clips"):
        return extract_drools_mvel_flora_rules_skeleton(source, path, band=band)
    if suf in (".sparksql", ".impala", ".fql", ".sumo", ".trix", ".pr", ".sua", ".notam", ".a653", ".a429", ".afdx"):
        return extract_sparksql_fql_sdlpr_skeleton(source, path, band=band)
    if suf in (".nwctxt", ".onsong", ".opensong", ".jcrd", ".bmw", ".helm", ".surge", ".drumkit", ".hydrogen"):
        return extract_music_synth_patch_dsl_skeleton(source, path, band=band)
    if suf in (".strl", ".esterel", ".rebeca", ".jpf", ".ctlspec", ".ltlspec", ".nuv"):
        return extract_esterel_rebeca_jpf_skeleton(source, path, band=band)
    if suf in (".snl", ".substitutions", ".stcmd", ".pogo", ".rosmsg", ".rossrv", ".rosaction"):
        return extract_epics_snl_ioc_skeleton(source, path, band=band)
    if suf in (".leaprc", ".tleap", ".cpptraj", ".ptraj", ".mdin", ".vmd", ".cxc", ".xplor", ".topol"):
        return extract_amber_vmd_chimerax_skeleton(source, path, band=band)
    if suf in (".qxf", ".qxw", ".qxm", ".gdtf", ".d4"):
        return extract_qlcplus_dmx_lighting_skeleton(source, path, band=band)
    if suf in (".langium", ".pollen", ".lout"):
        return extract_langium_pollen_lout_skeleton(source, path, band=band)
    if suf in (".ael", ".ael2", ".dialplan", ".kamailio", ".opensips"):
        return extract_asterisk_ael_telecom_skeleton(source, path, band=band)
    if suf in (".clw", ".tpw", ".txa", ".txd", ".tpl4gl"):
        return extract_clarion_4gl_template_skeleton(source, path, band=band)
    if suf in (".tscript", ".vj", ".dmf", ".g4mac"):
        return extract_torque_vjass_geant4_skeleton(source, path, band=band)
    if suf in (".mx", ".murex", ".pp3", ".rtprofile", ".dtpreset"):
        return extract_murex_rawtherapee_skeleton(source, path, band=band)
    if suf in (".pvsm", ".vms", ".scptd", ".cbmc", ".ozn"):
        return extract_paraview_vms_cbmc_skeleton(source, path, band=band)
    if suf in (".lydrc", ".lylvs", ".lym", ".lyp"):
        return extract_klayout_drc_lvs_skeleton(source, path, band=band)
    if suf in (".vlt", ".fzp", ".dpl", ".prjpcb", ".schdoc", ".pcbdoc"):
        return extract_verilator_vlt_eda_skeleton(source, path, band=band)
    if suf in (".supp", ".secrules", ".ftrace"):
        return extract_valgrind_supp_secrules_skeleton(source, path, band=band)
    if suf in (".swc", ".p9", ".mace4"):
        return extract_neuromorpho_swc_prover9_skeleton(source, path, band=band)
    if suf in (".tracktionedit", ".bsk", ".xrni"):
        return extract_tracktion_daw_patch_skeleton(source, path, band=band)
    if suf in (".slangp", ".glslp", ".cgp", ".remap", ".cht"):
        return extract_retroarch_shader_preset_skeleton(source, path, band=band)
    if suf in (".zmapinfo", ".tnz"):
        return extract_gzdoom_opentoonz_skeleton(source, path, band=band)
    if suf in (".dmd", ".gmat", ".ork", ".fgfs"):
        return extract_drake_gmat_aerospace_skeleton(source, path, band=band)
    if suf in (".wps", ".njoy"):
        return extract_wrf_wps_njoy_skeleton(source, path, band=band)
    if suf in (".lintian", ".firejail"):
        return extract_lintian_firejail_skeleton(source, path, band=band)
    if suf in (".emproject", ".dofile", ".rdo"):
        return extract_segger_emproject_dofile_skeleton(source, path, band=band)
    if suf in (".uanodeset", ".ede"):
        return extract_opcua_nodeset_bacnet_skeleton(source, path, band=band)
    if suf in (".uil",):
        return extract_motif_uil_skeleton(source, path, band=band)
    if suf in (".rul", ".ams"):
        return extract_installshield_aimms_skeleton(source, path, band=band)
    if suf in (".mira", ".stl_ascii", ".fur"):
        return extract_miranda_mesh_skeleton(source, path, band=band)
    if suf in (".ucl", ".mog"):
        return extract_freebsd_ucl_illumos_mog_skeleton(source, path, band=band)
    if suf in (".rpsl", ".ckl"):
        return extract_rpsl_stig_ckl_skeleton(source, path, band=band)
    if suf in (".fm2", ".bk2", ".dtm", ".dosbox"):
        return extract_tas_emulator_dosbox_skeleton(source, path, band=band)
    if suf in (".vesta", ".nexml", ".3le"):
        return extract_vesta_nexml_crystal_skeleton(source, path, band=band)
    if suf in (".neomuttrc", ".sssd", ".pgbouncer", ".patroni", ".mycnf"):
        return extract_neomutt_pgbouncer_unix_skeleton(source, path, band=band)
    if suf in (".pa", ".asoundrc", ".drm"):
        return extract_pulseaudio_alsa_skeleton(source, path, band=band)
    if suf in (".gfs", ".moose", ".xcm"):
        return extract_gerris_moose_xspec_skeleton(source, path, band=band)
    if suf in (".filters", ".uvproj"):
        return extract_vs_filters_keil_uvproj_skeleton(source, path, band=band)
    if suf in (".arpa", ".mlf"):
        return extract_arpa_ngram_htk_mlf_skeleton(source, path, band=band)
    if suf in (".vrp", ".pdn", ".pbn"):
        return extract_cvrplib_vrp_pdn_pbn_skeleton(source, path, band=band)
    if suf in (".tdf", ".vwf", ".bsf"):
        return extract_altera_ahdl_quartus_skeleton(source, path, band=band)
    if suf in (".mhs", ".xco", ".pao"):
        return extract_xilinx_edk_mhs_xco_skeleton(source, path, band=band)
    if suf in (".svrf", ".drf"):
        return extract_calibre_svrf_cadence_drf_skeleton(source, path, band=band)
    if suf in (".inputactions", ".diag"):
        return extract_unity_inputactions_blockdiag_skeleton(source, path, band=band)
    if suf in (".monitrc", ".vsprops", ".ggr", ".vbr"):
        return extract_monit_vsprops_gimp_skeleton(source, path, band=band)
    if suf in (".phpt",):
        return extract_php_phpt_test_skeleton(source, path, band=band)
    if suf in (".gyb", ".mintfile"):
        return extract_swift_gyb_mintfile_skeleton(source, path, band=band)
    if suf in (".rd", ".rprofile", ".namespace"):
        return extract_r_rd_rprofile_namespace_skeleton(source, path, band=band)
    if suf in (".jbuilder", ".rabl", ".thor"):
        return extract_ruby_jbuilder_rabl_thor_skeleton(source, path, band=band)
    if suf in (".psgi", ".ep", ".mason"):
        return extract_perl_psgi_ep_mason_skeleton(source, path, band=band)
    if suf in (".cns", ".air"):
        return extract_mugen_cns_air_skeleton(source, path, band=band)
    if suf in (".gcov", ".lcov", ".callgrind", ".cachegrind", ".massif", ".helgrind"):
        return extract_gcov_lcov_valgrind_trace_skeleton(source, path, band=band)
    if suf in (".jou", ".qucs"):
        return extract_fluent_jou_qucs_skeleton(source, path, band=band)
    if suf in (".b3d", ".eng", ".wag"):
        return extract_openbve_b3d_msts_skeleton(source, path, band=band)
    if suf in (".vifmrc", ".exrc", ".getmailrc", ".ocamlinit"):
        return extract_vifm_getmail_ocamlinit_skeleton(source, path, band=band)
    if suf in (".p",):
        return extract_tptp_progress_p_skeleton(source, path, band=band)
    if suf in (".tx", ".antlr", ".spoofax"):
        return extract_textx_spoofax_dsl_skeleton(source, path, band=band)
    if suf in (".cap",):
        return extract_capistrano_cap_skeleton(source, path, band=band)
    if suf in (".xsession", ".xprofile", ".xbindkeysrc", ".xscreensaver"):
        return extract_x11_session_keybind_skeleton(source, path, band=band)
    if suf in (".snmp", ".mibs", ".smiv2"):
        return extract_snmp_smiv2_mib_skeleton(source, path, band=band)
    if suf in (".mm0", ".mm1"):
        return extract_metamath_mm0_mm1_skeleton(source, path, band=band)
    if suf in (".eliom", ".eliomi", ".ocp", ".ml4"):
        return extract_ocaml_eliom_ocp_skeleton(source, path, band=band)
    if suf in (".fypp", ".fpp", ".cuf", ".hpf"):
        return extract_fortran_fypp_cuf_skeleton(source, path, band=band)
    if suf in (".ctp", ".builder", ".rjs"):
        return extract_cakephp_ctp_ruby_builder_skeleton(source, path, band=band)
    if suf in (".escript", ".sthlp", ".smcl"):
        return extract_erlang_escript_stata_smcl_skeleton(source, path, band=band)
    if suf in (".cvc", ".cvc4"):
        return extract_cvc_cvc4_smt_skeleton(source, path, band=band)
    if suf in (".ston", ".slate"):
        return extract_smalltalk_ston_slate_skeleton(source, path, band=band)
    if suf in (".gvy", ".gy", ".bloop"):
        return extract_groovy_gvy_bloop_skeleton(source, path, band=band)
    if suf in (".yap", ".kawa", ".rkts"):
        return extract_yap_kawa_rkts_skeleton(source, path, band=band)
    if suf in (".nrrd", ".mhd", ".mha", ".dct"):
        return extract_nrrd_metaimage_stata_dct_skeleton(source, path, band=band)
    if suf in (".tera", ".askama", ".djhtml"):
        return extract_tera_askama_djhtml_skeleton(source, path, band=band)
    if suf in (".in", ".make"):
        return extract_autoconf_in_make_skeleton(source, path, band=band)
    if suf in (".pcb", ".drc", ".lvs", ".pex", ".rcx"):
        return extract_geda_pcb_drc_lvs_skeleton(source, path, band=band)
    if suf in (".rscript", ".rpres"):
        return extract_rscript_rpres_skeleton(source, path, band=band)
    if suf in (".xbel", ".sami"):
        return extract_xbel_sami_skeleton(source, path, band=band)
    if suf in (".cson",):
        return extract_cson_config_skeleton(source, path, band=band)
    if suf in (".jst",):
        return extract_js_jst_template_skeleton(source, path, band=band)
    if suf in (".ali", ".adc"):
        return extract_ada_gnat_ali_adc_skeleton(source, path, band=band)
    if suf in (".procmail", ".exim4"):
        return extract_procmail_exim4_skeleton(source, path, band=band)
    if suf in (".radare2", ".valgrind", ".pprof", ".prof"):
        return extract_radare2_valgrind_prof_skeleton(source, path, band=band)
    if suf in (".sha256", ".sha512", ".sha1", ".md5", ".b2sum"):
        return extract_checksum_manifest_skeleton(source, path, band=band)
    if suf in (".shotcut", ".openshot", ".zpj"):
        return extract_shotcut_mlt_project_skeleton(source, path, band=band)
    if suf in (".cfn", ".cdk", ".pulumi", ".drizzle"):
        return extract_cloud_infra_cfn_drizzle_skeleton(source, path, band=band)
    if suf in (".eia", ".mpt", ".ncc"):
        return extract_cnc_eia_mpt_ncc_skeleton(source, path, band=band)
    if suf in (".opencl", ".cuda", ".ebpf", ".wolfram", ".purescript"):
        return extract_explicit_kernel_compute_skeleton(source, path, band=band)
    if suf in (".ppm", ".pgm", ".pbm", ".pnm"):
        return extract_netpbm_image_skeleton(source, path, band=band)
    if suf in (".rej", ".orig"):
        return extract_patch_reject_skeleton(source, path, band=band)
    if suf in (".ver", ".abignore", ".expsym", ".syms"):
        return extract_linker_ver_abi_skeleton(source, path, band=band)
    if suf in (".scat", ".cmsis", ".xtensa"):
        return extract_arm_scatter_embedded_skeleton(source, path, band=band)
    if suf in (".outcar", ".chgcar", ".bands", ".kpts", ".dos"):
        return extract_vasp_qe_electronic_skeleton(source, path, band=band)
    if suf in (".cron", ".anacron"):
        return extract_cron_anacron_skeleton(source, path, band=band)
    if suf in (".hp", ".tix"):
        return extract_ghc_profile_hpc_skeleton(source, path, band=band)
    if suf in (".gvf", ".m8", ".blast"):
        return extract_bio_gvf_blast_skeleton(source, path, band=band)
    if suf in (".ilasm", ".kasm", ".llvm"):
        return extract_ilasm_kasm_llvm_skeleton(source, path, band=band)
    if suf in (".bazelversion", ".rust-version", ".version", ".narinfo"):
        return extract_toolchain_version_narinfo_skeleton(source, path, band=band)
    if suf in (".dqdimacs", ".maxsat", ".aiger"):
        return extract_qbf_maxsat_aiger_skeleton(source, path, band=band)
    if suf in (".jgw", ".pgw"):
        return extract_gis_worldfile_skeleton(source, path, band=band)
    if suf in (".conv",):
        return extract_sextractor_conv_skeleton(source, path, band=band)
    if suf in (".g98", ".g03"):
        return extract_gaussian_g98_g03_skeleton(source, path, band=band)
    if suf in (".terragrunt", ".paket", ".spago", ".vagrant"):
        return extract_infra_terragrunt_paket_skeleton(source, path, band=band)
    if suf in (".iec",):
        return extract_iec_plc_skeleton(source, path, band=band)
    if suf in (".csound",):
        return extract_csound_spec_skeleton(source, path, band=band)
    if suf in (".itch", ".ouch"):
        return extract_nasdaq_itch_ouch_skeleton(source, path, band=band)
    if suf in (".mix", ".swiftpm"):
        return extract_mix_swiftpm_skeleton(source, path, band=band)
    if suf in (".ph",):
        return extract_perl_header_ph_skeleton(source, path, band=band)
    if suf in (".f18", ".ftn"):
        return extract_fortran_f18_ftn_skeleton(source, path, band=band)
    if suf in (".csx", ".vbnet"):
        return extract_csx_vbnet_skeleton(source, path, band=band)
    if suf in (".rktl", ".rktd", ".lpy"):
        return extract_racket_dat_lpy_skeleton(source, path, band=band)
    if suf in (".rv32", ".rv64", ".arm64", ".x64"):
        return extract_arch_asm_rv_arm64_skeleton(source, path, band=band)
    if suf in (".cvc5", ".byacc"):
        return extract_cvc5_byacc_skeleton(source, path, band=band)
    if suf in (".jsh", ".gant", ".spock", ".geb", ".grails"):
        return extract_jshell_groovy_dsl_skeleton(source, path, band=band)
    if suf in (".pharo", ".squeak"):
        return extract_pharo_squeak_skeleton(source, path, band=band)
    if suf in (".grbl", ".marlin", ".klipper"):
        return extract_cnc_firmware_cfg_skeleton(source, path, band=band)
    if suf in (".thymeleaf", ".kid", ".rocker"):
        return extract_java_tpl_thymeleaf_skeleton(source, path, band=band)
    if suf in (".clc", ".dpcpp"):
        return extract_opencl_dpcpp_kernel_skeleton(source, path, band=band)
    if suf in (".c--",):
        return extract_cminusminus_skeleton(source, path, band=band)
    if suf in (".max", ".oct", ".pluto"):
        return extract_cas_maxima_pluto_skeleton(source, path, band=band)
    if suf in (".ldap", ".oid"):
        return extract_ldap_oid_spec_skeleton(source, path, band=band)
    if suf in (".vfp", ".pll"):
        return extract_vfp_plsql_pll_skeleton(source, path, band=band)
    if suf in (".elixir", ".wlt"):
        return extract_elixir_wlt_skeleton(source, path, band=band)
    if suf in (".pl6", ".rakutest"):
        return extract_raku_pl6_test_skeleton(source, path, band=band)
    if suf in (".epp", ".salt", ".ansible"):
        return extract_puppet_epp_ops_skeleton(source, path, band=band)
    if suf in (".borgo", ".myr", ".chapel", ".sisal"):
        return extract_borgo_myr_chapel_skeleton(source, path, band=band)
    if suf in (".nimcfg", ".foreman", ".systemd"):
        return extract_nimcfg_systemd_skeleton(source, path, band=band)
    if suf in (".contcar", ".turbomole"):
        return extract_contcar_turbomole_skeleton(source, path, band=band)
    if suf in (".vhi", ".vha"):
        return extract_vhdl_inst_template_skeleton(source, path, band=band)
    if suf in (".pfam",):
        return extract_pfam_alignment_skeleton(source, path, band=band)
    if suf in (".gold", ".jf"):
        return extract_gold_jflex_grammar_skeleton(source, path, band=band)
    if suf in (".cobol", ".itk"):
        return extract_cobol_itk_skeleton(source, path, band=band)
    if suf in (".aafigure", ".mpx", ".changelog"):
        return extract_aafig_mpx_changelog_skeleton(source, path, band=band)
    if suf in (".cff", ".codemeta", ".bibtex"):
        return extract_citation_cff_bibtex_skeleton(source, path, band=band)
    if suf in (".openapi", ".swagger", ".osv"):
        return extract_openapi_swagger_osv_skeleton(source, path, band=band)
    if suf in (".xyce", ".kicad", ".pads"):
        return extract_xyce_kicad_pads_skeleton(source, path, band=band)
    if suf in (".trelby", ".highland", ".sfen"):
        return extract_trelby_highland_sfen_skeleton(source, path, band=band)
    if suf in (".aux", ".lof", ".lot", ".blg", ".ilg"):
        return extract_latex_aux_index_skeleton(source, path, band=band)
    if suf in (".xjc", ".ktm", ".jav"):
        return extract_jaxb_ktm_jav_skeleton(source, path, band=band)
    if suf in (".omp", ".acc", ".kokkos", ".raja"):
        return extract_omp_acc_kokkos_raja_skeleton(source, path, band=band)
    if suf in (".taichi", ".triton"):
        return extract_taichi_triton_kernel_skeleton(source, path, band=band)
    if suf in (".kea", ".notmuch"):
        return extract_kea_notmuch_cfg_skeleton(source, path, band=band)
    if suf in (".stylex", ".play", ".rats"):
        return extract_stylex_play_rats_skeleton(source, path, band=band)
    if suf in (".4", ".6", ".9"):
        return extract_man_sec469_skeleton(source, path, band=band)
    if suf in (".pod6", ".rakudoc", ".doxy", ".yard", ".jsdoc"):
        return extract_rakudoc_doxy_yard_skeleton(source, path, band=band)
    if suf in (".folded", ".flamegraph", ".objdump", ".readelf", ".perf"):
        return extract_flamegraph_objdump_perf_skeleton(source, path, band=band)
    if suf in (".hhp", ".hhc", ".hhk"):
        return extract_htmlhelp_hhp_hhc_skeleton(source, path, band=band)
    if suf in (".i18n", ".l10n", ".bio", ".psv"):
        return extract_i18n_bio_psv_skeleton(source, path, band=band)
    if suf in (".theme", ".cursor"):
        return extract_theme_cursor_cfg_skeleton(source, path, band=band)
    if suf in (".wx", ".altium", ".orcad", ".allegro"):
        return extract_wx_eda_altium_skeleton(source, path, band=band)
    if suf in (".oai", ".marc", ".acn", ".acr"):
        return extract_oai_marc_acronym_skeleton(source, path, band=band)
    if suf in (".fwf", ".adv", ".sbx"):
        return extract_fwf_adv_sbx_skeleton(source, path, band=band)
    if suf in (".plg", ".at", ".acausal", ".simulink"):
        return extract_plg_at_simulink_skeleton(source, path, band=band)
    if suf in (".noir", ".reach", ".lll"):
        return extract_noir_reach_lll_skeleton(source, path, band=band)
    if suf in (".webppl", ".church", ".anglican", ".hakaru", ".dice", ".psi"):
        return extract_ppl_probabilistic_skeleton(source, path, band=band)
    if suf in (".cafeobj", ".mozart"):
        return extract_cafeobj_mozart_skeleton(source, path, band=band)
    if suf in (".symvers", ".nl", ".osr"):
        return extract_symvers_ampl_nl_skeleton(source, path, band=band)
    if suf in (".pascal", ".modula", ".smalltalk", ".ocaml", ".crystal", ".vlang", ".spitbol"):
        return extract_fullname_alt_src_skeleton(source, path, band=band)
    if suf in (".mplus", ".limdep", ".nlogit", ".shazam"):
        return extract_mplus_limdep_sem_skeleton(source, path, band=band)
    if suf in (".ed", ".caf", ".boron", ".iol"):
        return extract_ed_caf_boron_iol_skeleton(source, path, band=band)
    if suf in (".babashka", ".tvm", ".pymc", ".turing"):
        return extract_babashka_tvm_pymc_skeleton(source, path, band=band)
    if suf in (".id", ".singleassignment", ".sepia"):
        return extract_id_sac_sepia_skeleton(source, path, band=band)
    if suf in (".aml", ".vv", ".eft"):
        return extract_aml_vv_eft_skeleton(source, path, band=band)
    if suf in (".mksh", ".yash", ".es", ".elvish", ".nushell"):
        return extract_alt_unix_shell_skeleton(source, path, band=band)
    if suf in (".wrap", ".fdb_latexmk", ".fls", ".biber", ".snm", ".vrb"):
        return extract_wrap_latexmk_skeleton(source, path, band=band)
    if suf in (".cocoa5", ".giac", ".xwas"):
        return extract_cocoa5_giac_cas_skeleton(source, path, band=band)
    if suf in (".vsz", ".veusz", ".gnu"):
        return extract_veusz_gnuplot_skeleton(source, path, band=band)
    if suf in (".wannier", ".wout", ".amn", ".mmn", ".eig", ".doscar", ".procar", ".eigenval", ".xdatcar", ".oszicar"):
        return extract_wannier_vasp_electronic_skeleton(source, path, band=band)
    if suf in (".emn", ".emp", ".hyp"):
        return extract_idf_hyperlynx_pcb_skeleton(source, path, band=band)
    if suf in (".i386", ".amd64", ".vec"):
        return extract_arch_asm_vec_skeleton(source, path, band=band)
    if suf in (".lo", ".autoinstall"):
        return extract_libtool_autoinstall_skeleton(source, path, band=band)
    if suf in (".nbo", ".elfcar", ".locpot"):
        return extract_nbo_vasp_density_skeleton(source, path, band=band)
    if suf in (".rustfmt", ".scalafmt", ".isort", ".mypy", ".ruff", ".condarc"):
        return extract_formatter_linter_rc_skeleton(source, path, band=band)
    if suf == ".asdl":
        return extract_zephyr_asdl_skeleton(source, path, band=band)
    if suf in (".ah2", ".kix"):
        return extract_ahk2_kix_script_skeleton(source, path, band=band)
    if suf in (".1p", ".3p", ".3pm", ".3tcl", ".3ssl", ".3curses", ".3x"):
        return extract_man_spec_sec_skeleton(source, path, band=band)
    if suf in (".basis", ".ecp", ".engrad", ".hess", ".g96"):
        return extract_qchem_basis_orca_skeleton(source, path, band=band)
    if suf in (".gmt", ".gmx", ".gct", ".codeml", ".haps"):
        return extract_gsea_phylo_bio_skeleton(source, path, band=band)
    if suf in (".clixml", ".aip"):
        return extract_clixml_aip_xml_skeleton(source, path, band=band)
    if suf in (".dwt", ".lbi", ".edml"):
        return extract_dwt_lbi_edml_skeleton(source, path, band=band)
    if suf in (".glg", ".brf", ".lai"):
        return extract_latex_glg_brf_lai_skeleton(source, path, band=band)
    if suf in (".can", ".inchikey"):
        return extract_chem_can_inchikey_skeleton(source, path, band=band)
    if suf in (".axd", ".legend", ".cnv"):
        return extract_axd_legend_cnv_skeleton(source, path, band=band)
    if suf in (".asan", ".tsan", ".ubsan", ".lsan", ".msan", ".memcheck"):
        return extract_sanitizer_supp_skeleton(source, path, band=band)
    if suf in (".1m", ".3c", ".3f", ".3m", ".3n", ".3s", ".3t", ".5m", ".7d", ".7i", ".7m", ".7p", ".8m"):
        return extract_sysv_manpage_skeleton(source, path, band=band)
    if suf in (".dirs", ".docs", ".maildrop", ".editrc", ".hgrc", ".pdbrc", ".svnignore"):
        return extract_debian_aux_rc_skeleton(source, path, band=band)
    if suf in (".miranda", ".hope", ".hop", ".ick", ".unl", ".blc"):
        return extract_miranda_hope_ick_skeleton(source, path, band=band)
    if suf in (".xdy", ".ipset", ".pxelinux", ".isolinux", ".extlinux", ".lang"):
        return extract_xindy_ipset_boot_lang_skeleton(source, path, band=band)
    if suf in (".fl", ".form", ".sp2"):
        return extract_fltk_form_cas_skeleton(source, path, band=band)
    if suf in (".tc", ".bgp", ".ospf", ".cloud-init"):
        return extract_net_tc_routing_cloudinit_skeleton(source, path, band=band)
    if suf in (".clangd", ".ghidra", ".idapython", ".wmi"):
        return extract_clangd_re_wmi_skeleton(source, path, band=band)
    if suf in (".mnu", ".rh", ".plate", ".parslet"):
        return extract_menu_res_parslet_skeleton(source, path, band=band)
    if suf in (".conda", ".pip", ".poetry", ".uv", ".hatch", ".pdm", ".rye", ".flit"):
        return extract_py_env_pkg_spec_skeleton(source, path, band=band)
    if suf in (".rasi", ".dunstrc", ".picom", ".compton", ".i3config", ".swayconfig", ".openbox", ".fluxbox", ".icewm"):
        return extract_wm_rofi_dunst_skeleton(source, path, band=band)
    if suf in (".hb", ".rua", ".psa", ".rsa", ".cua", ".medit"):
        return extract_hb_sparse_medit_skeleton(source, path, band=band)
    if suf in (".lut", ".sxml", ".bencode"):
        return extract_lut_sxml_bencode_skeleton(source, path, band=band)
    if suf in (".txyz", ".hin", ".rsmi", ".nwc", ".qcout", ".gout"):
        return extract_tinker_hin_rsmi_skeleton(source, path, band=band)
    if suf in (".cdxj", ".surt", ".weechat", ".irssi", ".mutt", ".msmtprc", ".isyncrc", ".rsyncd"):
        return extract_cdxj_mail_rsync_skeleton(source, path, band=band)
    if suf in (".build", ".workspace", ".module", ".puppet", ".initramfs"):
        return extract_bazel_puppet_sys_skeleton(source, path, band=band)
    if suf in (".services", ".protocols", ".applications", ".autostart", ".abook"):
        return extract_unix_svc_desktop_skeleton(source, path, band=band)
    if suf in (".isi", ".ciw", ".vcal", ".htgroups"):
        return extract_isi_ciw_vcal_skeleton(source, path, band=band)
    if suf in (".iscas", ".aig", ".tek", ".rinex2", ".rinex3", ".dcb"):
        return extract_iscas_tek_rinex_skeleton(source, path, band=band)
    if suf in (".pe", ".earley", ".underload", ".lazy", ".grass"):
        return extract_fontforge_pe_earley_skeleton(source, path, band=band)
    if suf in (".w", ".web", ".cweb"):
        return extract_knuth_cweb_skeleton(source, path, band=band)
    if suf in (".redtt", ".cooltt", ".ctt", ".yacctt", ".arend", ".cedille"):
        return extract_cubical_hott_skeleton(source, path, band=band)
    if suf in (".kbuild", ".pkg-plist", ".distinfo", ".dpatch", ".quilt", ".series", ".debhelper"):
        return extract_kbuild_plist_quilt_skeleton(source, path, band=band)
    if suf in (".parm7", ".inpcrd", ".rst7", ".prepi", ".prepc", ".mdout", ".mden", ".mdinfo", ".xsc", ".xst"):
        return extract_amber_namd_md_skeleton(source, path, band=band)
    if suf in (".vasprun", ".hkl", ".pcr", ".shelx", ".uxd", ".gsas", ".chi"):
        return extract_crystal_xrd_shelx_skeleton(source, path, band=band)
    if suf in (".aocv", ".pocv", ".lvf", ".tech", ".rsim", ".tmax", ".atpg", ".fdo", ".udo"):
        return extract_asic_sta_magic_skeleton(source, path, band=band)
    if suf in (".resp", ".pz", ".pha", ".hypo", ".bln", ".vel"):
        return extract_seismo_iris_resp_skeleton(source, path, band=band)
    if suf in (".mt0", ".ms0", ".tr0", ".ac0", ".dc0", ".sw0", ".ic0", ".pa0", ".st0", ".lis"):
        return extract_hspice_meas_tbl_skeleton(source, path, band=band)
    if suf in (".doku", ".trac", ".jlmd", ".texw", ".typst"):
        return extract_doku_trac_weave_skeleton(source, path, band=band)
    if suf in (".jtl", ".f4m", ".krc", ".vermap", ".abidiff"):
        return extract_jtl_f4m_abidiff_skeleton(source, path, band=band)
    if suf in (".wks", ".wic", ".tmac", ".tr", ".groffrc"):
        return extract_yocto_wic_groff_skeleton(source, path, band=band)
    if suf in (".8o", ".o8", ".octo", ".8080", ".8086", ".68000", ".subleq", ".xa65"):
        return extract_octo_retro_asm_skeleton(source, path, band=band)
    if suf in (".fofn", ".pileup", ".mpileup", ".rfa"):
        return extract_bio_fofn_pileup_skeleton(source, path, band=band)
    if suf in (".agl", ".lmt", ".xym", ".gtex", ".mus"):
        return extract_luametatex_glyph_mus_skeleton(source, path, band=band)
    if suf in (".eld", ".readline", ".ghostty"):
        return extract_emacs_data_ghostty_skeleton(source, path, band=band)
    if suf in (".dtml", ".thyme"):
        return extract_zope_dtml_thyme_skeleton(source, path, band=band)
    if suf in (".cafe", ".eventb", ".tra", ".lab", ".sta", ".rew"):
        return extract_storm_cafeobj_formal_skeleton(source, path, band=band)
    if suf in (".ccl", ".f06", ".f04", ".ensight", ".cse", ".trn"):
        return extract_cfx_nastran_cfd_skeleton(source, path, band=band)
    if suf in (".lir", ".sir", ".vir", ".wir", ".eir"):
        return extract_compiler_ir_text_skeleton(source, path, band=band)
    if suf in (".ahdl", ".qws", ".netplan", ".networkd", ".bake"):
        return extract_ahdl_netplan_bake_skeleton(source, path, band=band)
    if suf in (".init", ".substvars", ".logcheck"):
        return extract_debian_init_logcheck_skeleton(source, path, band=band)
    if suf in (".cover", ".cov", ".jacoco", ".clover", ".cobertura", ".junit", ".xunit"):
        return extract_coverage_test_report_skeleton(source, path, band=band)
    if suf in (".sqlfluff", ".asdf"):
        return extract_sqlfluff_asdf_cfg_skeleton(source, path, band=band)
    if suf in (".cp", ".mod2", ".equ", ".spc"):
        return extract_comppascal_mod2_clu_skeleton(source, path, band=band)
    if suf in (".s370", ".pan", ".skel"):
        return extract_ibm_s370_ispf_skeleton(source, path, band=band)
    if suf in (".zellij", ".foot", ".screen", ".byobu", ".urxvt", ".pwsh", ".nvim"):
        return extract_term_mux_shell_cfg_skeleton(source, path, band=band)
    if suf in (".47", ".pyscf"):
        return extract_nbo_archive_pyscf_skeleton(source, path, band=band)
    if suf in (".vyxal", ".jelly", ".golfscript", ".cjam", ".05ab1e", ".matl", ".brachylog", ".rockstar"):
        return extract_golf_esolang_array_skeleton(source, path, band=band)
    if suf in (".jenkins", ".tekton", ".argo", ".azure", ".husky", ".commitlint", ".eslint", ".prettier"):
        return extract_cicd_pipeline_tool_skeleton(source, path, band=band)
    if suf in (".nzb", ".synctex", ".forward", ".cyrus", ".security"):
        return extract_nzb_synctex_policy_skeleton(source, path, band=band)
    if suf in (".tja", ".dwi", ".pms"):
        return extract_rhythm_chart_step_skeleton(source, path, band=band)
    if suf in (".xhb", ".peppol", ".bai", ".cii", ".zugferd"):
        return extract_finance_xhb_peppol_skeleton(source, path, band=band)
    if suf in (".blacklist", ".autofs", ".boot", ".mtab"):
        return extract_linux_autofs_boot_skeleton(source, path, band=band)
    if suf in (".dns", ".bind9", ".pdns", ".ripd", ".isisd"):
        return extract_dns_route_daemon_skeleton(source, path, band=band)
    if suf in (".soap", ".wannier90", ".qespresso", ".yambo", ".phonopy", ".cfour"):
        return extract_soap_physics_input_skeleton(source, path, band=band)
    if suf in (".ldjson", ".log"):
        return extract_ldjson_struct_log_skeleton(source, path, band=band)
    if suf in (".erc", ".spice3"):
        return extract_eda_erc_spice3_skeleton(source, path, band=band)
    if suf in (".webpack", ".rollup", ".vite", ".esbuild", ".babel", ".stylelint", ".grunt", ".gulp", ".parcel"):
        return extract_js_bundler_linter_cfg_skeleton(source, path, band=band)
    if suf in (".gromacs", ".openmm", ".hoomd", ".dlpoly", ".gaussian", ".mrcc", ".bagel", ".octopus"):
        return extract_mol_elec_sim_deck_skeleton(source, path, band=band)
    if suf in (".lindenmayer", ".packrat", ".famitracker", ".magefile", ".whitespace"):
        return extract_lsys_packrat_tracker_skeleton(source, path, band=band)
    if suf in (".colorscheme", ".keytab", ".kateconfig", ".kateschema", ".kdevelop", ".katehlcolor"):
        return extract_kde_konsole_kate_skeleton(source, path, band=band)
    if suf in (".config", ".wprp", ".etw"):
        return extract_dotnet_wpr_config_skeleton(source, path, band=band)
    if suf in (".sbnf", ".b4"):
        return extract_sublime_sbnf_b4_skeleton(source, path, band=band)
    if suf in (".ci",):
        return extract_cito_coreimage_skeleton(source, path, band=band)
    if suf in (".terraformignore", ".cspell", ".codespellrc", ".taplo", ".biome", ".oxlint", ".pytest", ".black", ".pre-commit") or Path(path).name.lower() in (".terraformignore", ".codespellrc"):
        return extract_linter_ignore_policy_skeleton(source, path, band=band)
    if suf in (".coqrc", ".agda-lib", ".leanpkg", ".lakefile", ".elpi", ".frama-c", ".hol4"):
        return extract_proof_proj_elpi_skeleton(source, path, band=band)
    if suf in (".ghci", ".hlint", ".stylish-haskell", ".fourmolu", ".ormolu", ".scalafix", ".metals", ".ocamlformat", ".opam-locked", ".utop") or Path(path).name.lower() in (".ghci", ".ocamlformat"):
        return extract_fp_repl_fmt_cfg_skeleton(source, path, band=band)
    if suf in (".bprolog", ".swipl", ".ciao", ".xsb", ".sicstus", ".gprolog", ".scryer", ".trealla", ".minikanren", ".kanren"):
        return extract_prolog_dialect_skeleton(source, path, band=band)
    if suf in (".golangci", ".shellcheck", ".commitmsg", ".rvmrc", ".direnv", ".nix-shell", ".trivyignore", ".hadolintignore", ".yarnignore", ".netlifyignore", ".darcsignore", ".jjignore") or Path(path).name.lower() in (".trivyignore", ".hadolintignore", ".yarnignore", ".netlifyignore", ".darcsignore", ".jjignore"):
        return extract_tool_ignore_shell_policy_skeleton(source, path, band=band)
    if suf in (".usr", ".par", ".tecplot", ".ansys", ".fenics", ".dealii", ".openmolcas", ".gpaw", ".sprkkr", ".kkr", ".boltztrap", ".shengbte", ".alamode", ".phono3py"):
        return extract_nek_cfd_dft_deck_skeleton(source, path, band=band)
    if suf in (".surrealql", ".edgedb", ".typeql", ".tql", ".ngql", ".rql"):
        return extract_graph_semantic_db_skeleton(source, path, band=band)
    if suf in (".torrc", ".privoxy", ".i2pd", ".h2o", ".openresty", ".angie", ".cherokee") or Path(path).name.lower() == ".torrc":
        return extract_privacy_edge_proxy_skeleton(source, path, band=band)
    if suf in (".mergify", ".bors", ".coveralls", ".zuul", ".gocd", ".teamcity", ".bamboo", ".semaphore", ".hound", ".codacy", ".sonarcloud", ".lgtm"):
        return extract_ci_merge_quality_skeleton(source, path, band=band)
    if suf in (".sextractor", ".galfit", ".fitsheader", ".casa", ".ephemeris", ".pyxplot", ".xmgrace", ".paraview", ".visit", ".ensight6"):
        return extract_astro_sci_plot_skeleton(source, path, band=band)
    if suf in (".sxhkdrc", ".bspwmrc", ".twmrc", ".protobuf", ".fast") or Path(path).name.lower() in (".sxhkdrc", ".bspwmrc", ".twmrc"):
        return extract_tiling_wm_proto_skeleton(source, path, band=band)
    if suf in (".zephyr", ".board", ".shield", ".scatter"):
        return extract_zephyr_arm_scatter_skeleton(source, path, band=band)
    if suf in (".emacs", ".nvimrc", ".bash_profile", ".zprofile", ".zlogin", ".zlogout", ".hilbish") or Path(path).name.lower() in (".emacs", ".nvimrc", ".bash_profile", ".zprofile", ".zlogin", ".zlogout"):
        return extract_shell_editor_login_rc_skeleton(source, path, band=band)
    if suf in (".modulefile", ".lua-mod", ".pixi", ".winget", ".flatpak"):
        return extract_hpc_modulefile_pkg_skeleton(source, path, band=band)
    if suf in (".plz", ".please", ".kompose", ".podman", ".pure"):
        return extract_please_podman_pure_skeleton(source, path, band=band)
    if suf in (".pdl", ".muse", ".txt2tags", ".pmwiki", ".moin", ".spartan", ".scroll", ".particles", ".luatex", ".xetex", ".metafont"):
        return extract_pdl_muse_scroll_tex_skeleton(source, path, band=band)
    if suf in (".g2o", ".toro"):
        return extract_slam_pose_graph_skeleton(source, path, band=band)
    if suf in (".kaldi", ".scp", ".thrax", ".names", ".data", ".ud"):
        return extract_kaldi_thrax_darknet_skeleton(source, path, band=band)
    if suf in (".openwrt", ".openocd", ".aide", ".ossec", ".opa", ".gatekeeper", ".goss", ".serverspec"):
        return extract_infra_audit_openocd_skeleton(source, path, band=band)
    if suf in (".cranelift", ".vcode", ".jbc", ".kir", ".lambda", ".anf", ".tac", ".essl"):
        return extract_compiler_ir_lambda_essl_skeleton(source, path, band=band)
    if suf in (".zen", ".xbase", ".fant", ".qef", ".tiled", ".tmb"):
        return extract_zenscript_xbase_qef_skeleton(source, path, band=band)
    if suf in (".mmix", ".mixal", ".lc3", ".spim", ".dlx", ".y86", ".ys"):
        return extract_pedagogical_isa_asm_skeleton(source, path, band=band)
    if suf in (".funge", ".sq", ".int"):
        return extract_funge_subleq_int_skeleton(source, path, band=band)
    if suf in (".ccda", ".mismo", ".east-adl", ".mxsd"):
        return extract_ccda_eastadl_mxsd_skeleton(source, path, band=band)
    if suf in (".dagman", ".torque", ".tox", ".nox", ".invoke", ".doit", ".buck2", ".mlflow", ".kedro", ".prefect", ".dagster", ".flyte"):
        return extract_dagman_task_runner_skeleton(source, path, band=band)
    if suf in (".ysld", ".css-sld", ".proj4", ".esri", ".avl", ".mid"):
        return extract_carto_ysld_proj4_skeleton(source, path, band=band)
    if suf in (".qual", ".phd", ".fsa", ".sqn"):
        return extract_bio_phred_sequin_skeleton(source, path, band=band)
    if suf in (".sigstore", ".dsse", ".swid", ".minisig", ".b2"):
        return extract_supply_chain_swid_skeleton(source, path, band=band)
    if suf in (".repart", ".sysupdate", ".oomd", ".homed", ".rpc", ".shells"):
        return extract_systemd_repart_rpc_skeleton(source, path, band=band)
    if suf in (".dahlia", ".pipelinec", ".pymtl", ".rohd", ".kicad_fp"):
        return extract_hls_dahlia_kicadfp_skeleton(source, path, band=band)
    if suf in (".art", ".tnd", ".xb"):
        return extract_scene_ascii_art_skeleton(source, path, band=band)
    if suf in (".vql", ".jql", ".zql", ".nql", ".luc", ".cvss"):
        return extract_vql_forensics_query_skeleton(source, path, band=band)
    if suf in (".decl", ".scumm", ".agi"):
        return extract_idtech_decl_adventure_skeleton(source, path, band=band)
    if suf in (".jbeam", ".fac", ".flt", ".pln"):
        return extract_jbeam_sim_flight_skeleton(source, path, band=band)
    if suf in (".knitout", ".fold", ".val", ".vit", ".sm2d", ".smis", ".oripa"):
        return extract_craft_knit_pattern_skeleton(source, path, band=band)
    if suf in (".xd", ".ipuz", ".jpz", ".slc", ".sok", ".psn", ".xgid"):
        return extract_puzzle_board_notation_skeleton(source, path, band=band)
    if suf in (".alan", ".a3c"):
        return extract_alan_if_skeleton(source, path, band=band)
    if suf in (".mrk", ".uslm", ".legalml", ".hbci"):
        return extract_marc_uslm_legal_skeleton(source, path, band=band)
    if suf in (".maa", ".oslo"):
        return extract_mmana_oslo_optics_skeleton(source, path, band=band)
    if suf in (".ptp", ".dbus", ".routeros", ".pfsense", ".opnsense", ".ddwrt"):
        return extract_ptp_dbus_appliance_skeleton(source, path, band=band)
    if suf in (".czrc", ".ktlint", ".detekt", ".phpstan", ".psalm", ".pyright", ".clippy", ".zigmod") or Path(path).name.lower() == ".czrc":
        return extract_workspace_linter_rc_skeleton(source, path, band=band)
    if suf in (".canvas", ".org_archive", ".wikitext", ".foswiki", ".tiddler"):
        return extract_canvas_wiki_archive_skeleton(source, path, band=band)
    if suf in (".ld65", ".cfg65", ".i65", ".inc65", ".linker"):
        return extract_cc65_linker_retro_skeleton(source, path, band=band)
    if suf in (".geojsonl", ".ndgeojson", ".gpxx", ".geohash"):
        return extract_geojsonl_spatial_skeleton(source, path, band=band)
    if suf in (".odm", ".cdisc", ".proto2", ".yanger"):
        return extract_cdisc_odm_proto2_skeleton(source, path, band=band)
    if suf in (".esac", ".chord", ".ug", ".tux"):
        return extract_esac_chord_music_skeleton(source, path, band=band)
    if suf in (".aprepro", ".cub", ".projwfc", ".smarts"):
        return extract_cubit_aprepro_smarts_skeleton(source, path, band=band)
    if suf in (".osimx", ".cor"):
        return extract_opensim_charmm_bio_skeleton(source, path, band=band)
    if suf in (".lerna", ".nx", ".turbo", ".rush", ".pnpm", ".snowpack", ".dub"):
        return extract_monorepo_workspace_cfg_skeleton(source, path, band=band)
    if suf in (".dump", ".emblx", ".dosage"):
        return extract_lammps_dump_dosage_skeleton(source, path, band=band)
    if suf in (".gruntfile", ".gulpfile", ".jakefile", ".brew", ".mamba"):
        return extract_legacy_task_brew_spec_skeleton(source, path, band=band)
    if suf in (".dscript", ".mythic", ".kubejs", ".wtf"):
        return extract_denizen_mythic_wtf_skeleton(source, path, band=band)
    if suf in (".step21", ".ap203", ".ap214", ".ap242", ".cadquery", ".scad2"):
        return extract_step_ap_cadquery_skeleton(source, path, band=band)
    if suf in (".lsk", ".bsx"):
        return extract_spice_lsk_bsx_skeleton(source, path, band=band)
    if suf in (".xrechnung", ".facturx", ".hl7v2", ".mt942", ".ynab"):
        return extract_xrechnung_hl7v2_mt942_skeleton(source, path, band=band)
    if suf in (".capec", ".cwe", ".cybox", ".mitre", ".tuf", ".notary"):
        return extract_mitre_capec_tuf_skeleton(source, path, band=band)
    if suf in (".nuke", ".prproj", ".drp"):
        return extract_nuke_vfx_nle_skeleton(source, path, band=band)
    if suf in (".encas", ".pvti", ".vtkjs"):
        return extract_ensight_pvti_vtkjs_skeleton(source, path, band=band)
    if suf in (".textx", ".javacc", ".parsimonious", ".pyparsing", ".chumsky", ".nom", ".winnow"):
        return extract_textx_parser_comb_skeleton(source, path, band=band)
    if suf in (".xcix", ".xcassets", ".snap"):
        return extract_xcix_xcassets_snap_skeleton(source, path, band=band)
    if suf in (".hoc", ".nml2", ".kegg", ".traml"):
        return extract_neuron_hoc_neuroml_skeleton(source, path, band=band)
    if suf in (".nmodl", ".hea", ".wfdb"):
        return extract_nmodl_wfdb_biosignal_skeleton(source, path, band=band)
    if suf in (".flextext", ".lift", ".sfm"):
        return extract_sil_flextext_lift_sfm_skeleton(source, path, band=band)
    if suf in (".jsbsim", ".yasim", ".airfoil", ".xfoil", ".xfl", ".openrocket"):
        return extract_flight_aero_sim_skeleton(source, path, band=band)
    if suf in (".ndk", ".nordic", ".sfile", ".wrf", ".roms", ".mitgcm", ".cesm", ".nemo"):
        return extract_seismo_climate_model_skeleton(source, path, band=band)
    if suf in (".zemax", ".codev", ".lumerical", ".eznec", ".openrpc", ".legalruleml", ".nuprl", ".lambdaprolog"):
        return extract_optics_openrpc_hol_skeleton(source, path, band=band)
    if suf in (".sy", ".smtlib", ".xcsp3", ".lp4"):
        return extract_sygus_smtlib_xcsp3_skeleton(source, path, band=band)
    if suf in (".systemrdl", ".cheby", ".airhdl", ".xnf", ".vlib"):
        return extract_systemrdl_cheby_xnf_skeleton(source, path, band=band)
    if suf in (".endf", ".pendf", ".phits", ".openmc", ".tinker", ".apbs"):
        return extract_nuclear_phits_apbs_skeleton(source, path, band=band)
    if suf in (".bioc", ".pubtator", ".snomed", ".loinc", ".pdbx", ".cif2"):
        return extract_bioc_pubtator_clinical_skeleton(source, path, band=band)
    if suf in (".bia", ".geoid", ".irr", ".openconfig", ".maec", ".attack"):
        return extract_gnss_bia_irr_maec_skeleton(source, path, band=band)
    if suf in (".qps", ".osol", ".osrl", ".gdt"):
        return extract_qps_osol_gretl_opt_skeleton(source, path, band=band)
    if suf in (".ms2", ".aim", ".sum", ".chg", ".cclib"):
        return extract_ms2_qtaim_vasp_chg_skeleton(source, path, band=band)
    if suf in (".gib", ".ngf", ".sdk", ".sdm", ".lurd", ".cfp"):
        return extract_gib_sudoku_puzzle_skeleton(source, path, band=band)
    if suf in (".xer", ".oer", ".stabs", ".dwarf", ".din"):
        return extract_xer_dwarf_din_cnc_skeleton(source, path, band=band)
    if suf in (".show", ".esf", ".familyx", ".ahnen"):
        return extract_show_knx_esf_gen_skeleton(source, path, band=band)
    if suf in (".tim", ".toa", ".eph"):
        return extract_pulsar_tim_toa_eph_skeleton(source, path, band=band)
    if suf in (".grdecl", ".modflow", ".hms", ".ras", ".tough", ".pqo"):
        return extract_reservoir_grdecl_hydro_skeleton(source, path, band=band)
    if suf in (".pnach", ".wch"):
        return extract_pcsx2_pnach_watch_skeleton(source, path, band=band)
    if suf in (".nvm", ".colmap", ".bpw"):
        return extract_visualsfm_nvm_colmap_skeleton(source, path, band=band)
    if suf in (".ifo", ".awp", ".met"):
        return extract_stardict_ifo_awp_met_skeleton(source, path, band=band)
    if suf in (".nqp", ".t6"):
        return extract_nqp_raku_ir_skeleton(source, path, band=band)
    if suf in (".imf", ".hbjson", ".wea", ".rdd", ".mdd", ".eio"):
        return extract_energyplus_hbjson_wea_skeleton(source, path, band=band)
    if suf in (".isf", ".gse", ".gse2", ".fdsnxml"):
        return extract_seismo_isf_gse2_skeleton(source, path, band=band)
    if suf in (".bulk", ".vlg", ".nvvm"):
        return extract_nastran_vlg_nvvm_skeleton(source, path, band=band)
    if suf in (".cartocss", ".picaplus", ".unimarc", ".accurip"):
        return extract_cartocss_pica_accurip_skeleton(source, path, band=band)
    if suf in (".wai", ".wasi"):
        return extract_wai_wasi_spec_skeleton(source, path, band=band)
    if suf in (".typemap", ".darcspatch"):
        return extract_perl_typemap_darcs_skeleton(source, path, band=band)
    if suf in (".interval_list", ".fai"):
        return extract_picard_interval_fai_skeleton(source, path, band=band)
    if suf in (".nhdr", ".p01", ".g01", ".u01", ".f01", ".b01", ".c01"):
        return extract_nrrd_nhdr_hecras_skeleton(source, path, band=band)
    if suf in (".mt103", ".mt950", ".citeproc", ".eleventyignore", ".nowignore") or Path(path).name.lower() in (".eleventyignore", ".nowignore"):
        return extract_swift_mt103_eleventy_skeleton(source, path, band=band)
    if suf in (".caramel", ".alpaca", ".hamler", ".efene", ".purserl"):
        return extract_beam_caramel_hamler_skeleton(source, path, band=band)
    if suf in (".blastxml", ".bnx", ".smap", ".pdbml", ".mcif", ".amos"):
        return extract_blastxml_bnx_pdbml_skeleton(source, path, band=band)
    if suf in (".pvtr", ".crx", ".sd", ".rgf"):
        return extract_pvtr_crx_mdl_sd_skeleton(source, path, band=band)
    if suf in (".jshintrc", ".jscsrc", ".htmlhintrc", ".bowerrc", ".valgrindrc", ".splintrc", ".reek", ".solargraph") or Path(path).name.lower() in (".jshintrc", ".jscsrc", ".htmlhintrc", ".bowerrc", ".valgrindrc", ".splintrc", ".reek", ".solargraph"):
        return extract_polyglot_linter_rc_skeleton(source, path, band=band)
    if suf in (".f83", ".parrot", ".moarvm", ".drd", ".projectile", ".dir-locals") or Path(path).name.lower() in (".projectile", ".dir-locals"):
        return extract_forth83_parrot_projectile_skeleton(source, path, band=band)
    if suf in (".cityjson", ".railml", ".openrail"):
        return extract_cityjson_railml_3d_skeleton(source, path, band=band)
    if suf in (".gjc", ".zmt", ".cjson", ".gamout", ".nwout"):
        return extract_gaussian_gjc_cjson_skeleton(source, path, band=band)
    if suf in (".gpff", ".mzidentml", ".uniprotxml", ".insd", ".gbwithparts"):
        return extract_genpept_mzidentml_bio_skeleton(source, path, band=band)
    if suf in (".pitchtier", ".intensitytier", ".formant", ".penman", ".pfsx", ".vislcg3"):
        return extract_praat_penman_pfsx_skeleton(source, path, band=band)
    if suf in (".veripb", ".nta", ".aldebaran", ".zshenv", ".bash_logout") or Path(path).name.lower() in (".zshenv", ".bash_logout"):
        return extract_veripb_uppaal_zshenv_skeleton(source, path, band=band)
    if suf in (".lus", ".lustre", ".ept", ".zls", ".scade"):
        return extract_lustre_sync_dataflow_skeleton(source, path, band=band)
    if suf in (".ili", ".itf", ".xtf", ".sos", ".sosi"):
        return extract_interlis_sosi_geo_skeleton(source, path, band=band)
    if suf in (".rttm", ".stm", ".ctm", ".uem", ".phn", ".wrd"):
        return extract_speech_rttm_align_skeleton(source, path, band=band)
    if suf in (".lrx", ".t4x", ".pmscript", ".umr", ".drs", ".nif"):
        return extract_apertium_umr_ling_skeleton(source, path, band=band)
    if suf in (".bxml", ".ebm", ".hsail", ".sair", ".aterm", ".het"):
        return extract_bmethod_hsail_ir_skeleton(source, path, band=band)
    if suf in (".upl", ".aco", ".xeasy", ".cya", ".acqus", ".procs", ".peaks"):
        return extract_nmr_cyana_bruker_skeleton(source, path, band=band)
    if suf in (".witsml", ".prodml", ".resqml", ".gslib", ".rpt", ".esmf"):
        return extract_witsml_gslib_geo_skeleton(source, path, band=band)
    if suf in (".ades", ".rwo", ".mpc", ".jpl", ".grf"):
        return extract_mpc_ades_astro_skeleton(source, path, band=band)
    if suf in (".trop", ".nme", ".cdo", ".xy", ".mdi", ".cpi"):
        return extract_gnss_cdo_xrd_skeleton(source, path, band=band)
    if suf in (".ackrc", ".sqliterc", ".octaverc", ".bcrc", ".tflint", ".mailrc") or Path(path).name.lower() in (".ackrc", ".sqliterc", ".octaverc", ".bcrc", ".tflint", ".mailrc"):
        return extract_cli_sci_tool_rc_skeleton(source, path, band=band)
    if suf in (".beagle", ".impute", ".phased", ".lgen", ".sample"):
        return extract_impute_beagle_geno_skeleton(source, path, band=band)
    if suf in (".sally", ".mcmt", ".larch", ".lcl", ".electrum", ".obj3", ".ab"):
        return extract_sally_mcmt_formal_skeleton(source, path, band=band)
    if suf in (".conll12", ".ontonotes", ".auto", ".parg", ".arpabet", ".cex"):
        return extract_conll12_ccg_nlp_skeleton(source, path, band=band)
    if suf in (".quiltrc", ".lintianrc", ".sbuildrc", ".pbuilderrc", ".devscripts", ".dput", ".renviron") or Path(path).name.lower() in (".quiltrc", ".lintianrc", ".sbuildrc", ".pbuilderrc", ".devscripts", ".dput", ".renviron"):
        return extract_debian_renv_rc_skeleton(source, path, band=band)
    if suf in (".metricql", ".nrql", ".vax", ".spc700", ".cigar", ".hgvs"):
        return extract_metricsql_vax_asm_skeleton(source, path, band=band)
    if suf in (".ccls", ".ctags", ".radare2rc", ".cgdbrc", ".globalrc", ".railsrc", ".aprc", ".verible") or Path(path).name.lower() in (".ccls", ".ctags", ".radare2rc", ".cgdbrc", ".globalrc", ".railsrc", ".aprc", ".verible"):
        return extract_ccls_ctags_dev_rc_skeleton(source, path, band=band)
    if suf in (".gbf", ".emblxml", ".interpro"):
        return extract_gbf_emblxml_bio_skeleton(source, path, band=band)
    if suf in (".nek5000", ".box", ".pvtm", ".fluent"):
        return extract_nek5000_pvtm_cfd_skeleton(source, path, band=band)
    if suf in (".citifile", ".bap", ".qsopt"):
        return extract_citifile_bap_rf_ir_skeleton(source, path, band=band)
    if suf in (".vowpal", ".conll2000", ".conll2002", ".daisy"):
        return extract_vowpal_conll_ml_skeleton(source, path, band=band)
    if suf in (".label", ".head", ".gii", ".gifti", ".afni") or Path(path).name.lower() == ".label":
        return extract_freesurfer_afni_neuro_skeleton(source, path, band=band)
    if suf in (".mrt", ".xspec", ".lc", ".gti", ".simbad"):
        return extract_aas_mrt_xspec_astro_skeleton(source, path, band=band)
    if suf in (".ignore", ".pyenv-version", ".rbenv-version", ".tfenv-version") or Path(path).name.lower() in (".ignore", ".pyenv-version", ".rbenv-version", ".tfenv-version"):
        return extract_ignore_ver_pin_rc_skeleton(source, path, band=band)
    if suf in (".tax", ".frama", ".isasl", ".kompile", ".raise"):
        return extract_metagenomics_tax_formal_skeleton(source, path, band=band)
    if suf in (".cscope", ".etags", ".simplecov", ".rubocop_todo", ".compile_flags") or Path(path).name.lower() in (".cscope", ".etags", ".simplecov", ".rubocop_todo", ".compile_flags"):
        return extract_cscope_rubocop_dev_skeleton(source, path, band=band)
    if suf in (".tex", ".latex", ".bib", ".wp") or path.lower().endswith(".wp.txt"):
        return extract_whitepaper_skeleton(source, path, band=band)
    return ()


extract_file_skeleton = extract_skeleton


_CALL_EDGE_DECL_RX = re.compile(
    r"^\s*(?:(?:export|pub|async|static|inline)\s+)*(?:def|class|function|fn|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)


def extract_call_edges(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
) -> dict[str, tuple[str, ...]]:
    """Build intra-slice 1-hop reference/caller graph (`event_id -> connected event_ids`) without an LLM."""
    sym_to_ids: dict[str, list[str]] = {}
    for ev in events:
        if "::" not in ev.event_id or ev.kind in ("doc", "imports", "block"):
            continue
        raw_sym = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0]
        short_sym = raw_sym.rsplit(".", 1)[-1]
        for sym in {raw_sym, short_sym}:
            if len(sym) >= 3 and sym not in (
                "imports", "__doc__", "__main__", "__file__", "__init__",
                "extern_c", "anonymous_namespace", "_fields", "static_assert", "using",
            ):
                sym_to_ids.setdefault(sym, []).append(ev.event_id)

    if not sym_to_ids:
        return {}

    lines_by_path: dict[str, list[str]] = {
        path: src.splitlines() for path, src in sources_by_path.items() if src
    }
    adj: dict[str, set[str]] = {ev.event_id: set() for ev in events}
    for ev in events:
        file_lines = lines_by_path.get(ev.path)
        if not file_lines:
            continue
        own_raw = ev.event_id.rsplit("::", 1)[1].split("@", 1)[0] if "::" in ev.event_id else ""
        own_short = own_raw.rsplit(".", 1)[-1]
        own_syms = {s for s in (own_raw, own_short) if s}
        ev_lines = file_lines[ev.start_line - 1 : ev.end_line]
        # Strip own declared symbol from its declaration line(s) so two unrelated `def main()`
        # functions across different files never fabricate a phantom call edge to each other.
        tokens: set[str] = set()
        for ln in ev_lines:
            ln_toks = set(_WORD_RX.findall(ln))
            if own_short and own_short in ln_toks:
                m_decl = _CALL_EDGE_DECL_RX.match(ln)
                if m_decl is not None and m_decl.group(1) == own_short:
                    ln_toks -= own_syms
            tokens |= ln_toks
        for tok in tokens:
            targets = sym_to_ids.get(tok)
            if not targets:
                continue
            for tid in targets:
                if tid != ev.event_id:
                    adj[ev.event_id].add(tid)
                    adj[tid].add(ev.event_id)
    return {k: tuple(sorted(v)) for k, v in adj.items() if v}


# ------------------------------------------------------------------ ranking and compression


def assign_relative_tiers(events: Sequence[SkeletonEvent]) -> tuple[SkeletonEvent, ...]:
    """Rank events against each other into high/mid/low thirds by novelty (no fixed thresholds)."""
    if not events:
        return ()
    order = sorted(range(len(events)), key=lambda i: events[i].novelty_crest)
    n = len(events)
    tier_by_idx: dict[int, str] = {}
    for rank, idx in enumerate(order):
        frac = (rank + 1) / n
        tier_by_idx[idx] = "low" if frac <= 1 / 3 else "mid" if frac <= 2 / 3 else "high"
    return tuple(replace(e, relative_tier=tier_by_idx[i]) for i, e in enumerate(events))


def _stem(word: str) -> str:
    """A crude English stem: enough that "refuses" meets `_Refused` and "pages" meets "page"."""
    for _ in range(3):
        for suffix, repl in _SUFFIXES:
            stem = word[: -len(suffix)] + repl
            if word.endswith(suffix) and len(stem) >= 3 and not (suffix == "s" and word.endswith("ss")):
                word = stem
                break
        else:
            break
    return word


def _terms(text: str) -> set[str]:
    """Stems of the words of 3+ letters, with identifiers also split at `_` and camelCase."""
    out: set[str] = set()
    for ident in _IDENT_RX.findall(text):
        for part in (ident, *_IDENT_PARTS_RX.split(ident)):
            word = part.lower().strip("_")
            if len(word) >= 3 and word not in _TASK_STOP:
                out.add(_stem(word))
    return out


def _named(eid: str, ids: set[str]) -> bool:
    """`eid` is one of `ids`, or a member of a class that is."""
    return eid in ids or any(eid.startswith(k + ".") for k in ids)


def _event_terms(ev: SkeletonEvent) -> set[str]:
    name = ev.event_id.split("::", 1)[1] if "::" in ev.event_id else ev.event_id.split("#", 1)[-1]
    return _terms(name.replace("-", " ") + " " + ev.signature)


def score_task_relevance(
    events: Sequence[SkeletonEvent],
    task: str,
    *,
    include_path_terms: bool = False,
) -> list[float]:
    """IDF-weighted relevance of each event to ``task`` (name/signature 1.0x, body 0.5x, optional path stem 0.35x)."""
    task_terms = _terms(task)
    if not task_terms or not events:
        return [0.0 for _ in events]
    in_name = [task_terms & _event_terms(e) for e in events]
    in_body = [(task_terms & e.body_terms) - n for e, n in zip(events, in_name)]
    if include_path_terms:
        in_path = [
            (task_terms & _terms(Path(e.path).stem.replace("-", " "))) - n - b
            for e, n, b in zip(events, in_name, in_body)
        ]
    else:
        in_path = [set() for _ in events]
    shared_by = Counter(t for n, b, p in zip(in_name, in_body, in_path) for t in n | b | p)
    weight = {t: math.log(1 + len(events) / c) for t, c in shared_by.items()}
    return [
        sum(weight[t] for t in n) + 0.5 * sum(weight[t] for t in b) + 0.35 * sum(weight[t] for t in p)
        for n, b, p in zip(in_name, in_body, in_path)
    ]


def compress_skeleton(
    events: Sequence[SkeletonEvent],
    *,
    rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
    sidechain_key_ids: Sequence[str] = (),
    focus_ids: Sequence[str] = (),
    neighbor_ids: Sequence[str] = (),
    task: str = "",
) -> CompressedSkeleton:
    """Fit the entries to per-band budgets: each is shown full, as a stub, or as an address.

    - Each band's budget comes from `multiband_compress_bands` over the band's raw tokens.
    - `sidechain_key_ids` are always full; while any is given, every other entry is a stub
      at most (and `neighbor_ids` — 1-hop callers/callees — are protected at stub so
      signature changes do not blindside callers).
    - `focus_ids` are always full.
    - A key or focus id that names a class covers its methods too.
    - Without a task, the definitions and sections in the top third by novelty are full if
      their band's ratio is under 8 and the budget allows.
    - With a task, each entry scores the task's words that its name and signature share
      (words only in its source lines count half), a rare word counting more than a common
      one. The five best-scoring entries are full if the budget allows; other matches come
      before the rest for stubs. A task that matches nothing is ignored.
    """
    ranked = assign_relative_tiers(events)
    keys, focus, neighbors = set(sidechain_key_ids), set(focus_ids), set(neighbor_ids)
    sidechain_active = bool(keys)
    task_terms = _terms(task)
    relevance = score_task_relevance(ranked, task) if task_terms else [0.0 for _ in ranked]
    best = max(relevance, default=0.0)
    if task_terms and best == 0:  # the task matches nothing here: rank as if there were none
        task_terms = set()
    task_fulls = 0
    is_key = [_named(e.event_id, keys) for e in ranked]
    is_focus = [_named(e.event_id, focus) for e in ranked]
    is_neighbor = [_named(e.event_id, neighbors) for e in ranked]

    raw_by_band: dict[str, int] = {}
    for e in ranked:
        raw_by_band[e.band] = raw_by_band.get(e.band, 0) + e.raw_tokens
    remaining = dict(multiband_compress_bands(raw_by_band, rack=rack).per_band_compressed)

    tier_pri = {"high": 0, "mid": 1, "low": 2}
    order = sorted(
        range(len(ranked)),
        key=lambda i: (
            0 if is_key[i] else 1 if is_focus[i] else 2 if is_neighbor[i] else 3,
            -relevance[i],
            tier_pri.get(ranked[i].relative_tier, 1),
            -ranked[i].novelty_crest,
        ),
    )

    def take(i: int, mode: str, reason: str) -> None:
        ev = ranked[i]
        cost = {"full": ev.full_tokens, "stub": ev.stub_tokens, "addr": ev.addr_tokens}[mode]
        chosen[i] = CompressedEvent(ev, mode, cost, reason)
        remaining[ev.band] = max(0, remaining.get(ev.band, 0) - cost)

    chosen: dict[int, CompressedEvent] = {}
    for i in order:
        ev = ranked[i]
        rem = remaining.get(ev.band, 0)
        if is_key[i]:
            take(i, "full", "sidechain_key")
            continue
        if is_focus[i]:
            take(i, "full", "focus")
            continue
        detail = relevance[i] > 0 if task_terms else ev.relative_tier == "high"
        if sidechain_active:
            if is_neighbor[i]:
                take(i, "stub", "neighbor_guard")
            else:
                take(i, "stub" if detail and rem >= ev.stub_tokens else "addr", "sidechain_ducked")
            continue
        spec = rack.get(ev.band, BandCompressorSpec(4_000, 3.0, 12_000))
        if task_terms:
            if relevance[i] > 0 and task_fulls < _TASK_FULL and rem >= ev.full_tokens:
                take(i, "full", "task")
                task_fulls += 1
                continue
        else:
            # Explicitly boosted knobs (ratio <= 1.10 / <= 1.02) open mid/low tiers full up to ceiling.
            tier_allowed = (
                ev.relative_tier == "high"
                or (spec.ratio <= 1.10 and ev.relative_tier == "mid")
                or spec.ratio <= 1.02
            )
            if spec.ratio < 8.0 and tier_allowed and ev.kind in _NOVEL_FULL_KINDS and rem >= ev.full_tokens:
                take(i, "full", "multiband_fit")
                continue
        if rem >= ev.stub_tokens:
            take(i, "stub", "multiband_limit")
        else:
            take(i, "addr", "multiband_limit")

    ordered = tuple(chosen[i] for i in range(len(ranked)))
    comp_by_band: dict[str, int] = {}
    for ce in ordered:
        comp_by_band[ce.event.band] = comp_by_band.get(ce.event.band, 0) + ce.tokens_used
    raw_total = sum(raw_by_band.values())
    comp_total = sum(comp_by_band.values())
    return CompressedSkeleton(
        events=ordered,
        raw_total_tokens=raw_total,
        compressed_total_tokens=comp_total,
        compression_ratio=round(raw_total / max(1, comp_total), 2),
        per_band_raw=raw_by_band,
        per_band_compressed=comp_by_band,
        sidechain_active=sidechain_active,
    )


# ------------------------------------------------------------------ rendering, hydration & KV-cache prefix


def _render_entry(ce: CompressedEvent, sources_by_path: Mapping[str, str], position_independent: bool = False) -> str:
    ev = ce.event
    if ce.mode == "full" and ev.path in sources_by_path:
        body = "\n".join(sources_by_path[ev.path].splitlines()[ev.start_line - 1 : ev.end_line])
        return f"\n{_render_head(ev, 'full')}\n{body}"
    return _render_head(ev, ce.mode, position_independent)


def collapse_elided_gap_runs(
    events: Sequence[SkeletonEvent | CompressedEvent],
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]],
) -> dict[str, list[tuple[int, int, int]]]:
    """Contiguous runs of elided entries per file, as `(start_line, end_line, count)` in line order.

    `events` are the entries that stay visible; every entry of `all_events_by_path` that is not
    among them (by `event_id`) is elided. Neighbouring elided entries with no visible entry
    starting between them form one run. Files without elided entries are left out.
    """
    kept_ids = {(e.event if isinstance(e, CompressedEvent) else e).event_id for e in events}
    runs: dict[str, list[tuple[int, int, int]]] = {}
    for path, all_evs in all_events_by_path.items():
        plain = [e.event if isinstance(e, CompressedEvent) else e for e in all_evs]
        plain.sort(key=lambda e: (e.start_line, e.end_line))
        out: list[tuple[int, int, int]] = []
        cur: list[int] | None = None
        seen: set[str] = set()
        for ev in plain:
            if ev.event_id in seen:
                continue
            seen.add(ev.event_id)
            if ev.event_id in kept_ids:
                if cur is not None:
                    out.append((cur[0], cur[1], cur[2]))
                    cur = None
                continue
            if cur is None:
                cur = [ev.start_line, ev.end_line, 1]
            else:
                cur[1] = max(cur[1], ev.end_line)
                cur[2] += 1
        if cur is not None:
            out.append((cur[0], cur[1], cur[2]))
        if out:
            runs[path] = out
    return runs


def _gap_marker(run: tuple[int, int, int]) -> str:
    start, end, count = run
    return f"# [-{max(1, end - start + 1)}L: L{start}-L{end}, {count} elided]"


def _render_collapsed_body(
    compressed: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    collapse_gaps: bool,
    suppress_repeat_headers: bool,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None,
    position_independent: bool = False,
) -> str:
    """Body lines for the opt-in compact rendering (gap markers and/or one path header per file run)."""
    by_path: dict[str, list[CompressedEvent]] = {}
    for ce in compressed.events:
        by_path.setdefault(ce.event.path, []).append(ce)

    # What stays a visible entry: everything, unless gaps collapse -- then `addr` entries are elided
    # (a lone `addr` between visible entries is cheaper than its marker and stays as it is).
    visible: set[str] = {ce.event.event_id for ce in compressed.events}
    lead: dict[str, list[str]] = {}            # path -> markers before its first rendered entry
    trail: dict[str, list[str]] = {}           # event_id -> markers right after that entry
    orphan: list[tuple[str, list[str]]] = []   # files with nothing left but markers
    if collapse_gaps:
        universe: dict[str, list[SkeletonEvent | CompressedEvent]] = {p: list(v) for p, v in by_path.items()}
        for p, evs in (all_events_by_path or {}).items():
            universe.setdefault(p, []).extend(evs)
        present_addr = {ce.event.event_id: ce for ce in compressed.events if ce.mode == "addr"}
        kept = [ce for ce in compressed.events if ce.mode != "addr"]
        runs = collapse_elided_gap_runs(kept, universe)
        for p, p_runs in runs.items():
            plain = {(e.event if isinstance(e, CompressedEvent) else e).event_id: (e.event if isinstance(e, CompressedEvent) else e) for e in universe[p]}
            kept_p = sorted((ce.event for ce in kept if ce.event.path == p), key=lambda e: (e.start_line, e.end_line))
            markers: list[tuple[int, str]] = []
            for run in p_runs:
                if run[2] == 1:
                    lone = next(
                        (e for e in plain.values() if e.event_id in present_addr and (e.start_line, e.end_line) == run[:2]),
                        None,
                    )
                    if lone is not None:
                        continue  # stays a plain `[addr]` line
                markers.append((run[0], _gap_marker(run)))
                for e in plain.values():
                    if e.event_id in present_addr and run[0] <= e.start_line and e.end_line <= run[1]:
                        visible.discard(e.event_id)
            for start, marker in markers:
                before = [e for e in kept_p if e.start_line <= start]
                still_shown = [ce for ce in by_path.get(p, []) if ce.event.event_id in visible]
                if before:
                    trail.setdefault(before[-1].event_id, []).append(marker)
                elif still_shown:
                    lead.setdefault(p, []).append(marker)
                else:
                    if not orphan or orphan[-1][0] != p:
                        orphan.append((p, []))
                    orphan[-1][1].append(marker)

    out: list[str] = []
    last_path: str | None = None

    def head_for(path: str) -> None:
        nonlocal last_path
        if suppress_repeat_headers and path != last_path:
            out.append(f"## {path}")
        last_path = path

    def tag(marker: str, path: str) -> str:
        return marker if suppress_repeat_headers else f"{marker} {path}"

    led: set[str] = set()
    for ce in compressed.events:
        ev = ce.event
        if ev.event_id not in visible:
            continue
        head_for(ev.path)
        if ev.path not in led:
            led.add(ev.path)
            out.extend(tag(m, ev.path) for m in lead.get(ev.path, ()))
        entry = _render_entry(ce, sources_by_path, position_independent)
        if suppress_repeat_headers and ev.event_id.startswith(ev.path):
            if position_independent and ce.mode in ("stub", "addr"):
                entry = entry.replace(f"] {ev.event_id}", f"] {ev.event_id[len(ev.path):]}", 1)
            else:
                entry = entry.replace(f"] {ev.event_id} (L", f"] {ev.event_id[len(ev.path):]} (L", 1)
        out.append(entry)
        out.extend(tag(m, ev.path) for m in trail.get(ev.event_id, ()))
    for p, markers in orphan:
        head_for(p)
        out.extend(tag(m, p) for m in markers)
    return "\n".join(out)


def render_skeleton(
    compressed: CompressedSkeleton,
    sources_by_path: Mapping[str, str],
    *,
    collapse_gaps: bool = False,
    suppress_repeat_headers: bool = False,
    all_events_by_path: Mapping[str, Sequence[SkeletonEvent | CompressedEvent]] | None = None,
    position_independent: bool = False,
) -> str:
    """The skeleton as text. Its header gives the files' tokens and the tokens of this text.

    `position_independent` (off by default; 7-Zip BCJ style): `[BAND:stub]` / `[BAND:addr]` lines omit
    their volatile `(Lstart-Lend)`, so inserting lines near the top of a file leaves the rendered line
    of every untouched symbol below byte-identical. `full` entries keep their line range.

    Opt-in compaction (both off by default, so the default text is unchanged):
    - `collapse_gaps`: each contiguous run of elided entries (two or more `addr` entries, plus any
      entry of `all_events_by_path` that was gated out of `compressed`) becomes one marker
      `# [-{n_lines}L: L{s}-L{e}, {count} elided]`; the lines stay reachable by line range.
    - `suppress_repeat_headers`: a `## path` line opens each run of entries of one file and the
      entries under it drop the repeated path (`::Class.method` instead of `path::Class.method`).
    """
    if collapse_gaps or suppress_repeat_headers:
        body = _render_collapsed_body(
            compressed,
            sources_by_path,
            collapse_gaps=collapse_gaps,
            suppress_repeat_headers=suppress_repeat_headers,
            all_events_by_path=all_events_by_path,
            position_independent=position_independent,
        )
    else:
        body = "\n".join(_render_entry(ce, sources_by_path, position_independent) for ce in compressed.events)
    paths = dict.fromkeys(ce.event.path for ce in compressed.events)
    raw = sum(estimate_tokens(sources_by_path[p]) for p in paths if p in sources_by_path) or compressed.raw_total_tokens
    shown = estimate_tokens(body)
    text = ""
    for _ in range(10):  # the header holds its own count; settle it (a digit more or less)
        header = (
            f"# PRISM SKELETON: {raw:,} tok in the files -> {shown:,} tok here ({raw / max(1, shown):.1f}x)"
            f" | sidechain {'on' if compressed.sidechain_active else 'off'}"
        )
        text = f"{header}\n{body}\n"
        counted = estimate_tokens(text)
        if counted == shown:
            break
        shown = counted
    return text


def hydrate_spans(
    events: Sequence[SkeletonEvent],
    sources_by_path: Mapping[str, str],
    requested_ids: Sequence[str],
) -> tuple[HydratedSpan, ...]:
    """The exact source lines of the requested entries, in request order; unknown ids are skipped.

    A class comes back whole: its own lines and all its members'.
    """
    by_id = {e.event_id: e for e in events}
    out: list[HydratedSpan] = []
    for eid in requested_ids:
        ev = by_id.get(eid)
        if ev is None or ev.path not in sources_by_path:
            continue
        end = ev.end_line
        if ev.kind == "class" or ev.container_end_line > end:
            end = max(
                [end, ev.container_end_line]
                + [m.end_line for m in events if m.path == ev.path and m.event_id.startswith(eid + ".")]
            )
        raw = "\n".join(_split_lines_lf(sources_by_path[ev.path])[ev.start_line - 1 : end])
        out.append(HydratedSpan(ev.event_id, ev.path, ev.start_line, end, raw, estimate_tokens(raw)))
    return tuple(out)


@dataclass(frozen=True)
class PrefixTurnResult:
    """KV-cache-aware turn output comparing append-only prefix stability vs. naive top re-renders."""

    turn_index: int
    prefix_sha256: str
    prefix_intact: bool
    cached_prefix_tokens: int
    appended_delta_tokens: int
    total_prompt_tokens: int
    effective_cached_cost: float
    naive_rerender_cost: float
    cache_savings_ratio: float
    prompt_text: str


class FrozenPrefixSession:
    """Append-only skeleton session that keeps KV prompt caches warm across intra-phase turns.

    - Turn 1 renders a deterministic base skeleton sorted by `(path, start_line, event_id)`
      and freezes its exact byte prefix (`prefix_sha256`).
    - Subsequent turns never rewrite bytes `0..len(prefix)`; hydrations, positional focus
      cues, and notes append strictly to the tail (deduplicated).
    - Call `reset_prefix(...)` only when crossing a phase or model-family switch where a KV
      cache does not transfer anyway.
    """

    def __init__(
        self,
        events: Sequence[SkeletonEvent],
        sources_by_path: Mapping[str, str],
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
        include_neighbors: bool = True,
        cache_read_weight: float = 0.10,
        cache_write_weight: float = 1.25,
    ) -> None:
        self.events = tuple(sorted(events, key=lambda e: (e.path, e.start_line, e.event_id)))
        self.sources_by_path = dict(sources_by_path)
        self.cache_read_weight = float(cache_read_weight)
        self.cache_write_weight = float(cache_write_weight)
        self.call_edges = extract_call_edges(self.events, self.sources_by_path) if include_neighbors else {}
        self.turn_index = 0
        self.prefix_busts = 0
        self.cache_hits = 0
        self._deltas: list[str] = []
        self._hydrated_seen: set[str] = set()
        self.frozen_prefix = ""
        self.prefix_sha256 = ""
        self.frozen_prefix_tokens = 0
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)

    def _neighbors_for(self, key_ids: Sequence[str]) -> tuple[str, ...]:
        nb: set[str] = set()
        for kid in key_ids:
            nb.update(self.call_edges.get(kid, ()))
        return tuple(sorted(nb))

    def _build_frozen_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec],
        sidechain_key_ids: Sequence[str],
        focus_ids: Sequence[str],
        task: str = "",
    ) -> None:
        comp = compress_skeleton(
            self.events,
            rack=rack,
            sidechain_key_ids=sidechain_key_ids,
            focus_ids=focus_ids,
            neighbor_ids=self._neighbors_for(sidechain_key_ids),
            task=task,
        )
        self.frozen_prefix = render_skeleton(comp, self.sources_by_path)
        self.prefix_sha256 = hashlib.sha256(self.frozen_prefix.encode("utf-8")).hexdigest()[:16]
        self.frozen_prefix_tokens = estimate_tokens(self.frozen_prefix)
        self._deltas = []
        self._hydrated_seen = {ce.event.event_id for ce in comp.events if ce.mode == "full"}

    def turn_one(self) -> PrefixTurnResult:
        """Emit Turn 1 (initial cache write of the frozen base skeleton)."""
        self.turn_index = 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=1,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )

    def append_delta(
        self,
        *,
        hydrate_ids: Sequence[str] = (),
        focus_cue_ids: Sequence[str] = (),
        note: str = "",
    ) -> PrefixTurnResult:
        """Append tail-only deltas while keeping bytes `0..len(frozen_prefix)` 100% cache-intact."""
        if self.turn_index == 0:
            self.turn_one()

        prior_prompt = self.frozen_prefix + "".join(self._deltas)
        prior_tokens = estimate_tokens(prior_prompt)

        new_chunks: list[str] = []
        to_pull = [eid for eid in (*focus_cue_ids, *hydrate_ids) if eid not in self._hydrated_seen]
        if focus_cue_ids:
            nb = [n for n in self._neighbors_for(focus_cue_ids) if n not in self._hydrated_seen]
            cue_hdr = f"\n# +FOCUS_CUE (bias-free pointer): {', '.join(focus_cue_ids)}"
            if nb:
                cue_hdr += f" | 1-hop neighbors: {', '.join(nb[:6])}"
            new_chunks.append(cue_hdr + "\n")
        if to_pull:
            spans = hydrate_spans(self.events, self.sources_by_path, to_pull)
            for sp in spans:
                self._hydrated_seen.add(sp.event_id)
                new_chunks.append(f"\n# +HYDRATE {sp.event_id} (L{sp.start_line}-L{sp.end_line})\n{sp.source}\n")
        if note.strip():
            new_chunks.append(f"\n# +DELTA_NOTE\n{note.strip()}\n")

        delta_block = "".join(new_chunks)
        if delta_block:
            self._deltas.append(delta_block)

        self.turn_index += 1
        self.cache_hits += 1
        full_prompt = self.frozen_prefix + "".join(self._deltas)
        assert full_prompt.startswith(self.frozen_prefix)
        delta_tok = estimate_tokens(delta_block) if delta_block else 0
        total_tok = estimate_tokens(full_prompt)
        eff_cost = round(prior_tokens * self.cache_read_weight + delta_tok * 1.0, 1)
        naive_cost = round(total_tok * self.cache_write_weight, 1)
        savings = round(naive_cost / max(0.1, eff_cost), 2)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=True,
            cached_prefix_tokens=prior_tokens,
            appended_delta_tokens=delta_tok,
            total_prompt_tokens=total_tok,
            effective_cached_cost=eff_cost,
            naive_rerender_cost=naive_cost,
            cache_savings_ratio=savings,
            prompt_text=full_prompt,
        )

    def reset_prefix(
        self,
        *,
        rack: Mapping[str, BandCompressorSpec] = DEFAULT_MULTIBAND_RACK,
        sidechain_key_ids: Sequence[str] = (),
        focus_ids: Sequence[str] = (),
        task: str = "",
    ) -> PrefixTurnResult:
        """Intentionally rebuild the frozen prefix (use across phase/model switches)."""
        self.prefix_busts += 1
        self._build_frozen_prefix(rack=rack, sidechain_key_ids=sidechain_key_ids, focus_ids=focus_ids, task=task)
        self.turn_index += 1
        cost = round(self.frozen_prefix_tokens * self.cache_write_weight, 1)
        return PrefixTurnResult(
            turn_index=self.turn_index,
            prefix_sha256=self.prefix_sha256,
            prefix_intact=False,
            cached_prefix_tokens=0,
            appended_delta_tokens=self.frozen_prefix_tokens,
            total_prompt_tokens=self.frozen_prefix_tokens,
            effective_cached_cost=cost,
            naive_rerender_cost=cost,
            cache_savings_ratio=1.0,
            prompt_text=self.frozen_prefix,
        )


# ------------------------------------------------------------------ command line


def _is_sensitive_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in _SENSITIVE_NAMES
        or name.startswith(".env.")
        or path.suffix.lower() in _SENSITIVE_SUFFIXES
    )


def _walk(path: Path) -> Iterator[Path]:
    """Yield supported non-sensitive files strictly inside `path` (refusing escaping symlinks and >2 MB files)."""
    if path.is_file():
        if not _is_sensitive_file(path) and path.stat().st_size <= MAX_SOURCE_BYTES:
            yield path
        return
    root_res = path.resolve()
    for p in sorted(path.rglob("*")):
        rel_parts = p.relative_to(path).parts
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel_parts[:-1]):
            continue
        if not p.is_file() or _is_sensitive_file(p):
            continue
        if p.suffix.lower() not in SUPPORTED_SKELETON_SUFFIXES and p.name not in SUPPORTED_SKELETON_FILENAMES:
            continue
        try:
            resolved = p.resolve()
            if not resolved.is_relative_to(root_res):
                continue
            if resolved.stat().st_size > MAX_SOURCE_BYTES:
                continue
        except OSError:
            continue
        yield p


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m prism",
        description="Print a token skeleton of code and Markdown files: one line per entry, with its line range.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Files, or folders to walk for supported code and Markdown files.")
    parser.add_argument("--task", default="", help="What you are about to do; the entries that match it best are shown in full.")
    parser.add_argument("--key", action="append", default=[], help="An entry id to show in full while everything else shrinks (repeatable).")
    parser.add_argument("--focus", action="append", default=[], help="An entry id to show in full (repeatable).")
    args = parser.parse_args(argv)

    sources: dict[str, str] = {}
    for root in args.paths:
        if not root.exists():
            parser.error(f"no such file or folder: {root}")
        for f in _walk(root):
            sources[f.as_posix()] = f.read_text(encoding="utf-8", errors="replace")
    events = [ev for rel, src in sources.items() for ev in extract_skeleton(src, rel)]
    if not events:
        print("No supported code or Markdown entries found.", file=sys.stderr)
        return 1
    comp = compress_skeleton(events, sidechain_key_ids=args.key, focus_ids=args.focus, task=args.task)
    sys.stdout.write(render_skeleton(comp, sources))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
