"""Tests for Prism Density-Paged Suspect Prime Engine & Periodic Atomic Table (`prism.primes`)."""
from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
import sys

import pytest

import prism
from prism.cli import main as cli_main
from prism.primes import (
    FIELD0_PRIME_COUNT,
    MAX_DENSITY_FIELD,
    MAX_EXPONENT,
    PERIODIC_ELEMENTS,
    ConceptSpec,
    analyze_paths_primes,
    analyze_sources_primes,
    atomic_element,
    build_periodic_prime_table,
    condense_molecule,
    element_to_prime,
    encode_periodic_formula,
    expand_to_floor,
    extract_equation_concepts,
    factorize_molecule,
    factors_to_int,
    field_slot_to_prime,
    fission_prime,
    format_density_addr,
    format_prime_report,
    is_prime,
    molar_mass_bits,
    molecule_contains,
    molecule_gcd,
    molecule_lcm,
    nth_prime,
    parse_density_addr,
    parse_periodic_formula,
    prime_index,
    prime_to_element,
    prime_to_field_slot,
    primes_in_field,
)

PRISM_ROOT = Path(__file__).resolve().parent.parent


# -------------------------------------------------------------------- 1. Leaf Purity & Zero Cycles

def test_primes_top_level_imports_are_stdlib_only() -> None:
    src = (PRISM_ROOT / "prism" / "primes.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("prism"), f"non-stdlib top-level import: {alias.name}"
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith("prism"), f"non-stdlib top-level import: {mod}"


# -------------------------------------------------------------------- 2. IUPAC Periodic Table & 8-Bit Field Bijection

def test_periodic_table_118_and_xe_field0_exact_alignment() -> None:
    assert len(PERIODIC_ELEMENTS) == 118
    assert FIELD0_PRIME_COUNT == 54
    symbols = [el.symbol for el in PERIODIC_ELEMENTS]
    assert len(set(symbols)) == 118
    # Noble gases at exact periodic shell closings
    noble_z = {el.atomic_number for el in PERIODIC_ELEMENTS if el.family == "noble_gas"}
    assert noble_z == {2, 10, 18, 36, 54, 86, 118}

    # Exact 8-bit field alignment: D=0 has 54 primes (2..251) -> H(1) .. Xe(54)
    f0 = primes_in_field(0)
    assert len(f0) == 54
    assert f0[0] == 2 and f0[-1] == 251
    assert prime_to_element(2).symbol == "H"
    assert prime_to_element(251).symbol == "Xe"
    assert prime_to_element(251).period == 5

    # Field D=1 (256..511): 43 primes -> Cs(55) .. Bk(97)
    f1 = primes_in_field(1)
    assert len(f1) == 43
    assert f1[0] == 257 and f1[-1] == 509
    assert prime_to_element(257).symbol == "Cs"
    assert prime_to_element(509).symbol == "Bk"

    # Field D=2 (512..767): 38 primes -> Cf(98) .. Og(118) + superheavies
    f2 = primes_in_field(2)
    assert len(f2) == 38
    assert f2[0] == 521 and f2[-1] == 761
    assert prime_to_element(521).symbol == "Cf"
    assert prime_to_element(647).symbol == "Og"

    # Full 2-byte uint16 prime universe: 6,542 primes across D=0..255
    total_16bit = sum(len(primes_in_field(d)) for d in range(256))
    assert total_16bit == 6542

    # Systematic IUPAC superheavy bijection Z >= 119
    e119 = atomic_element(119)
    assert e119.symbol == "Uue" and e119.name == "Ununennium"
    p119 = element_to_prime("Uue")
    assert prime_index(p119) == 119
    assert prime_to_element(p119).symbol == "Uue"
    # Multi-digit systematic element Z = 1024 -> Unbq
    e1024 = atomic_element(1024)
    assert e1024.symbol == "Unbq"
    assert element_to_prime("Unbq") == nth_prime(1024)


def test_density_address_and_primality_validation() -> None:
    assert is_prime(2) and is_prime(251) and is_prime(257) and is_prime(65521)
    assert not is_prime(0) and not is_prime(1) and not is_prime(4) and not is_prime(255) and not is_prime(-7)

    for p in (2, 7, 251, 257, 509, 521, 647, 65521):
        d, slot = prime_to_field_slot(p)
        assert field_slot_to_prime(d, slot) == p
        addr = format_density_addr(p)
        assert parse_density_addr(addr) == p
        assert parse_density_addr(str(p)) == p

    assert format_density_addr(7) == "7"
    assert format_density_addr(257) == "1:1"
    assert format_density_addr(521) == "2:9"

    for bad in (True, False, 1.5, "7"):
        with pytest.raises(ValueError):
            is_prime(bad)  # type: ignore[arg-type]
    for bad_addr in ("", "1", "4", "1:0", "0:256", "-1:2", "1:2:3", "abc", "\u0667"):
        with pytest.raises(ValueError):
            parse_density_addr(bad_addr)
    with pytest.raises(ValueError):
        primes_in_field(-1)
    with pytest.raises(ValueError):
        primes_in_field(MAX_DENSITY_FIELD + 1)
    with pytest.raises(ValueError):
        field_slot_to_prime(0, 256)
    with pytest.raises(ValueError):
        field_slot_to_prime(1, 0)  # 256 is composite


def test_periodic_formula_bijective_roundtrip_and_errors() -> None:
    samples = [
        1,
        2,
        6,
        30,
        210,
        3084,  # 2^2 * 3 * 257 -> H2HeCs
        2 * 251 * 257 * 647,  # HXeCsOg
        nth_prime(119) * nth_prime(120) ** 2,  # UueUbn2
    ]
    for m in samples:
        facs = factorize_molecule(m)
        form = encode_periodic_formula(m)
        parsed = parse_periodic_formula(form)
        assert parsed == facs
        assert factors_to_int(parsed) == m
        expected_mass = 0.0 if m == 1 else math.log2(m)
        assert abs(molar_mass_bits(facs) - expected_mass) < 1e-12
        assert abs(molar_mass_bits(m) - expected_mass) < 1e-12

    assert encode_periodic_formula(1) == "1"
    assert encode_periodic_formula(3084) == "H2HeCs"

    for bad_form in ("", "0", "H1", "H0", "H02", "Xx", "Uun", "H2!", "H\u00b2", f"H{MAX_EXPONENT + 1}"):
        with pytest.raises(ValueError):
            parse_periodic_formula(bad_form)


# -------------------------------------------------------------------- 3. Equations, Density Jumping & Unlabeled Composites

def test_equations_standalone_primes_and_unlabeled_composites() -> None:
    eqs = extract_equation_concepts([
        "F = m * a",
        "p = m * v",
        "E = m * c^2",
        "W = F * d",
        "P = W / t",
        "K = 0.5 * m * v**2",
    ])
    table = build_periodic_prime_table(eqs, density_mode="pack", auto_condense=False)
    assert len(table.primes) == 6  # m, a, v, c, d, t
    assert len(table.composites) == 6  # F, p, E, W, P, K (all UNLABELED!)
    assert table.benchmark is not None
    assert table.benchmark.roundtrip_verified is True
    assert table.benchmark.unlabeled_composite_pct == 50.0
    assert table.benchmark.uint64_fit_pct == 100.0

    # Verify algebraic laws: E = m * c^2 has exponent 2 on c; gcd(F, p) == {m: 1}
    name_to_prime = {sp.canonical_name: sp.prime for sp in table.primes}
    m_p = name_to_prime["m"]
    c_p = name_to_prime["c"]
    a_p = name_to_prime["a"]
    comp_by_addr = {c.address: c for c in table.composites}
    assert dict(comp_by_addr["eq:0"].factors) == {m_p: 1, a_p: 1}
    assert dict(comp_by_addr["eq:2"].factors) == {m_p: 1, c_p: 2}
    assert molecule_gcd(table, comp_by_addr["eq:0"].factors, comp_by_addr["eq:1"].factors) == ((m_p, 1),)
    assert molecule_contains(table, comp_by_addr["eq:3"].factors, comp_by_addr["eq:0"].factors) is True
    # Composite dict contains NO English label key!
    c_dict = comp_by_addr["eq:0"].to_dict()
    assert "name" not in c_dict and "canonical_name" not in c_dict


def test_density_jumping_assigns_higher_fields_by_mass() -> None:
    concepts = [
        ConceptSpec(unit_id="tiny_a", name="tiny_a", density_hint=10.0),
        ConceptSpec(unit_id="tiny_b", name="tiny_b", density_hint=20.0),
        ConceptSpec(unit_id="med_k", name="med_k", density_hint=60.0),    # 6x base -> D=1
        ConceptSpec(unit_id="heavy_k", name="heavy_k", density_hint=250.0),  # 25x base -> D=2
        ConceptSpec(unit_id="comp_mix", name="comp_mix", refs=("tiny_a", "med_k", "heavy_k")),
    ]
    t_jump = build_periodic_prime_table(concepts, density_mode="jump", auto_condense=False)
    by_name = {sp.canonical_name: sp for sp in t_jump.primes}
    assert by_name["tiny_a"].field == 0 and by_name["tiny_a"].element_symbol == "H"
    assert by_name["tiny_b"].field == 0 and by_name["tiny_b"].element_symbol == "He"
    assert by_name["med_k"].field == 1 and by_name["med_k"].element_symbol == "Cs"
    assert by_name["heavy_k"].field == 2 and by_name["heavy_k"].element_symbol == "Cf"
    # Strictly monotonic primes with density
    assert [sp.prime for sp in t_jump.primes] == sorted(sp.prime for sp in t_jump.primes)
    # Cross-field composite multiplies D=0, D=1, D=2 primes with zero collision!
    mix = t_jump.composites[0]
    assert mix.molecule_int == 2 * 257 * 521
    assert mix.formula == "HCsCf"
    assert mix.max_field == 2

    # Compare pack mode: packs all 4 into D=0 (2, 3, 5, 7 -> H, He, Li, Be)
    t_pack = build_periodic_prime_table(concepts, density_mode="pack", auto_condense=False)
    assert all(sp.field == 0 for sp in t_pack.primes)
    assert t_pack.composites[0].molecule_int == 2 * 5 * 7


def test_field0_overflow_spills_automatically_into_field1_and_field2() -> None:
    # 100 standalone concepts in pack mode: 54 fill D=0 (H..Xe), 43 fill D=1 (Cs..Bk), 3 spill into D=2 (Cf..Fm)
    concepts = [ConceptSpec(unit_id=f"c{i}", name=f"c{i}", density_hint=float(i + 1)) for i in range(100)]
    table = build_periodic_prime_table(concepts, density_mode="pack")
    assert len(table.primes) == 100
    f_counts = dict(table.benchmark.field_histogram)
    assert f_counts == {0: 54, 1: 43, 2: 3}
    assert table.primes[53].element_symbol == "Xe" and table.primes[53].prime == 251
    assert table.primes[54].element_symbol == "Cs" and table.primes[54].prime == 257
    assert table.primes[97].element_symbol == "Cf" and table.primes[97].prime == 521


# -------------------------------------------------------------------- 4. Renormalization (Condense UP / Fission DOWN) & Floor Algebra

def test_condense_up_and_floor_normalized_gcd_lcm() -> None:
    concepts = [
        ConceptSpec(unit_id="a", name="a", density_hint=1.0),
        ConceptSpec(unit_id="b", name="b", density_hint=2.0),
        ConceptSpec(unit_id="c", name="c", density_hint=3.0),
        ConceptSpec(unit_id="m1", name="m1", refs=("a", "a", "b")),      # 2^2 * 3 = 12
        ConceptSpec(unit_id="m2", name="m2", refs=("a", "a", "b", "c")), # 2^2 * 3 * 5 = 60
        ConceptSpec(unit_id="m3", name="m3", refs=("a", "c")),           # 2 * 5 = 10
    ]
    t0 = build_periodic_prime_table(concepts, density_mode="pack", auto_condense=False)
    # Condense {2: 2, 3: 1} (12) UP into Field D=1 -> P_cond = 257 (Cs)
    t1, p_cond = condense_molecule(t0, {2: 2, 3: 1}, target_field=1)
    assert p_cond == 257 and (p_cond >> 8) == 1
    assert t1.composites[0].factors == ((257, 1),)
    assert t1.composites[1].factors == ((5, 1), (257, 1))
    assert t1.composites[2].factors == ((2, 1), (5, 1))

    # WITHOUT floor normalization, 257 and 2*5 look coprime; WITH floor normalization, gcd == {2: 1}!
    assert molecule_gcd(t1, t1.composites[0].factors, t1.composites[2].factors, normalize_floor=False) == ()
    assert molecule_gcd(t1, t1.composites[0].factors, t1.composites[2].factors, normalize_floor=True) == ((2, 1),)
    assert molecule_lcm(t1, t1.composites[0].factors, t1.composites[2].factors, normalize_floor=True) == (
        (2, 2), (3, 1), (5, 1),
    )
    assert molecule_contains(t1, t1.composites[1].factors, 3, normalize_floor=True) is True
    assert expand_to_floor(t1, t1.composites[1].factors) == {2: 2, 3: 1, 5: 1}

    # Invalid condense calls rejected
    with pytest.raises(ValueError):
        condense_molecule(t0, {2: 1})  # single prime
    with pytest.raises(ValueError):
        condense_molecule(t0, {2: 1, 3: 1}, target_field=0)  # not strictly above max_field=0


def test_fission_down_rewrites_composites_and_preserves_invariants() -> None:
    concepts = [
        ConceptSpec(unit_id="x", name="x", density_hint=1.0),
        ConceptSpec(unit_id="y", name="y", density_hint=2.0),
        ConceptSpec(unit_id="z", name="z", refs=("x", "x", "y")),  # 2^2 * 3 = 12
    ]
    t0 = build_periodic_prime_table(concepts, density_mode="pack", auto_condense=False)
    assert t0.composites[0].molecule_int == 12

    # Split suspect prime 2 into 5 * 13 (65): M' = (12 / 2^2) * (5*13)^2 = 3 * 5^2 * 13^2
    t1 = fission_prime(t0, 2, [(5, 1), (13, 1)], sub_names={5: "x_lo", 13: "x_hi"})
    assert 2 not in t1.prime_map
    assert 2 in t1.fission_map
    assert dict(t1.composites[0].factors) == {3: 1, 5: 2, 13: 2}
    assert t1.composites[0].molecule_int == 3 * 25 * 169
    # Querying retired prime 2 via floor normalization still resolves cleanly!
    assert molecule_contains(t1, t1.composites[0].factors, 2, normalize_floor=True) is True

    # Self-cycle or non-active prime fission rejected
    with pytest.raises(ValueError):
        fission_prime(t1, 2, [(7, 1), (11, 1)])  # already retired
    with pytest.raises(ValueError):
        fission_prime(t1, 3, [(3, 1), (7, 1)])  # self-reference


# -------------------------------------------------------------------- 5. Adversarial Graphs: Diamond DAG & Cyclic SCC

def test_diamond_dag_no_exponential_blowup_and_scc_cycles() -> None:
    # 35-layer diamond ladder: naive multiplication would produce 2^35 exponents & OOM!
    concepts = [ConceptSpec(unit_id="base", name="base", density_hint=1.0)]
    prev_a, prev_b = "base", "base"
    for i in range(35):
        na, nb = f"a_{i}", f"b_{i}"
        concepts.append(ConceptSpec(unit_id=na, name=na, refs=(prev_a, prev_b)))
        concepts.append(ConceptSpec(unit_id=nb, name=nb, refs=(prev_a, prev_b)))
        prev_a, prev_b = na, nb
    t = build_periodic_prime_table(concepts, density_mode="pack")
    assert len(t.primes) == 1
    assert len(t.composites) == 70
    assert t.benchmark.roundtrip_verified is True
    assert all(c.fits_uint64 for c in t.composites)

    # Mutual recursion cycle A <-> B calling leaf L
    cyc = [
        ConceptSpec(unit_id="L", name="leaf", density_hint=1.0),
        ConceptSpec(unit_id="A", name="alpha", refs=("B", "L"), density_hint=2.0),
        ConceptSpec(unit_id="B", name="beta", refs=("A",), density_hint=2.0),
        ConceptSpec(unit_id="C", name="caller", refs=("A",)),
    ]
    tc = build_periodic_prime_table(cyc, density_mode="pack", auto_condense=False)
    statuses = {sp.status for sp in tc.primes}
    assert "scc_nucleus" in statuses and "suspect_prime" in statuses
    assert tc.benchmark.roundtrip_verified is True


# -------------------------------------------------------------------- 6. Real Code, Blind Dedup, Auto-Condense & Compression

def test_blind_equivalence_deduplication_and_compression_on_code() -> None:
    sources = {
        "mod.py": (
            "def add_one(x):\n    return x + 1\n\n"
            "def inc_val(y):\n    return y + 1\n\n"
            "def dbl(z):\n    return z * 2\n\n"
            "def neg(k):\n    return -k\n\n"
            "def sq(n):\n    return n * n\n\n"
            "def hub(v):\n    return add_one(dbl(neg(sq(v))))\n\n"
            "def pipe_a(v):\n    return hub(v) + inc_val(v)\n\n"
            "def pipe_b(v):\n    return hub(v) + dbl(v)\n"
        ),
    }
    table = analyze_sources_primes(sources, density_mode="pack", auto_condense=True)
    # add_one and inc_val have identical blind bodies -> collapse into 1 Suspect Prime!
    assert table.benchmark.dedup_collapsed_count == 1
    assert table.benchmark.prime_count == 4
    assert table.benchmark.composite_count == 3
    assert table.benchmark.roundtrip_verified is True
    # hub has 4 distinct primes and in_degree == 2 -> auto-condensed into D >= 1!
    assert len(table.condensations) == 1
    p_hub, hub_facs = table.condensations[0]
    assert (p_hub >> 8) >= 1
    assert len(hub_facs) == 4
    # Floor-normalized containment sees all 4 floor primes inside pipe_a!
    for leaf_p, _ in hub_facs:
        assert molecule_contains(table, table.composites[-1].factors, leaf_p, normalize_floor=True) is True


def test_polyglot_c_source_extraction() -> None:
    c_src = (
        "static int leaf_add(int a, int b) { return a + b; }\n"
        "static int leaf_mul(int a, int b) { return a * b; }\n"
        "int combine(int x, int y) { return leaf_add(x, y) + leaf_mul(x, y); }\n"
    )
    table = analyze_sources_primes({"math.c": c_src}, density_mode="pack", auto_condense=False)
    assert table.benchmark.roundtrip_verified is True
    assert len(table.primes) >= 2
    assert len(table.composites) >= 1


# -------------------------------------------------------------------- 7. CLI Wiring, Aliases, FIFO Safety & Lazy Exports

def test_primes_cli_aliases_json_fifo_and_lazy_exports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Equations via CLI (--json)
    rc = cli_main(["primes", "--equations", "F = m * a; E = m * c^2; W = F * d", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["prime_count"] == 4
    assert payload["composite_count"] == 3
    assert payload["benchmark"]["roundtrip_verified"] is True

    # 2. Aliases (`periodic`, `atoms`, `suspect`) on a real file + `--legend`
    sample = tmp_path / "sample.py"
    sample.write_text(
        "def a(x):\n    return x + 1\n\ndef b(x):\n    return x * 3\n\ndef c(x):\n    return a(b(x))\n",
        encoding="utf-8",
    )
    for alias in ("periodic", "atoms", "suspect"):
        rc_a = cli_main([alias, str(sample), "--mode", "pack"])
        assert rc_a == 0
        out = capsys.readouterr().out
        assert "Prism Periodic Prime Table" in out
        assert "lossless roundtrip: PASS" in out

    rc_leg = cli_main(["primes", str(sample), "--legend"])
    assert rc_leg == 0
    leg_out = capsys.readouterr().out
    assert "H=2:" in leg_out and "---" in leg_out

    # 3. Reject bare str/Path in analyze_paths_primes (safe_io invariant)
    with pytest.raises(ValueError):
        analyze_paths_primes(str(sample))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        analyze_paths_primes(sample)  # type: ignore[arg-type]

    # 4. Reject invalid CLI combos
    for bad_argv in (
        ["primes", "--equations", "F = m * a", str(sample)],
        ["primes", "--top", "-1"],
        ["primes", "--equations", "   "],
        ["primes", str(tmp_path / "does_not_exist.py")],
    ):
        with pytest.raises(SystemExit) as exc_info:
            cli_main(bad_argv)
        assert exc_info.value.code == 2
        capsys.readouterr()

    # 5. Lazy exports through top-level `prism`
    for sym in (
        "PERIODIC_ELEMENTS",
        "primes_in_field",
        "prime_to_element",
        "encode_periodic_formula",
        "parse_periodic_formula",
        "build_periodic_prime_table",
        "condense_molecule",
        "fission_prime",
        "molecule_gcd",
        "analyze_paths_primes",
        "format_prime_report",
    ):
        assert hasattr(prism, sym), f"missing lazy export prism.{sym}"
    assert "Prism Periodic Prime Table" in format_prime_report(analyze_paths_primes([sample]))


# -------------------------------------------------------------------- 8. Skeptic Audit Regression Tests (v0.17.0 Opus + Astra P1/P2)

def test_skeptic_nested_equations_exponents_duplicates_and_legend(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Nested exponentiation preserves exact multiplicity: E=a^2; F=E^2; G=a^4 -> H2, H4, H4
    rc = cli_main(["primes", "--equations", "E=a^2; F=E^2; G=a^4", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert [c["formula"] for c in payload["composites"]] == ["H2", "H4", "H4"]
    assert payload["benchmark"]["roundtrip_verified"] is True

    # No silent exponent clamping (> MAX_EXPONENT, 0, negative, fractional, duplicate LHS all rejected!)
    for bad_eq in (
        [f"Y = a^{MAX_EXPONENT + 1}"],
        ["Z = x^0"],
        ["Q = c^2.5"],
        ["R = c^-2"],
        ["A = b", "A = c"],
    ):
        with pytest.raises(ValueError):
            extract_equation_concepts(bad_eq)

    # --legend MUST include `# CONDENSE` rules whenever auto-condensation promotes a hub
    rc_l = cli_main(["primes", "--equations", "F=a*b*c*d; X=F*x; Y=F*y", "--legend"])
    assert rc_l == 0
    leg = capsys.readouterr().out
    assert "# CONDENSE" in leg and "Cs=1:1:" in leg


def test_skeptic_scc_caller_propagation_and_auto_condense_equivalence() -> None:
    # 1. SCC caller MUST inherit reachable external atoms: b->c,a; c->b; x->b
    cyc = [
        ConceptSpec(unit_id="a", name="a", density_hint=1.0),
        ConceptSpec(unit_id="b", name="b", refs=("c", "a"), density_hint=2.0),
        ConceptSpec(unit_id="c", name="c", refs=("b",), density_hint=2.0),
        ConceptSpec(unit_id="x", name="x", refs=("b",)),
    ]
    tc = build_periodic_prime_table(cyc, density_mode="pack", auto_condense=False)
    a_prime = next(sp.prime for sp in tc.primes if sp.canonical_name == "a")
    caller_comp = tc.composites[-1]
    assert molecule_contains(tc, caller_comp.factors, a_prime, normalize_floor=True) is True

    # 2. Auto-condensation MUST preserve exact floor equivalence on diamond DAGs!
    #    a,b,c,d leaves; h->abcd; j->a; x->h,j; y->h
    dia = [
        ConceptSpec(unit_id=n, name=n, density_hint=float(i + 1))
        for i, n in enumerate(("a", "b", "c", "d"))
    ] + [
        ConceptSpec(unit_id="h", name="h", refs=("a", "b", "c", "d")),
        ConceptSpec(unit_id="j", name="j", refs=("a",)),
        ConceptSpec(unit_id="x", name="x", refs=("h", "j")),
        ConceptSpec(unit_id="y", name="y", refs=("h",)),
    ]
    t_off = build_periodic_prime_table(dia, density_mode="pack", auto_condense=False)
    t_on = build_periodic_prime_table(dia, density_mode="pack", auto_condense=True)
    assert len(t_on.condensations) == 1
    assert len(t_off.composites) == len(t_on.composites)
    for c_off, c_on in zip(t_off.composites, t_on.composites):
        assert expand_to_floor(t_on, c_on.factors) == expand_to_floor(t_off, c_off.factors)


def test_skeptic_fission_intermediate_cycles_resurrection_and_truncation() -> None:
    # Condense A = 2^2, then B = A^2, then attempt cyclic fission A -> B^2 -> MUST raise ValueError!
    concepts = [
        ConceptSpec(unit_id="u", name="u", density_hint=1.0),
        ConceptSpec(unit_id="v", name="v", density_hint=2.0),
        ConceptSpec(unit_id="c", name="c", refs=("u", "u", "v")),
    ]
    t0 = build_periodic_prime_table(concepts, density_mode="pack", auto_condense=False)
    t1, p_a = condense_molecule(t0, {2: 2}, target_field=1)
    t2, p_b = condense_molecule(t1, {p_a: 2}, target_field=2)
    with pytest.raises(ValueError, match="cycle"):
        fission_prime(t2, p_a, [(p_b, 2)])

    # Fission must NOT silently clamp exponents > MAX_EXPONENT
    half_plus = (MAX_EXPONENT // 2) + 1
    with pytest.raises(ValueError, match="MAX_EXPONENT"):
        fission_prime(t2, p_a, [(3, half_plus)])

    # Fission must NOT resurrect already-retired primes
    t_f1 = fission_prime(t0, 2, [(5, 1), (13, 1)])
    with pytest.raises(ValueError, match="resurrect"):
        fission_prime(t_f1, 3, [(2, 1), (7, 1)])

    # Fission must NOT collide with an unlabeled auto-condensed prime
    dia = [ConceptSpec(unit_id=n, name=n, density_hint=float(i + 1)) for i, n in enumerate(("a", "b", "c", "d"))] + [
        ConceptSpec(unit_id="h", name="h", refs=("a", "b", "c", "d")),
        ConceptSpec(unit_id="x", name="x", refs=("h",)),
        ConceptSpec(unit_id="y", name="y", refs=("h",)),
    ]
    t_ac = build_periodic_prime_table(dia, density_mode="pack", auto_condense=True)
    p_cond = t_ac.condensations[0][0]
    with pytest.raises(ValueError, match="condensed"):
        fission_prime(t_ac, 2, [(p_cond, 1), (11, 1)])


def test_skeptic_primality_factorization_bijection_and_overflow_guards() -> None:
    # Famous 13-base strong pseudoprime 3317044064679887385961981 = 1287836182261 * 2575672364521
    pseudo = 3_317_044_064_679_887_385_961_981
    assert is_prime(pseudo) is False

    # Perfect square of 61-bit Mersenne prime splits in O(1) without hanging!
    m61 = (1 << 61) - 1
    assert is_prime(m61) is True
    assert factorize_molecule(m61 * m61) == ((m61, 2),)
    # Product of 31-bit & 61-bit Mersenne primes splits quickly via bounded Brent-Pollard rho!
    m31 = (1 << 31) - 1
    assert factorize_molecule(m31 * m61) == ((m31, 1), (m61, 1))

    # Formula encode <-> parse symmetry & strict canonical bijection
    assert parse_periodic_formula(encode_periodic_formula(2**65)) == ((2, 65),)
    for non_canon in ("HH", "HeH", "H2H", "U" + "u" * 309):
        with pytest.raises(ValueError):
            parse_periodic_formula(non_canon)
    for non_canon_addr in ("0:7", "007", "01:1", "9" * 4000):
        with pytest.raises(ValueError):
            parse_density_addr(non_canon_addr)

    # Extreme IEEE-754 density_hint spread (0.1 vs 1e308) and whitespace-only body never crash!
    ext = [
        ConceptSpec(unit_id="lo", name="lo", body="   ", density_hint=0.1),
        ConceptSpec(unit_id="hi", name="hi", body="   ", density_hint=1e308),
    ]
    t_ext = build_periodic_prime_table(ext, density_mode="jump")
    assert len(t_ext.primes) == 2 and t_ext.benchmark.roundtrip_verified is True

    # >1,000 chained condensations expand iteratively with zero RecursionError!
    from prism.primes import PrimePeriodicTable

    chain_primes = [nth_prime(i) for i in range(1, 1105)]
    conds = tuple((chain_primes[i + 1], ((chain_primes[i], 1),)) for i in range(1100))
    deep_tbl = PrimePeriodicTable(density_mode="pack", primes=(), composites=(), condensations=conds)
    assert expand_to_floor(deep_tbl, {chain_primes[1100]: 1}) == {2: 1}


def test_skeptic_python_ast_order_shadowing_external_calls_and_real_fifo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Exact source-order chiral_order, shadowed local param, and distinct custom external calls!
    src = (
        "def a(x):\n    return mylib.alpha(x)\n\n"
        "def b(x):\n    return mylib.beta(x)\n\n"
        "def caller(a):\n    return a(1) + b(2)\n\n"
        "def ordered():\n    a(1)\n    b(2)\n"
    )
    tbl = analyze_sources_primes({"m.py": src}, density_mode="pack", auto_condense=False)
    # a and b call DIFFERENT external funcs mylib.alpha vs mylib.beta -> stay 2 distinct primes!
    assert tbl.benchmark.dedup_collapsed_count == 0
    by_name = {sp.canonical_name: sp.prime for sp in tbl.primes}
    assert "a" in by_name and "b" in by_name
    # caller(a) shadows `a` as a parameter -> only depends on `b`, NOT global `a`!
    caller_c = next(c for c in tbl.composites if "L7-L8" in c.address)
    assert dict(caller_c.factors) == {by_name["b"]: 1}
    # ordered() calls a() then b() -> chiral_order is strictly (p_a, p_b), NOT reversed!
    ord_c = next(c for c in tbl.composites if "L10-L12" in c.address)
    assert ord_c.chiral_order == (by_name["a"], by_name["b"])

    # 2. Real POSIX FIFO safety: directory walk skips FIFO without hanging; explicit FIFO path fails closed!
    if hasattr(os, "mkfifo"):
        fifo_dir = tmp_path / "fifo_case"
        fifo_dir.mkdir()
        (fifo_dir / "ok.py").write_text("def leaf():\n    return 1\n", encoding="utf-8")
        fifo_path = fifo_dir / "trap.py"
        os.mkfifo(fifo_path)
        t_dir = analyze_paths_primes([fifo_dir])
        assert len(t_dir.primes) == 1 and t_dir.primes[0].canonical_name == "leaf"
        t_fifo = analyze_paths_primes([fifo_path])
        assert any("trap.py" in p for p in t_fifo.unreadable_paths)
        rc_fifo = cli_main(["primes", str(fifo_path)])
        assert rc_fifo == 1
        assert "trap.py" in capsys.readouterr().err


def test_primes_resolves_cross_file_lazy_imports_and_dotted_modules() -> None:
    """v0.18.0: lazy imports (`from pkg import lib as lb; lb.leaf()`) & dotted `import pkg.lib`
    resolve cross-file into CompositeMolecules instead of being misclassified as leaf Primes."""
    src_cli = (
        "import pkg.extra\n\n"
        "def run_cli(x):\n"
        "    from pkg import lib as lb\n"
        "    from pkg.io_mod import read_val as rv\n"
        "    def nested_only_import():\n"
        "        from pkg import decoy as lb\n"
        "        return 0\n"
        "    return lb.leaf(rv(x)) + pkg.extra.scale(x)\n"
    )
    src_lib = "def leaf(x):\n    if x < 0:\n        raise ValueError(x)\n    return x + 1\n"
    src_io = "def read_val(x):\n    return int(x)\n"
    src_extra = "def scale(x):\n    return x * 3\n"
    src_decoy = "def leaf(x):\n    return -999\n"

    tbl = analyze_sources_primes(
        {
            "pkg/cli.py": src_cli,
            "pkg/lib.py": src_lib,
            "pkg/io_mod.py": src_io,
            "pkg/extra.py": src_extra,
            "pkg/decoy.py": src_decoy,
        },
        density_mode="pack",
        auto_condense=False,
    )
    # run_cli must be classified as a Composite referencing leaf, read_val, and scale (NOT a leaf Prime!)
    prime_names = {sp.canonical_name for sp in tbl.primes}
    assert "run_cli" not in prime_names
    assert len(tbl.composites) == 1
    comp = tbl.composites[0]
    floor = expand_to_floor(tbl, comp.molecule_int)
    assert len(floor) == 3
    # Decoy leaf (from nested def import) must NOT leak into outer run_cli!
    decoy_primes = [sp.prime for sp in tbl.primes if any(a.startswith("@F1:") for a in sp.addresses)]
    for dp in decoy_primes:
        assert dp not in floor


def test_primes_v18_skeptic_import_scoping_external_guards_and_dict_order() -> None:
    """v0.18.0 Astra skeptic regressions: nested closure import scoping, external/stdlib shadowing
    over corpus imports, distinct external alias fingerprinting (`math` vs `cmath`), sequential
    rebind order, comprehension scope isolation, module-level `try:` imports, and dict eval order."""
    # 1) Nested closure `def g(): import b as m; m.hit()` + outer `m.hit()` -> [b, a],
    #    sequential `import a as m; m.hit(); import b as m; m.hit()` -> [a, b],
    #    `try: import a as tr` at module level, comprehension `[m.hit() for m in xs]`,
    #    and dict `{a.hit(): b.hit(), d.hit(): 1}` -> order (a, b, d)!
    srcs = {
        "a.py": "def hit():\n    return 1\n\ndef sqrt(x):\n    return x\n",
        "b.py": "def hit():\n    return 2\n",
        "d.py": "def hit():\n    return 3\n",
        "use.py": (
            "try:\n"
            "    import a as m\n"
            "except ImportError:\n"
            "    pass\n"
            "import a, b, d\n\n"
            "def nested_scope():\n"
            "    def g():\n"
            "        import b as m\n"
            "        return m.hit()\n"
            "    return m.hit()\n\n"
            "def seq_rebind():\n"
            "    import a as q\n"
            "    x = q.hit()\n"
            "    import b as q\n"
            "    return x + q.hit()\n\n"
            "def comp_no_escape(xs):\n"
            "    first = m.hit()\n"
            "    return first, [m.hit() for m in xs]\n\n"
            "def dict_order():\n"
            "    return {a.hit(): b.hit(), d.hit(): 1}\n\n"
            "def ext_shadow_global():\n"
            "    import math as m\n"
            "    return m.sqrt(4)\n\n"
            "def ext_from_stdlib():\n"
            "    from math import sqrt\n"
            "    return sqrt(4)\n"
        ),
    }
    tbl = analyze_sources_primes(srcs, density_mode="pack", auto_condense=False)
    p_map = {}
    for sp in tbl.primes:
        for addr in sp.addresses:
            p_map[(addr.split(":")[0], sp.canonical_name)] = sp.prime
    pa = p_map[("@F0", "hit")]
    pb = p_map[("@F1", "hit")]
    pd = p_map[("@F2", "hit")]
    # Helper to find composite by function line in use.py (@F3)
    use_lines = srcs["use.py"].splitlines()
    def comp_for(fn_name: str):
        ln = next(i + 1 for i, l in enumerate(use_lines) if l.startswith(f"def {fn_name}("))
        return next((c for c in tbl.composites if c.address.startswith(f"@F3:L{ln}-")), None)

    assert comp_for("nested_scope").chiral_order == (pb, pa)
    assert comp_for("seq_rebind").chiral_order == (pa, pb)
    assert comp_for("comp_no_escape").chiral_order == (pa,)
    assert comp_for("dict_order").chiral_order == (pa, pb, pd)
    # External stdlib imports must NEVER falsely bind corpus `a.py::sqrt`!
    assert comp_for("ext_shadow_global") is None
    assert comp_for("ext_from_stdlib") is None

    # 2) `import math as lib` vs `import cmath as lib` emit distinct canonical external calls -> 2 distinct primes!
    s_ext = {
        "m1.py": "import math as lib\n\ndef f(x):\n    return lib.sqrt(x)\n",
        "m2.py": "import cmath as lib\n\ndef f(x):\n    return lib.sqrt(x)\n",
    }
    t_ext = analyze_sources_primes(s_ext, density_mode="pack", auto_condense=False)
    assert len(t_ext.primes) == 2 and t_ext.benchmark.dedup_collapsed_count == 0
