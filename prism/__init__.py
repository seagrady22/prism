"""Prism: compress source files into token skeletons, and hand minimal packets to agents.

- `prism.skeleton`: extract, compress and render Python, Markdown, TS/JS, Rust, SQL, and C/C++
  skeletons; keep KV-cache prefixes frozen (`FrozenPrefixSession`); hydrate exact spans.
- `prism.bands`: the twelve bands and the per-band compressor the skeleton uses.
- `prism.hub`: a local broker that builds node packets and runs agent CLIs (imported on first use).

Zero external dependencies in `prism/` (Python standard library only).
Research code (spectra, envelopes, live knob telemetry, fluid view, WordNet experiments) lives in `lab/`.
"""
__version__ = "0.26.0"

import os as _os
import sys as _sys
from types import MappingProxyType as _MappingProxyType

# `python -m prism` puts the current folder before Python's own library. A project's secrets.py or random.py would run
# there in place of Python's, so the folder goes before anything else is imported. Prism's own repository may stay.
def _drop_project_cwd_on_dash_m() -> None:
    if _sys.argv[:1] != ["-m"]:
        return
    if getattr(_sys.flags, "safe_path", False) or getattr(_sys.flags, "isolated", False):
        return
    if len(_sys.orig_argv) <= len(_sys.argv):
        return
    raw = _sys.orig_argv[-len(_sys.argv)]
    if raw.startswith("-"):
        m_pos = raw.find("m")
        if m_pos < 1 or any(ch not in "bBdEiIOPqsSuvx" for ch in raw[1:m_pos]):
            return
        module = raw[m_pos + 1 :]
    else:
        module = raw
    if module.split(".", 1)[0] != "prism":
        return
    try:
        cwd = _os.getcwd()
    except OSError:
        return
    if _sys.path[:1] != [cwd]:
        return
    repo_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    try:
        same_repo = _os.path.samefile(_sys.path[0], repo_root)
    except OSError:
        same_repo = _os.path.normcase(_os.path.realpath(_sys.path[0])) == _os.path.normcase(_os.path.realpath(repo_root))
    if not same_repo:
        del _sys.path[0]


_drop_project_cwd_on_dash_m()
del _drop_project_cwd_on_dash_m

ONTOLOGY_MAP = _MappingProxyType(
    {
        "axes": ("empty_frame",),
        "core": ("PrimePeriodicTable", "SuspectPrime", "PrimeLobeIndex"),
        "crystal": ("FrozenPrefixSession",),
        "condense": ("extract_skeleton", "analyze_sources_primes", "condense_molecule"),
        "envelope": ("InflatedSpan", "CompositeMolecule"),
        "lobe": ("WireframeNode", "extract_ast_seam_edges", "extract_call_edges"),
        "expand": ("expand_lobe", "inflate_spans", "expand_to_floor"),
        "resolve": ("hydrate_spans",),
        "fission": ("fission_prime",),
        "eject": ("gorkov_acoustic_focus",),
        "resonate": ("find_resonant_twins",),
        "equilibrate": ("EQUILIBRATE_SELF_CONTAINED", "EQUILIBRATE_EXACT_COVER"),
        "quench": ("QUENCH_BUDGET_CAP", "QUENCH_STEP_CAP"),
    }
)

from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    SE_MAJOR_MINOR_PAIRS,
    SE_TWELVE_BINS,
    BandCompressorSpec,
    MultibandResult,
    multiband_compress_bands,
)
from prism.skeleton import (
    MAX_SOURCE_BYTES,
    SUPPORTED_SKELETON_SUFFIXES,
    CompressedEvent,
    CompressedSkeleton,
    FrozenPrefixSession,
    HydratedSpan,
    PrefixTurnResult,
    SkeletonEvent,
    assign_relative_tiers,
    compress_skeleton,
    estimate_tokens,
    extract_ast_seam_edges,
    extract_call_edges,
    extract_cpp_skeleton,
    extract_file_skeleton,
    extract_markdown_skeleton,
    extract_python_skeleton,
    extract_rust_skeleton,
    extract_skeleton,
    extract_sql_skeleton,
    extract_ts_skeleton,
    hydrate_spans,
    infer_se_band,
    render_skeleton,
)

__all__ = [
    "ONTOLOGY_MAP",
    "SE_MAJOR_MINOR_PAIRS",
    "SE_TWELVE_BINS",
    "SE_BIN_KEYS",
    "BandCompressorSpec",
    "MultibandResult",
    "DEFAULT_MULTIBAND_RACK",
    "multiband_compress_bands",
    "SUPPORTED_SKELETON_SUFFIXES",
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
    "extract_ast_seam_edges",
    "extract_call_edges",
    "assign_relative_tiers",
    "compress_skeleton",
    "render_skeleton",
    "hydrate_spans",
    "NodeSpec",
    "AskItem",
    "AgentAdapter",
    "NodeBroker",
    "HubServer",
    "TOKEN_HEADER",
    "DEFAULT_ADAPTERS",
    "start_broker_process",
    "detect_installed_adapters",
    "build_minimal_node_packet",
    "render_hyper_workspace_script",
    "run_repo_xray",
    "format_xray_report",
    "scan_eval_grader_scars",
    "scan_dataset_pipeline_scars",
    "scan_triad_gaps",
    "measure_compression_density",
    "audit_triad_repo_spectral",
    "DEFENSIVE_RECIPES",
    "scan_python_defects",
    "scan_boundary_defects",
    "assess_security_posture",
    "assess_patch_quality",
    "format_timelapse_report",
    "trace_commit_timelapses",
    "trace_security_timelapse",
    "GuardRule",
    "GuardTally",
    "GuardLedger",
    "PRISM_GUARD_RULES",
    "readiness_summary",
    "audit_prism_guard_rules",
    "PDN_VERSION",
    "DriverManeuver",
    "DriverTrip",
    "encode_maneuver",
    "parse_maneuver",
    "encode_trip",
    "parse_trip",
    "brake_survival_check",
    "hash_target_paths",
    "explain_maneuver",
    "PrismAuditLedger",
    "AuditChainVerification",
    "verify_audit_chain",
    "AgentFingerprint",
    "classify_trip_road",
    "compute_sideband_entropy",
    "fold_trip_contacts",
    "cluster_verbs_blind",
    "cluster_trips_blind",
    "format_cluster_report",
    "ingest_sources",
    "build_fingerprints_by_model",
    "compare_fingerprints",
    "track_fingerprint_drift",
    "identify_driver",
    "evaluate_leave_one_out",
    "format_fingerprint_report",
    "extract_stop_brakes",
    "audit_stop_brake_survival",
    "apply_stop_brake_pinning",
    "classify_line_blast_slot",
    "score_diff_blast_radius",
    "tokenize_unicode_morphemes",
    "blind_laplacian_poles",
    "compute_3d_contact_12x12",
    "find_fiedler_hinge_scissors",
    "compute_git_evolutionary_ms",
    "check_diff_touches_heme_core",
    "splice_interleaved_log",
    "splice_mixed_source",
    "CochangeHistory",
    "FocusContext",
    "LambdaphoneSpec",
    "FocusHit",
    "FocusResult",
    "DEFAULT_LAMBDAPHONES",
    "tokenize_code_terms",
    "build_git_cochange",
    "score_bm25_lexical",
    "score_norm_adj_d12",
    "score_test_sibling",
    "score_cosine_cochange",
    "focus_lambdaphones",
    "focus_repo",
    "ICOSAHEDRON_VERTICES",
    "ICOSAHEDRON_ADJACENCY",
    "PLATONIC_SHELL_LAMBDAS",
    "PlatonicSpectrum",
    "SequenceFFTSpectrum",
    "platonic_harmonic_transform",
    "fft_bin_signal",
    "line_density_signal",
    "analyze_source_fft",
    "FACET_KEYS",
    "BlindNormalization",
    "BlindSkeletonResult",
    "PhaseDeltaFinding",
    "alpha_normalize_source",
    "alpha_normalize_signature",
    "render_blind_skeleton",
    "analyze_name_prime_delta",
    "audit_source_phase_delta",
    "format_phase_delta_report",
    "DialogueNarrationSplit",
    "ParagraphFFTSpectrum",
    "StructuralHubReport",
    "SubtextPhaseDelta",
    "NarrativeChord",
    "NarrativeChordReport",
    "NarrativeBandSpectrum",
    "NarrativeArcSlice",
    "NarrativeReport",
    "split_paragraphs",
    "split_dialogue_narration",
    "analyze_paragraph_fft",
    "analyze_structural_hubs",
    "analyze_subtext_phase_delta",
    "extract_narrative_chords",
    "compute_narrative_band_spectrum",
    "analyze_narrative_arc",
    "extract_narrative_skeleton",
    "analyze_narrative",
    "compare_narratives",
    "format_narrative_report",
    "format_narrative_comparison",
    "COMPUTE_ATOMS",
    "INVARIANT_ELEMENTS",
    "FunctionMolecule",
    "FunctionIsomer",
    "FunctionReaction",
    "UnitError",
    "ComputeQuantity",
    "ConservationIssue",
    "ConservationReport",
    "CrossoverResult",
    "classify_blind_valence",
    "analyze_function_chemistry",
    "analyze_paths_chemistry",
    "find_isomers",
    "find_reactions",
    "format_chemistry_report",
    "check_refactor_conservation",
    "balance_flow",
    "solve_crossover_equilibrium",
    "VALENCE_TRANSITION_MATRIX",
    "ValenceProfile",
    "analyze_valence_profile",
    "classify_valence_transition",
    "TransmutationEvent",
    "TransmutationReport",
    "check_transmutation_conservation",
    "HalfLifeResult",
    "decay_value",
    "fit_half_life",
    "solve_bateman_chain",
    "CriticalityReport",
    "compute_criticality",
    "ShieldingBarrier",
    "ShieldingReport",
    "BARRIER_PRESETS",
    "evaluate_shielding",
    "RadiationSpectrum",
    "strip_comments_and_strings",
    "classify_boundary_radiation",
    "measure_event_radiation",
    "PLATONIC_SOLID_SPECTRA",
    "TRANSPORT_12_CHANNELS",
    "match_platonic_solid",
    "lift_transport_graph",
    "disassemble_native_functions",
    "analyze_binary_functions",
    "JUST_INTERVALS",
    "TopologyReport",
    "CheegerCutReport",
    "WaveguideSeam",
    "WaveguideReport",
    "GroupDelayReport",
    "analyze_graph_topology",
    "compute_cheeger_cut",
    "analyze_waveguide_impedance",
    "measure_group_delay",
    "order_for_min_group_delay",
    "analyze_paths_topology",
    "format_topology_report",
    "InformationProfile",
    "DivergenceReport",
    "CrossLanguageCoupling",
    "RateDistortionItem",
    "RateDistortionPlan",
    "GibbsRefactorReport",
    "LandauerErasureReport",
    "compute_information_profile",
    "compute_js_divergence",
    "compute_cross_language_mi",
    "optimize_rate_distortion_budget",
    "evaluate_gibbs_refactor",
    "measure_landauer_erasure",
    "analyze_paths_thermo",
    "format_thermo_report",
    "COMMUTATOR_PAIRS",
    "WLSignature",
    "FunctionFingerprint",
    "ChiralInversion",
    "CounterpointComparison",
    "IsomerGroup",
    "IsomerReport",
    "wl_graph_hash",
    "fingerprint_function_structure",
    "audit_chiral_commutators",
    "classify_counterpoint_pair",
    "detect_structural_isomers",
    "analyze_paths_isomers",
    "format_isomer_report",
    "AbsorbingContainmentReport",
    "ImpulseResponseReport",
    "CatalystNode",
    "KineticsReport",
    "WassersteinReport",
    "analyze_absorbing_containment",
    "compute_impulse_response",
    "analyze_catalysis_and_bottlenecks",
    "compute_wasserstein_1d",
    "analyze_paths_kinetics",
    "format_kinetics_report",
    "StoichiometryReport",
    "ReactionBalanceReport",
    "RationalMeterReport",
    "ResourceAuditReport",
    "rational_rref",
    "rational_nullspace",
    "analyze_stoichiometry",
    "balance_reaction",
    "bjorklund_rhythm",
    "analyze_rational_meter",
    "audit_resource_stoichiometry",
    "analyze_paths_stoich",
    "format_stoich_report",
    "BARK_BAND_ORDER",
    "BandMaskingState",
    "MaskingReport",
    "LoudnessReport",
    "FisherRaoReport",
    "PsychoBudgetReport",
    "schroeder_spreading_db",
    "analyze_psychoacoustic_masking",
    "compute_fisher_rao_distance",
    "analyze_loudness_dynamics",
    "allocate_psychoacoustic_budget",
    "analyze_paths_psycho",
    "format_psycho_report",
    "FIELD_AXES",
    "JacobiEigenReport",
    "KuramotoReport",
    "CoupledHotspot",
    "ResonanceReport",
    "jacobi_symmetric_eigen",
    "compute_kuramoto_order",
    "analyze_coupled_resonance",
    "analyze_paths_resonance",
    "format_resonance_report",
    "FLUOROPHORE_PANEL",
    "DETECTOR_CHANNELS_NM",
    "LASER_PRESETS_NM",
    "FluorophoreSpec",
    "FretPair",
    "UnmixReport",
    "ProteinFoldReport",
    "TaggedCodeProfile",
    "gaussian_spectral_response",
    "build_spillover_matrix",
    "compute_fret_efficiency",
    "nnls_unmix",
    "excite_fluorophores",
    "tag_source_fluorophores",
    "identify_protein_fold",
    "analyze_paths_fluor",
    "format_fluor_report",
    "FURNACE_OPCODES",
    "HARVEST_MODES",
    "RATCHET_DIRECTIONS",
    "WIEN_B_NM_K",
    "FurnaceInstruction",
    "FocusedStream",
    "AcousticFocusReport",
    "RadiationTelemetry",
    "FurnaceTraceStep",
    "FurnaceResult",
    "ContentionBenchmarkCase",
    "ContentionBenchmarkReport",
    "WireframeNode",
    "InflatedSpan",
    "ResonantTwin",
    "InflationReport",
    "PrimeLobeIndex",
    "gorkov_contrast_factor",
    "gorkov_acoustic_focus",
    "parse_furnace_program",
    "run_furnace",
    "run_ratchet_sort",
    "run_zone_refine_sort",
    "benchmark_contention_sort",
    "analyze_paths_focus",
    "inflate_spans",
    "build_prime_lobe_index",
    "expand_lobe",
    "find_resonant_twins",
    "analyze_paths_lobe",
    "format_furnace_report",
    "MAX_DENSITY_FIELD",
    "MAX_EXPONENT",
    "MAX_MOLECULE_BITS",
    "FIELD0_PRIME_COUNT",
    "PERIODIC_ELEMENTS",
    "PeriodicElement",
    "ConceptSpec",
    "SuspectPrime",
    "CompositeMolecule",
    "CompressionBenchmark",
    "PrimePeriodicTable",
    "is_prime",
    "primes_in_field",
    "prime_to_field_slot",
    "field_slot_to_prime",
    "format_density_addr",
    "parse_density_addr",
    "prime_index",
    "nth_prime",
    "atomic_element",
    "prime_to_element",
    "element_to_prime",
    "encode_periodic_formula",
    "parse_periodic_formula",
    "factorize_molecule",
    "factors_to_int",
    "molar_mass_bits",
    "extract_equation_concepts",
    "build_periodic_prime_table",
    "expand_to_floor",
    "condense_molecule",
    "fission_prime",
    "molecule_gcd",
    "molecule_lcm",
    "molecule_contains",
    "benchmark_prime_compression",
    "analyze_sources_primes",
    "analyze_paths_primes",
    "format_prime_report",
    "HELIX_MODES",
    "SINGLE_PARTNERS",
    "DEFAULT_DOUBLE_PARTNERS",
    "DEFAULT_QUAD_PARTNERS",
    "SPL_FLAVORS",
    "SPL_BACKENDS",
    "BUILTIN_DATASETS",
    "DatasetSpec",
    "HelixTurn",
    "HelixOrbitReport",
    "ensure_helix_ring",
    "extract_shot_angle",
    "step_helix_one_degree",
    "iterate_helix_angles",
    "measure_model_shot_angle",
    "analyze_helix_orbit",
    "format_helix_report",
    "build_spl_helix_spec",
    "run_spl_gate",
    "build_staggered_spacetime_cell",
    "extract_tar_bytes_safely",
    "materialize_git_snapshot",
    "build_per_agent_spl_specs",
    "run_per_agent_spl_pool",
    "reconcile_helix_verdicts",
    "ModelCandidate",
    "MODEL_ROSTER",
    "PROPAGATION_ACTIONS",
    "resolve_model_candidate",
    "parse_model_pool",
    "sample_random_pair",
    "sample_random_quad",
    "analyze_branch_divergence",
    "build_disagreement_pipe_packet",
    "materialize_causal_cone",
    "compute_snapshot_energy",
    "energy_strictly_improves",
    "propose_ac_refinement",
    "suggest_blame_anchor",
    "record_recursive_stats",
    "summarize_recursive_stats",
    "format_stats_leaderboard",
    "format_recursive_helix_report",
    "run_recursive_helix",
    "SelfHealPolicy",
    "QuadrantCorridor",
    "build_quadrant_corridors",
    "corridor_index_for_angle",
    "clamp_angle_to_corridor",
    "seek_best_corridor_angle",
    "self_heal_helix_ring",
    "format_self_heal_report",
    "VirtioSecretProxyRelay",
    "StreamProxyTransport",
    "HTTPProxyTransport",
    "SPLGuestToolbox",
    "run_spl_agent_loop",
    "parse_agent_verdict",
    "assert_zero_real_keys_in_env",
    "validate_proxy_frame",
    "build_virtio_qemu_args",
    "list_local_datasets",
    "index_local_datasets",
    "pull_local_datasets",
    "verify_local_datasets",
    "run_helix",
    "run_double_helix",
    "SCOPE_CHOICES",
    "extract_membrane",
    "extract_membrane_from_repo",
    "recommend_scope",
    "STAMP_VERSION",
    "LENSES",
    "LENS_ORDER",
    "LENS_STEERING_FRAMES",
    "SpectralStamp",
    "stamp_text",
    "compare_stamps",
    "extract_ac_skeleton",
    "extract_implicit_skeleton",
    "build_modulation_prompt",
    "parse_modulation_json",
    "audit_modulated_spectrum",
    "modulate_from_basis",
    "format_stamp_card",
    "format_modulation_report",
]

_HUB_EXPORTS = frozenset({
    "NodeSpec",
    "AskItem",
    "AgentAdapter",
    "NodeBroker",
    "HubServer",
    "TOKEN_HEADER",
    "DEFAULT_ADAPTERS",
    "start_broker_process",
    "detect_installed_adapters",
    "build_minimal_node_packet",
    "render_hyper_workspace_script",
})

_CLI_EXPORTS = frozenset({"run_repo_xray", "format_xray_report"})
_LLM_ANATOMY_EXPORTS = frozenset({
    "scan_eval_grader_scars",
    "scan_dataset_pipeline_scars",
    "scan_triad_gaps",
    "measure_compression_density",
    "audit_triad_repo_spectral",
})
_DEFECTS_EXPORTS = frozenset({
    "DEFENSIVE_RECIPES",
    "scan_python_defects",
    "scan_boundary_defects",
    "assess_security_posture",
})
_TIMELAPSE_EXPORTS = frozenset({
    "assess_patch_quality",
    "format_timelapse_report",
    "trace_commit_timelapses",
    "trace_security_timelapse",
})
_GUARD_TALLIES_EXPORTS = frozenset({
    "GuardRule",
    "GuardTally",
    "GuardLedger",
    "PRISM_GUARD_RULES",
    "readiness_summary",
    "audit_prism_guard_rules",
})
_DRIVER_LANG_EXPORTS = frozenset({
    "PDN_VERSION",
    "DriverManeuver",
    "DriverTrip",
    "encode_maneuver",
    "parse_maneuver",
    "encode_trip",
    "parse_trip",
    "brake_survival_check",
    "hash_target_paths",
    "explain_maneuver",
})
_AUDIT_LEDGER_EXPORTS = frozenset({
    "PrismAuditLedger",
    "AuditChainVerification",
    "verify_audit_chain",
})
_FINGERPRINTS_EXPORTS = frozenset({
    "AgentFingerprint",
    "classify_trip_road",
    "compute_sideband_entropy",
    "fold_trip_contacts",
    "cluster_verbs_blind",
    "cluster_trips_blind",
    "format_cluster_report",
    "ingest_sources",
    "build_fingerprints_by_model",
    "compare_fingerprints",
    "track_fingerprint_drift",
    "identify_driver",
    "evaluate_leave_one_out",
    "format_fingerprint_report",
})
_BIO_PRIMITIVES_EXPORTS = frozenset({
    "extract_stop_brakes",
    "audit_stop_brake_survival",
    "apply_stop_brake_pinning",
    "classify_line_blast_slot",
    "score_diff_blast_radius",
    "tokenize_unicode_morphemes",
    "blind_laplacian_poles",
    "compute_3d_contact_12x12",
    "find_fiedler_hinge_scissors",
    "compute_git_evolutionary_ms",
    "check_diff_touches_heme_core",
    "splice_interleaved_log",
    "splice_mixed_source",
})
_LAMBDAPHONE_EXPORTS = frozenset({
    "CochangeHistory",
    "FocusContext",
    "LambdaphoneSpec",
    "FocusHit",
    "FocusResult",
    "DEFAULT_LAMBDAPHONES",
    "tokenize_code_terms",
    "build_git_cochange",
    "score_bm25_lexical",
    "score_norm_adj_d12",
    "score_test_sibling",
    "score_cosine_cochange",
    "focus_lambdaphones",
    "focus_repo",
})
_PLATONIC_HZ_EXPORTS = frozenset({
    "ICOSAHEDRON_VERTICES",
    "ICOSAHEDRON_ADJACENCY",
    "PLATONIC_SHELL_LAMBDAS",
    "PlatonicSpectrum",
    "SequenceFFTSpectrum",
    "platonic_harmonic_transform",
    "fft_bin_signal",
    "line_density_signal",
    "analyze_source_fft",
})
_BLIND_PRIME_EXPORTS = frozenset({
    "FACET_KEYS",
    "BlindNormalization",
    "BlindSkeletonResult",
    "PhaseDeltaFinding",
    "alpha_normalize_source",
    "alpha_normalize_signature",
    "render_blind_skeleton",
    "analyze_name_prime_delta",
    "audit_source_phase_delta",
    "format_phase_delta_report",
})
_NARRATIVE_EXPORTS = frozenset({
    "DialogueNarrationSplit",
    "ParagraphFFTSpectrum",
    "StructuralHubReport",
    "SubtextPhaseDelta",
    "NarrativeChord",
    "NarrativeChordReport",
    "NarrativeBandSpectrum",
    "NarrativeArcSlice",
    "NarrativeReport",
    "split_paragraphs",
    "split_dialogue_narration",
    "analyze_paragraph_fft",
    "analyze_structural_hubs",
    "analyze_subtext_phase_delta",
    "extract_narrative_chords",
    "compute_narrative_band_spectrum",
    "analyze_narrative_arc",
    "extract_narrative_skeleton",
    "analyze_narrative",
    "compare_narratives",
    "format_narrative_report",
    "format_narrative_comparison",
})
_FUNC_CHEM_EXPORTS = frozenset({
    "COMPUTE_ATOMS",
    "INVARIANT_ELEMENTS",
    "FunctionMolecule",
    "FunctionIsomer",
    "FunctionReaction",
    "UnitError",
    "ComputeQuantity",
    "ConservationIssue",
    "ConservationReport",
    "CrossoverResult",
    "classify_blind_valence",
    "analyze_function_chemistry",
    "analyze_paths_chemistry",
    "find_isomers",
    "find_reactions",
    "format_chemistry_report",
    "check_refactor_conservation",
    "balance_flow",
    "solve_crossover_equilibrium",
    "VALENCE_TRANSITION_MATRIX",
    "ValenceProfile",
    "analyze_valence_profile",
    "classify_valence_transition",
    "TransmutationEvent",
    "TransmutationReport",
    "check_transmutation_conservation",
    "HalfLifeResult",
    "decay_value",
    "fit_half_life",
    "solve_bateman_chain",
    "CriticalityReport",
    "compute_criticality",
    "ShieldingBarrier",
    "ShieldingReport",
    "BARRIER_PRESETS",
    "evaluate_shielding",
})
_RADIATION_EXPORTS = frozenset({
    "RadiationSpectrum",
    "strip_comments_and_strings",
    "classify_boundary_radiation",
    "measure_event_radiation",
})
_BINARY_XRAY_EXPORTS = frozenset({
    "PLATONIC_SOLID_SPECTRA",
    "TRANSPORT_12_CHANNELS",
    "match_platonic_solid",
    "lift_transport_graph",
    "disassemble_native_functions",
    "analyze_binary_functions",
})
_HARMONICS_EXPORTS = frozenset({
    "JUST_INTERVALS",
    "TopologyReport",
    "CheegerCutReport",
    "WaveguideSeam",
    "WaveguideReport",
    "GroupDelayReport",
    "analyze_graph_topology",
    "compute_cheeger_cut",
    "analyze_waveguide_impedance",
    "measure_group_delay",
    "order_for_min_group_delay",
    "analyze_paths_topology",
    "format_topology_report",
})
_THERMO_EXPORTS = frozenset({
    "InformationProfile",
    "DivergenceReport",
    "CrossLanguageCoupling",
    "RateDistortionItem",
    "RateDistortionPlan",
    "GibbsRefactorReport",
    "LandauerErasureReport",
    "compute_information_profile",
    "compute_js_divergence",
    "compute_cross_language_mi",
    "optimize_rate_distortion_budget",
    "evaluate_gibbs_refactor",
    "measure_landauer_erasure",
    "analyze_paths_thermo",
    "format_thermo_report",
})
_ISOMERS_EXPORTS = frozenset({
    "COMMUTATOR_PAIRS",
    "WLSignature",
    "FunctionFingerprint",
    "ChiralInversion",
    "CounterpointComparison",
    "IsomerGroup",
    "IsomerReport",
    "wl_graph_hash",
    "fingerprint_function_structure",
    "audit_chiral_commutators",
    "classify_counterpoint_pair",
    "detect_structural_isomers",
    "analyze_paths_isomers",
    "format_isomer_report",
})

_KINETICS_EXPORTS = frozenset({
    "AbsorbingContainmentReport",
    "ImpulseResponseReport",
    "CatalystNode",
    "KineticsReport",
    "WassersteinReport",
    "analyze_absorbing_containment",
    "compute_impulse_response",
    "analyze_catalysis_and_bottlenecks",
    "compute_wasserstein_1d",
    "analyze_paths_kinetics",
    "format_kinetics_report",
})

_STOICH_EXPORTS = frozenset({
    "StoichiometryReport",
    "ReactionBalanceReport",
    "RationalMeterReport",
    "ResourceAuditReport",
    "rational_rref",
    "rational_nullspace",
    "analyze_stoichiometry",
    "balance_reaction",
    "bjorklund_rhythm",
    "analyze_rational_meter",
    "audit_resource_stoichiometry",
    "analyze_paths_stoich",
    "format_stoich_report",
})

_PSYCHO_EXPORTS = frozenset({
    "BARK_BAND_ORDER",
    "BandMaskingState",
    "MaskingReport",
    "LoudnessReport",
    "FisherRaoReport",
    "PsychoBudgetReport",
    "schroeder_spreading_db",
    "analyze_psychoacoustic_masking",
    "compute_fisher_rao_distance",
    "analyze_loudness_dynamics",
    "allocate_psychoacoustic_budget",
    "analyze_paths_psycho",
    "format_psycho_report",
})

_RESONANCE_EXPORTS = frozenset({
    "FIELD_AXES",
    "JacobiEigenReport",
    "KuramotoReport",
    "CoupledHotspot",
    "ResonanceReport",
    "jacobi_symmetric_eigen",
    "compute_kuramoto_order",
    "analyze_coupled_resonance",
    "analyze_paths_resonance",
    "format_resonance_report",
})

_FLUOR_EXPORTS = frozenset({
    "FLUOROPHORE_PANEL",
    "DETECTOR_CHANNELS_NM",
    "LASER_PRESETS_NM",
    "FluorophoreSpec",
    "FretPair",
    "UnmixReport",
    "ProteinFoldReport",
    "TaggedCodeProfile",
    "gaussian_spectral_response",
    "build_spillover_matrix",
    "compute_fret_efficiency",
    "nnls_unmix",
    "excite_fluorophores",
    "tag_source_fluorophores",
    "identify_protein_fold",
    "analyze_paths_fluor",
    "format_fluor_report",
})

_FURNACE_EXPORTS = frozenset({
    "FURNACE_OPCODES",
    "HARVEST_MODES",
    "RATCHET_DIRECTIONS",
    "WIEN_B_NM_K",
    "FurnaceInstruction",
    "FocusedStream",
    "AcousticFocusReport",
    "RadiationTelemetry",
    "FurnaceTraceStep",
    "FurnaceResult",
    "ContentionBenchmarkCase",
    "ContentionBenchmarkReport",
    "WireframeNode",
    "InflatedSpan",
    "ResonantTwin",
    "InflationReport",
    "PrimeLobeIndex",
    "gorkov_contrast_factor",
    "gorkov_acoustic_focus",
    "parse_furnace_program",
    "run_furnace",
    "run_ratchet_sort",
    "run_zone_refine_sort",
    "benchmark_contention_sort",
    "analyze_paths_focus",
    "inflate_spans",
    "build_prime_lobe_index",
    "expand_lobe",
    "find_resonant_twins",
    "analyze_paths_lobe",
    "format_furnace_report",
})
_PRIMES_EXPORTS = frozenset({
    "MAX_DENSITY_FIELD",
    "MAX_EXPONENT",
    "MAX_MOLECULE_BITS",
    "FIELD0_PRIME_COUNT",
    "PERIODIC_ELEMENTS",
    "PeriodicElement",
    "ConceptSpec",
    "SuspectPrime",
    "CompositeMolecule",
    "CompressionBenchmark",
    "PrimePeriodicTable",
    "is_prime",
    "primes_in_field",
    "prime_to_field_slot",
    "field_slot_to_prime",
    "format_density_addr",
    "parse_density_addr",
    "prime_index",
    "nth_prime",
    "atomic_element",
    "prime_to_element",
    "element_to_prime",
    "encode_periodic_formula",
    "parse_periodic_formula",
    "factorize_molecule",
    "factors_to_int",
    "molar_mass_bits",
    "extract_equation_concepts",
    "build_periodic_prime_table",
    "expand_to_floor",
    "condense_molecule",
    "fission_prime",
    "molecule_gcd",
    "molecule_lcm",
    "molecule_contains",
    "benchmark_prime_compression",
    "analyze_sources_primes",
    "analyze_paths_primes",
    "format_prime_report",
})

_HELIX_EXPORTS = frozenset({
    "HELIX_MODES",
    "SINGLE_PARTNERS",
    "DEFAULT_DOUBLE_PARTNERS",
    "DEFAULT_QUAD_PARTNERS",
    "SPL_FLAVORS",
    "SPL_BACKENDS",
    "BUILTIN_DATASETS",
    "DatasetSpec",
    "HelixTurn",
    "HelixOrbitReport",
    "ensure_helix_ring",
    "extract_shot_angle",
    "step_helix_one_degree",
    "iterate_helix_angles",
    "measure_model_shot_angle",
    "analyze_helix_orbit",
    "format_helix_report",
    "build_staggered_spacetime_cell",
    "list_local_datasets",
    "index_local_datasets",
    "pull_local_datasets",
    "verify_local_datasets",
    "run_helix",
    "run_double_helix",
})

_HELIX_SPL_EXPORTS = frozenset({
    "build_spl_helix_spec",
    "run_spl_gate",
    "extract_tar_bytes_safely",
    "materialize_git_snapshot",
    "build_per_agent_spl_specs",
    "run_per_agent_spl_pool",
    "compute_spectral_spread",
    "reconcile_helix_verdicts",
})

_HELIX_RECURSIVE_EXPORTS = frozenset({
    "ModelCandidate",
    "MODEL_ROSTER",
    "PROPAGATION_ACTIONS",
    "resolve_model_candidate",
    "parse_model_pool",
    "sample_random_pair",
    "sample_random_quad",
    "analyze_branch_divergence",
    "build_disagreement_pipe_packet",
    "materialize_causal_cone",
    "compute_snapshot_energy",
    "energy_strictly_improves",
    "propose_ac_refinement",
    "suggest_blame_anchor",
    "record_recursive_stats",
    "summarize_recursive_stats",
    "format_stats_leaderboard",
    "format_recursive_helix_report",
    "run_recursive_helix",
})

_HELIX_SELF_HEAL_EXPORTS = frozenset({
    "SelfHealPolicy",
    "QuadrantCorridor",
    "build_quadrant_corridors",
    "corridor_index_for_angle",
    "clamp_angle_to_corridor",
    "seek_best_corridor_angle",
    "self_heal_helix_ring",
    "format_self_heal_report",
})

_SPL_AGENT_EXPORTS = frozenset({
    "VirtioSecretProxyRelay",
    "StreamProxyTransport",
    "HTTPProxyTransport",
    "SPLGuestToolbox",
    "run_spl_agent_loop",
    "parse_agent_verdict",
    "assert_zero_real_keys_in_env",
    "validate_proxy_frame",
    "build_virtio_qemu_args",
})

_MEMBRANE_EXPORTS = frozenset({
    "SCOPE_CHOICES",
    "extract_membrane",
    "extract_membrane_from_repo",
    "recommend_scope",
})
_SPECTRUM_MOD_EXPORTS = frozenset({
    "STAMP_VERSION",
    "LENSES",
    "LENS_ORDER",
    "LENS_STEERING_FRAMES",
    "SpectralStamp",
    "stamp_text",
    "compare_stamps",
    "extract_ac_skeleton",
    "extract_implicit_skeleton",
    "build_modulation_prompt",
    "parse_modulation_json",
    "audit_modulated_spectrum",
    "modulate_from_basis",
    "format_stamp_card",
    "format_modulation_report",
})


def __getattr__(name: str):
    if name in _HUB_EXPORTS:
        from prism import hub
        return getattr(hub, name)
    if name in _CLI_EXPORTS:
        from prism import cli
        return getattr(cli, name)
    if name in _LLM_ANATOMY_EXPORTS:
        from prism import llm_anatomy
        return getattr(llm_anatomy, name)
    if name in _DEFECTS_EXPORTS:
        from prism import defects
        return getattr(defects, name)
    if name in _TIMELAPSE_EXPORTS:
        from prism import timelapse
        return getattr(timelapse, name)
    if name in _GUARD_TALLIES_EXPORTS:
        from prism import guard_tallies
        return getattr(guard_tallies, name)
    if name in _DRIVER_LANG_EXPORTS:
        from prism import driver_lang
        return getattr(driver_lang, name)
    if name in _AUDIT_LEDGER_EXPORTS:
        from prism import audit_ledger
        return getattr(audit_ledger, name)
    if name in _FINGERPRINTS_EXPORTS:
        from prism import fingerprints
        return getattr(fingerprints, name)
    if name in _BIO_PRIMITIVES_EXPORTS:
        from prism import bio_primitives
        return getattr(bio_primitives, name)
    if name in _LAMBDAPHONE_EXPORTS:
        from prism import lambdaphone
        return getattr(lambdaphone, name)
    if name in _PLATONIC_HZ_EXPORTS:
        from prism import platonic_hz
        return getattr(platonic_hz, name)
    if name in _BLIND_PRIME_EXPORTS:
        from prism import blind_prime
        return getattr(blind_prime, name)
    if name in _NARRATIVE_EXPORTS:
        from prism import narrative
        return getattr(narrative, name)
    if name in _FUNC_CHEM_EXPORTS:
        from prism import func_chem
        return getattr(func_chem, name)
    if name in _RADIATION_EXPORTS:
        from prism import radiation
        return getattr(radiation, name)
    if name in _BINARY_XRAY_EXPORTS:
        from prism import binary_xray
        return getattr(binary_xray, name)
    if name in _HARMONICS_EXPORTS:
        from prism import harmonics
        return getattr(harmonics, name)
    if name in _THERMO_EXPORTS:
        from prism import thermo
        return getattr(thermo, name)
    if name in _ISOMERS_EXPORTS:
        from prism import isomers
        return getattr(isomers, name)
    if name in _KINETICS_EXPORTS:
        from prism import kinetics
        return getattr(kinetics, name)
    if name in _STOICH_EXPORTS:
        from prism import stoich
        return getattr(stoich, name)
    if name in _PSYCHO_EXPORTS:
        from prism import psycho
        return getattr(psycho, name)
    if name in _RESONANCE_EXPORTS:
        from prism import resonance
        return getattr(resonance, name)
    if name in _FLUOR_EXPORTS:
        from prism import fluor
        return getattr(fluor, name)
    if name in _FURNACE_EXPORTS:
        from prism import furnace
        return getattr(furnace, name)
    if name in _PRIMES_EXPORTS:
        from prism import primes
        return getattr(primes, name)
    if name in _HELIX_EXPORTS:
        from prism import helix
        return getattr(helix, name)
    if name in _HELIX_SPL_EXPORTS:
        from prism import helix_spl
        return getattr(helix_spl, name)
    if name in _HELIX_RECURSIVE_EXPORTS:
        from prism import helix_recursive
        return getattr(helix_recursive, name)
    if name in _HELIX_SELF_HEAL_EXPORTS:
        from prism import helix_self_heal
        return getattr(helix_self_heal, name)
    if name in _SPL_AGENT_EXPORTS:
        from prism import spl_agent
        return getattr(spl_agent, name)
    if name in _MEMBRANE_EXPORTS:
        from prism import membrane
        return getattr(membrane, name)
    if name in _SPECTRUM_MOD_EXPORTS:
        from prism import spectrum_mod
        return getattr(spectrum_mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
