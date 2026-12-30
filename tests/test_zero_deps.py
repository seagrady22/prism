"""Guard that the product core (`prism/`) stays 100% Python stdlib with zero third-party dependencies."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PRISM_ROOT = Path(__file__).resolve().parents[1]


def test_prism_core_imports_and_runs_with_numpy_and_scipy_blocked():
    code = """
import sys
class _BlockThirdParty:
    def find_spec(self, fullname, path=None, target=None):
        root = fullname.split('.')[0]
        if root in ('numpy', 'scipy', 'wn', 'lab'):
            raise ImportError(f'{root} is blocked for prism core')
        return None
sys.meta_path.insert(0, _BlockThirdParty())

import prism
from prism import (
    FrozenPrefixSession,
    NodeBroker,
    alpha_normalize_source,
    analyze_name_prime_delta,
    compress_skeleton,
    extract_call_edges,
    extract_skeleton,
    hydrate_spans,
    render_blind_skeleton,
    render_skeleton,
)
from prism.lambdaphone import focus_lambdaphones
from prism.mcp_server import PrismMCPServer
from prism.platonic_hz import analyze_source_fft
from prism import (
    BARRIER_PRESETS,
    ComputeQuantity,
    analyze_function_chemistry,
    analyze_narrative,
    analyze_valence_profile,
    balance_flow,
    check_refactor_conservation,
    check_transmutation_conservation,
    classify_boundary_radiation,
    compute_criticality,
    decay_value,
    evaluate_shielding,
    fit_half_life,
    lift_transport_graph,
    match_platonic_solid,
    solve_bateman_chain,
    solve_crossover_equilibrium,
    analyze_graph_topology,
    analyze_waveguide_impedance,
    compute_cheeger_cut,
    measure_group_delay,
    order_for_min_group_delay,
    RateDistortionItem,
    compute_cross_language_mi,
    compute_information_profile,
    compute_js_divergence,
    evaluate_gibbs_refactor,
    optimize_rate_distortion_budget,
    audit_chiral_commutators,
    classify_counterpoint_pair,
    wl_graph_hash,
    analyze_absorbing_containment,
    analyze_catalysis_and_bottlenecks,
    compute_impulse_response,
    compute_wasserstein_1d,
)
from prism.stoich import (
    analyze_rational_meter,
    analyze_stoichiometry,
    audit_resource_stoichiometry,
    balance_reaction,
    bjorklund_rhythm,
)

src = 'def helper(x: int) -> int:\\n    return x + 1\\n\\ndef main():\\n    return helper(2)\\n'
events = extract_skeleton(src, 'app/demo.py')
edges = extract_call_edges(events, {'app/demo.py': src})
assert edges
assert alpha_normalize_source(src, 'app/demo.py').ident_map['f0'] == 'helper'
assert analyze_name_prime_delta('helper', src, path='app/demo.py').phase_delta >= 0.0
assert analyze_source_fft(src).spectral_centroid_hz >= 0.0
assert focus_lambdaphones('helper', {'app/demo.py': src}).hits
assert callable(PrismMCPServer)
sess = FrozenPrefixSession(events, {'app/demo.py': src})
t1 = sess.turn_one()
t2 = sess.append_delta(hydrate_ids=['app/demo.py::helper'])
assert t2.prompt_text.startswith(t1.prompt_text)
assert t2.prefix_intact is True

cpp_src = '#include <cstdint>\\nnamespace demo { inline int add(int a, int b) noexcept { return a + b; } }\\n'
cpp_events = extract_skeleton(cpp_src, 'include/demo.hpp')
assert cpp_events
assert balance_flow([[2, 0, -2], [0, 2, -1]]) == [(2, 1, 2)]
assert ComputeQuantity.of(8, bytes=1).format_dims() == 'bytes'
assert solve_crossover_equilibrium(lambda x: x, lambda x: 2.0, 0.0, 4.0).converged is True
assert match_platonic_solid([0.0, 4/3, 4/3, 4/3])['nearest_platonic'] == 'tetrahedron'
assert lift_transport_graph([('ldr', 'x1, [x0]'), ('str', 'x1, [x2]')])['wire_charge_summary']['net_charge'] == 0.0
assert analyze_function_chemistry(src, 'app/demo.py')
assert analyze_narrative('Hello world.\\n\\n"Good morning," she said.', include_null=False).total_words > 0
assert classify_boundary_radiation('def f(x): return eval(x)\\n', 'a.py').tier == 'gamma'
assert abs(sum(solve_bateman_chain(10.0, [0.5, 0.5, 0.0], 2.0)) - 10.0) < 1e-9
assert compute_criticality({'a': ['b'], 'b': ['a']}).regime == 'CRITICAL'
assert evaluate_shielding(classify_boundary_radiation('eval(x)', 'a.py'), ['vm_airgap_witness']).contained is True
assert fit_half_life([(0.0, 8.0), (1.0, 4.0)]).half_life is not None
assert analyze_valence_profile('void f0(int v0)', 'return 1', 'a.cpp').primary_valence
assert analyze_graph_topology({'a': ['b'], 'b': ['c']}).bridges == (('a', 'b'), ('b', 'c'))
assert compute_cheeger_cut({'a': ['b', 'c'], 'b': ['c'], 'c': ['d'], 'd': ['e', 'f'], 'e': ['f']}).cheeger_holds is True
assert analyze_waveguide_impedance({'a': ['b']}, {'a': 10.0, 'b': 15.0}).reflections[0].consonance_interval == 'fifth (3:2)'
assert order_for_min_group_delay(['b', 'a'], {'a': ['b']}) == ['a', 'b']
assert measure_group_delay(['a', 'b'], {'a': ['b']}).inversion_rate == 0.0
assert compute_information_profile('alpha beta gamma delta').shannon_entropy_bits == 2.0
assert compute_js_divergence('a b', 'c d').js_divergence_bits == 1.0
assert compute_cross_language_mi({'a.py': 'LIVE_HEADER_LEN = 128; STATIC_CALL_HIJACKED = 1', 'b.rs': 'const LIVE_HEADER_LEN: usize = 128; const X: &str = "STATIC_CALL_HIJACKED";'}, cross_language_only=True)
assert optimize_rate_distortion_budget([RateDistortionItem('e1', 5, 15, 50, 100.0)], 60).efficiency_rd == 1.0
assert evaluate_gibbs_refactor({'a': ['b'], 'c': ['d']}, {'g1': ['a', 'b'], 'g2': ['c', 'd']}).spontaneous is True
assert wl_graph_hash({'a': ['b']}).graph_hash == wl_graph_hash({'x': ['y']}).graph_hash
assert classify_counterpoint_pair('def f(p):\\n    verify_sha256(p)\\n    import_module(p)\\n', 'def f(p):\\n    import_module(p)\\n    verify_sha256(p)\\n').classification == 'RETROGRADE_CHIRAL'
assert audit_chiral_commutators('def f(p):\\n    import_module(p)\\n    verify_sha256(p)\\n')[0].rule_id == 'verify_before_import'
assert abs(analyze_absorbing_containment({'req': ['auth', 'exec'], 'auth': ['safe']}, absorbing=['safe', 'exec'], damping=1.0).absorption_probs['req']['exec'] - 0.5) < 1e-6
assert compute_impulse_response({'a': ['b'], 'b': ['a']}, ['a'], gain=1.2, steps=16).bibo_stable is False
assert analyze_catalysis_and_bottlenecks({'a': ['hub'], 'hub': ['b']}).catalysts[0].node == 'hub'
assert abs(compute_wasserstein_1d([1.0, 2.0], [4.0, 5.0]).distance_w1 - 3.0) < 1e-12
_rx = balance_reaction([{'H': 2}, {'O': 2}], [{'H': 2, 'O': 1}])
assert _rx.status == 'UNIQUE_BALANCED' and _rx.reactant_coeffs == (2, 1) and _rx.product_coeffs == (2,)
_st = analyze_stoichiometry([[-1, 1], [1, -1]])
assert _st.rank == 1 and len(_st.conservation_laws) == 1 and _st.balance_ratio == 1.0
assert bjorklund_rhythm(3, 8) == (1, 0, 0, 1, 0, 0, 1, 0)
_mt = analyze_rational_meter({'a': [0.5, 0.5], 'b': [0.25, 0.5]})
assert _mt.conserved_voices == ('a',) and _mt.drifting_voices == ('b',) and _mt.all_conserved is False
_leak = audit_resource_stoichiometry({'a.py': 'def f(p):\\n    fh = open(p)\\n    return fh\\n'})
assert _leak.functions_with_ops == 1 and _leak.unbalanced_species == ('file_handle',)
assert audit_resource_stoichiometry({'a.py': 'def f(p):\\n    fh = open(p)\\n    fh.close()\\n'}).unbalanced_species == ()
from prism.psycho import (
    allocate_psychoacoustic_budget,
    analyze_loudness_dynamics,
    analyze_psychoacoustic_masking,
    compute_fisher_rao_distance,
    schroeder_spreading_db,
)
assert schroeder_spreading_db(0.0) == 0.0
assert schroeder_spreading_db(-2.0) < schroeder_spreading_db(2.0) < 0.0
_bands = {'MODEL': 1000, 'CONTROLLER': 5, 'UNIT': 200}
_mk = analyze_psychoacoustic_masking(_bands)
assert _mk.active_band_count == 3 and _mk.masked_bands == ('CONTROLLER',) and _mk.min_smr_db < 0.0
_fr = compute_fisher_rao_distance([1, 0], [0, 1])
assert abs(_fr.fisher_rao_rad - 3.141592653589793) < 1e-9
assert compute_fisher_rao_distance([1, 2], [2, 4]).fisher_rao_rad < 1e-9
_ld = analyze_loudness_dynamics({'a': 100, 'b': 1, 'c': 1})
assert _ld.symbol_count == 3 and _ld.crest_factor_db > 0.0
assert analyze_loudness_dynamics({}).regime == 'EMPTY'
_bg = allocate_psychoacoustic_budget(_bands, 300)
assert _bg.allocated_total <= 300 and 'CONTROLLER' in _bg.rescued_bands and 0.0 <= _bg.spectral_fidelity <= 1.0
from prism.resonance import (
    FIELD_AXES,
    analyze_coupled_resonance,
    compute_kuramoto_order,
    jacobi_symmetric_eigen,
)
_eg = jacobi_symmetric_eigen([[2, 1], [1, 2]])
assert _eg.converged is True and abs(_eg.eigenvalues[0] - 3.0) < 1e-9 and abs(_eg.eigenvalues[1] - 1.0) < 1e-9
assert abs(_eg.dominant_fraction - 0.75) < 1e-9
assert compute_kuramoto_order([0.0, 0.0, 0.0]).regime == 'PHASE_LOCKED'
assert compute_kuramoto_order([0.0, 3.141592653589793]).order_r < 1e-9
_rs = analyze_coupled_resonance({'a.py': {ax: 1.0 for ax in FIELD_AXES}, 'b.py': {ax: 0.0 for ax in FIELD_AXES}})
assert _rs.file_count == 2 and _rs.coupled_hotspot_count == 1 and _rs.hotspots[0].path == 'a.py'
assert _rs.eigen.dimension == len(FIELD_AXES) and _rs.eigen.converged is True
from prism.fluor import (
    build_spillover_matrix,
    compute_fret_efficiency,
    nnls_unmix,
    tag_source_fluorophores,
)
_M = build_spillover_matrix()
assert len(_M) == 12 and all(len(_row) == 6 for _row in _M)
assert abs(compute_fret_efficiency(12.0, forster_radius=12.0) - 0.5) < 1e-12
assert compute_fret_efficiency(0.0) == 1.0
assert abs(compute_fret_efficiency(24.0, forster_radius=12.0) - 1.0 / 65.0) < 1e-12
_y = [sum(_M[i][j] * a for j, a in enumerate([0, 0, 3, 0, 0, 1])) for i in range(len(_M))]
_um = nnls_unmix(_M, _y)
assert abs(_um.abundances['GFP'] - 3.0) < 1e-6 and abs(_um.abundances['RFP'] - 1.0) < 1e-6
assert _um.abundances['BFP'] < 1e-6 and _um.r_squared > 0.999999
_tp = tag_source_fluorophores('def f(p):\\n    if p:\\n        return eval(p)\\n    return 0\\n', 'a.py')
assert _tp.raw_epitope_counts['GFP'] == 1 and _tp.raw_epitope_counts['RFP'] == 1
assert _tp.unmixed.r_squared > 0.999 and _tp.protein_fold.fold_class
from prism.furnace import (
    benchmark_contention_sort,
    gorkov_acoustic_focus,
    gorkov_contrast_factor,
    parse_furnace_program,
    run_furnace,
    run_ratchet_sort,
    run_zone_refine_sort,
)
assert gorkov_contrast_factor(1.0, 0.55, rho_0=1.0, beta_0=0.55) == 0.0
assert gorkov_contrast_factor(2.0, 0.25, rho_0=1.0, beta_0=1.0) > 0.0 > gorkov_contrast_factor(0.5, 1.8, rho_0=1.0, beta_0=1.0)
_gk = gorkov_acoustic_focus({'dense_bead': (2.2, 0.2), 'soft_bubble': (0.4, 1.5), 'neutral': (1.0, 0.55)}, freq_mode='2MHz')
assert _gk.node_streams == ('dense_bead',) and _gk.antinode_streams == ('soft_bubble',) and _gk.separation_gap > 1.0
assert len(parse_furnace_program('FOCUS(fundamental); PIN(0:2, 0.8); CLASH(all, 3, 8); RADIATE(wien); HARVEST(BIN_SORT); RATCHET(asc); SWEEP(4); QUENCH(0.5)')) == 8
_seq = [3, -1, 3, 0, 2.5, -1, 2.5, 9, -4.25]
for _dir in ('asc', 'desc'):
    for _r in (run_ratchet_sort(_seq, direction=_dir), run_zone_refine_sort(_seq, direction=_dir, zone_width=4)):
        assert _r.output_items == tuple(sorted(_seq, reverse=(_dir == 'desc')))
        assert _r.is_sorted is True and _r.multiset_conserved is True and _r.final_inversions == 0
_hot = run_furnace('PIN(0:2); CLASH(2:8, 5, 8); RADIATE(wien); RADIATE(pin)', [1, 2, 9, 4, 8, 3, 7, 5])
_rw, _rp = _hot.radiation_events
assert _hot.output_items[:2] == (1, 2) and _rw.is_dark is False and _rw.r_squared > 0.99999
assert _rw.unmixed_abundances['GFP'] > 0.1 and _rw.unmixed_abundances['BFP'] < 1e-6
assert _rp.is_dark is True and _rp.total_fluorescence == 0.0
_dark = run_furnace('PIN(0:4); RADIATE(wien)', [4, 3, 2, 1]).radiation_events[0]
assert _dark.is_dark is True and _dark.total_fluorescence == 0.0
_gb = run_furnace('CLASH(all, 5, 8); HARVEST(BIN_SORT); RATCHET(asc); QUENCH(1.0)', [6, 5, 4, 3, 2, 1])
assert _gb.is_sorted is True and _gb.gibbs_flipped is True and _gb.delta_g < 0.0
_bn = benchmark_contention_sort(sizes=(16,))
assert _bn.all_sorted is True and _bn.all_conserved is True
from prism.primes import (
    FIELD0_PRIME_COUNT,
    PERIODIC_ELEMENTS,
    build_periodic_prime_table,
    condense_molecule,
    encode_periodic_formula,
    extract_equation_concepts,
    fission_prime,
    molecule_contains,
    molecule_gcd,
    parse_density_addr,
    parse_periodic_formula,
    prime_to_element,
    primes_in_field,
)
assert len(PERIODIC_ELEMENTS) == 118 and FIELD0_PRIME_COUNT == 54
assert len(primes_in_field(0)) == 54 and prime_to_element(251).symbol == 'Xe'
assert prime_to_element(257).symbol == 'Cs' and prime_to_element(647).symbol == 'Og'
assert parse_density_addr('1:1') == 257 and parse_periodic_formula(encode_periodic_formula(3084)) == ((2, 2), (3, 1), (257, 1))
_eqs = extract_equation_concepts(['F = m * a', 'E = m * c^2', 'W = F * d'])
_pt = build_periodic_prime_table(_eqs, density_mode='pack')
assert len(_pt.primes) == 4 and len(_pt.composites) == 3 and _pt.benchmark.roundtrip_verified is True
_pt2, _p_cond = condense_molecule(_pt, _pt.composites[0].factors, target_field=1)
assert (_p_cond >> 8) == 1 and molecule_contains(_pt2, _p_cond, _pt.primes[0].prime) is True
assert len(molecule_gcd(_pt2, _p_cond, _pt.composites[1].factors)) >= 1
_pt3 = fission_prime(_pt, _pt.primes[0].prime, [(257, 1), (263, 1)])
assert _pt.primes[0].prime in _pt3.fission_map and molecule_contains(_pt3, _pt3.composites[0].factors, 257) is True
from prism import ONTOLOGY_MAP, extract_ast_seam_edges
from prism.furnace import PrimeLobeIndex, build_prime_lobe_index, expand_lobe, find_resonant_twins
assert 'lobe' in ONTOLOGY_MAP and 'expand' in ONTOLOGY_MAP
_lsrcs = {
    'pkg/core.py': 'from .lib import compute\\n\\ndef entry(x):\\n    return compute(x)\\n',
    'pkg/lib.py': 'def compute(x):\\n    if x < 0:\\n        raise ValueError(x)\\n    return x * 2\\n',
}
_levs = extract_skeleton(_lsrcs['pkg/core.py'], 'pkg/core.py') + extract_skeleton(_lsrcs['pkg/lib.py'], 'pkg/lib.py')
_out_seams, _ = extract_ast_seam_edges(_levs, _lsrcs)
assert any(d == 'pkg/lib.py::compute' for d, _ in _out_seams['pkg/core.py::entry'])
_idx = build_prime_lobe_index(_levs, _lsrcs)
assert isinstance(_idx, PrimeLobeIndex) and _idx.stats()['stiff_primes'] >= 2
_lrep = _idx.expand_lobe(['pkg/core.py::entry'], knob=0.5, delta_budget_tokens=400)
assert 'pkg/lib.py::compute' in _lrep.inflated_ids and _lrep.quench_reason == 'EQUILIBRATE_EXACT_COVER'
assert isinstance(find_resonant_twins(_levs, _lsrcs, ['pkg/core.py::entry']), tuple)
import prism.ac as _ac
from prism.helix import BUILTIN_DATASETS, DEFAULT_DOUBLE_PARTNERS, SINGLE_PARTNERS, build_spl_helix_spec
from prism.helix_recursive import MODEL_ROSTER, parse_model_pool, sample_random_quad
from prism.helix_self_heal import SelfHealPolicy, build_quadrant_corridors, self_heal_helix_ring
from prism.helix_spl import build_per_agent_spl_specs, materialize_git_snapshot, reconcile_helix_verdicts
from prism.spl_agent import DUMMY_KEY_PREFIX, assert_zero_real_keys_in_env, build_virtio_qemu_args, validate_proxy_frame
import random as _rnd
_, _ac_laws = _ac.parse("domain z\\nlaw id\\n    for x in [1, 2, 3]\\n    expect y = x\\n")
assert _ac.compile_release(_ac_laws)["outputs"]["y"]["form"] == "polynomial"
assert len(DEFAULT_DOUBLE_PARTNERS) == 2 and 'claude' in SINGLE_PARTNERS and len(BUILTIN_DATASETS) >= 3
assert build_spl_helix_spec('.', ac_paths=['a.ac'], code_paths=['a.py'])['status'] == 'PLANNED_DRY_RUN'
assert len(MODEL_ROSTER) == 7 and len(sample_random_quad(parse_model_pool('all'), rng=_rnd.Random(1))) == 4
assert len(build_quadrant_corridors(4)) == 4 and self_heal_helix_ring([{'slot_id': 'Q0', 'azimuth_deg': 10.0, 'ok': True}, {'slot_id': 'Q1', 'azimuth_deg': 100.0, 'ok': True}], policy=SelfHealPolicy())['ok'] is True
assert callable(build_per_agent_spl_specs) and callable(materialize_git_snapshot)
assert reconcile_helix_verdicts([{'slot_id': 'S0', 'verdict': 'HOLDS', 'goalpost_integrity': 'INTACT'}])['ok'] is True
assert_zero_real_keys_in_env({'SPL_UNIT_DUMMY_KEY': DUMMY_KEY_PREFIX + 'S0'})
assert validate_proxy_frame({'v': 1, 'provider': 'anthropic', 'method': 'POST', 'path': '/v1/messages', 'headers': {'x-api-key': DUMMY_KEY_PREFIX + 'S0'}})[0] == 'anthropic'
assert '-chardev' in build_virtio_qemu_args('/tmp/test.sock')
from prism.jury import JurySelectionReport, get_voir_dire_probe
from prism.helix_spl import compute_spectral_spread
from prism.membrane import SCOPE_CHOICES, extract_membrane, extract_membrane_from_repo, recommend_scope
from prism.skeleton import extract_branch_guards
from prism.spectrum_mod import (
    audit_modulated_spectrum,
    build_modulation_prompt,
    extract_implicit_skeleton,
    stamp_text,
)
assert len(get_voir_dire_probe('A')) > 500 and callable(JurySelectionReport)
assert extract_branch_guards('def g(x):\\n    if x is None:\\n        return None\\n    return x\\n', extract_skeleton('def g(x):\\n    if x is None:\\n        return None\\n    return x\\n', 'g.py'))
assert SCOPE_CHOICES == ('auto', 'surgical', 'wide') and callable(extract_membrane_from_repo)
_msrcs = {'b.py': 'from abc import ABC, abstractmethod\\nclass Base(ABC):\\n    @abstractmethod\\n    def _p(self, x): raise NotImplementedError\\n    def run(self, x): return self._p(x)\\n', 'l.py': 'from b import Base\\nclass Leaf(Base):\\n    def _p(self, x): return x\\n'}
_mevs = extract_skeleton(_msrcs['b.py'], 'b.py') + extract_skeleton(_msrcs['l.py'], 'l.py')
_mem = extract_membrane(_msrcs, _mevs, ['l.py::Leaf._p'])
assert _mem['abi_contracts'] == ['Base._p'] and 'b.py::Base.run' in _mem['hydrated_ids']
assert recommend_scope('Fix crash on None')['scope'] == 'surgical'
assert recommend_scope('Deprecate and migrate across all subclasses')['scope'] == 'wide'
_bs = stamp_text('Measure real-world latency and check empirical error bars.')
assert _bs.dominant_lens == 'science' and compute_spectral_spread([_bs.lens_distribution])['verdict'] == 'ECHO_CHAMBER'
_isk = extract_implicit_skeleton('1-min walk or 10-min drive to the carwash?', basis_answer='Drive your car.')
assert _isk['mode'] == 'implicit_valence0' and 'who' in _isk['missing_axes']
_mp, _ml = build_modulation_prompt('Walk or drive?', 'Drive.', _bs, _isk, membrane=_mem, scope='surgical')
assert 'inferred_ac' in _mp and 'membrane_partition' in _mp and 'boundary_probes' in _mp and len(_ml) == 3
assert audit_modulated_spectrum('Walk or drive?', 'Drive.', _bs, _isk, {'craft': 'Ship fast.', 'law': 'Fail closed: refuse silent assumptions and check jurisdiction.', 'art': 'Reframe the mental model and unify the whole perspective.', 'membrane_partition': 'E_M | dM | I_M', 'boundary_probes': ['None input']}, membrane=_mem, scope_info=recommend_scope('Fix bug', requested_scope='surgical'))['pool_spectrum']['count'] == 4
print('ZERO_DEP_OK')
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PRISM_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "ZERO_DEP_OK" in proc.stdout
