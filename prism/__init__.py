"""Prism: compress source files into token skeletons, and hand minimal packets to agents.

- `prism.skeleton`: extract, compress and render Python, Markdown, TS/JS, Rust, SQL, and C/C++
  skeletons; keep KV-cache prefixes frozen (`FrozenPrefixSession`); hydrate exact spans.
- `prism.bands`: the twelve bands and the per-band compressor the skeleton uses.
- `prism.hub`: a local broker that builds node packets and runs agent CLIs (imported on first use).

Zero external dependencies in `prism/` (Python standard library only).
Research code (spectra, envelopes, live knob telemetry, fluid view, WordNet experiments) lives in `lab/`.
"""
__version__ = "0.15.0"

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
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
