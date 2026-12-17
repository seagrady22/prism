"""Tests for Prism Exact Rational Stoichiometry, Conservation Laws & Polyrhythmic Metering."""
from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.mcp_server import PrismMCPServer
from prism.skeleton import estimate_tokens
from prism.stoich import (
    RationalMeterReport,
    ReactionBalanceReport,
    ResourceAuditReport,
    StoichiometryReport,
    analyze_paths_stoich,
    analyze_rational_meter,
    analyze_stoichiometry,
    audit_resource_stoichiometry,
    balance_reaction,
    bjorklund_rhythm,
    format_stoich_report,
    rational_nullspace,
    rational_rref,
)
from prism.tag_team import TagTeamPlan, plan_tag_team


# ---------------------------------------------------------------------------
# 1. Exact Rational Linear Algebra over Q (Zero Float Rounding Error)
# ---------------------------------------------------------------------------


def test_rational_rref_and_nullspace_rank_nullity() -> None:
    # Exact decimal float 0.1 + 0.2 - 0.3 == 0 in Q (zero IEEE-754 drift!)
    mat = [
        [0.1, 0.2, -0.3],
        [1, 2, -3],
    ]
    rref, pivots, rank = rational_rref(mat)
    assert rank == 1
    assert pivots == (0,)
    assert rref[0] == (Fraction(1), Fraction(2), Fraction(-3))
    assert rref[1] == (Fraction(0), Fraction(0), Fraction(0))

    ns = rational_nullspace(mat)
    # Rank-Nullity Theorem: rank + nullity == ncols (1 + 2 == 3)
    assert len(ns) + rank == 3
    for vec in ns:
        # Exact S * v == 0 in Q!
        for row in mat:
            dot = sum(Fraction(str(a)) * b for a, b in zip(row, vec))
            assert dot == 0
        # Canonical primitive integer: gcd == 1 and first nonzero > 0
        assert math.gcd(*vec) == 1
        first_nz = next(x for x in vec if x != 0)
        assert first_nz > 0

    assert rational_rref([]) == ((), (), 0)
    assert rational_nullspace([]) == ()

    with pytest.raises(ValueError):
        rational_rref([[1, 2], [3]])
    with pytest.raises(ValueError):
        rational_rref([[float("nan")]])
    with pytest.raises(ValueError):
        rational_rref([[True]])  # type: ignore[list-item]


# ---------------------------------------------------------------------------
# 2. Chemical Stoichiometry, Petri-Net P/T-Invariants & Exact Equation Balancing
# ---------------------------------------------------------------------------


def test_stoichiometry_conservation_laws_and_flux_modes() -> None:
    # 2-state lock automaton: locked (+1 on acquire, -1 on release), unlocked (-1 on acquire, +1 on release)
    # Plus an unpaired leak species `fd` (+1 on leak_fn)
    S = [
        [1, -1, 0],   # locked
        [-1, 1, 0],   # unlocked
        [0, 0, 1],    # fd (unpaired leak!)
    ]
    rep = analyze_stoichiometry(
        S, species=["locked", "unlocked", "fd"], reactions=["acquire", "release", "leak_fd"]
    )
    assert isinstance(rep, StoichiometryReport)
    assert rep.rank == 2
    # P-invariant: locked + unlocked = const -> (1, 1, 0) semipositive moiety!
    assert (1, 1, 0) in rep.conservation_laws
    assert (1, 1, 0) in rep.semipositive_conservation_laws
    assert set(rep.conserved_species) == {"locked", "unlocked"}
    # T-invariant: 1*acquire + 1*release = net 0 -> (1, 1, 0); leak_fd is unbalanced!
    assert (1, 1, 0) in rep.flux_modes
    assert rep.unbalanced_reactions == ("leak_fd",)
    assert math.isclose(rep.balance_ratio, 2.0 / 3.0, rel_tol=1e-5)


def test_exact_chemical_and_protocol_reaction_balancing() -> None:
    # Classic redox: 2 KMnO4 + 16 HCl -> 2 KCl + 2 MnCl2 + 8 H2O + 5 Cl2
    redox = balance_reaction(
        [{"K": 1, "Mn": 1, "O": 4}, {"H": 1, "Cl": 1}],
        [{"K": 1, "Cl": 1}, {"Mn": 1, "Cl": 2}, {"H": 2, "O": 1}, {"Cl": 2}],
        reactant_names=["KMnO4", "HCl"],
        product_names=["KCl", "MnCl2", "H2O", "Cl2"],
    )
    assert isinstance(redox, ReactionBalanceReport)
    assert redox.balanced is True
    assert redox.status == "UNIQUE_BALANCED"
    assert redox.reactant_coeffs == (2, 16)
    assert redox.product_coeffs == (2, 2, 8, 5)

    # Unbalanceable (carbon created out of thin air): H2 + O2 -> H2O + CO2
    bad = balance_reaction(
        [{"H": 2}, {"O": 2}],
        [{"H": 2, "O": 1}, {"C": 1, "O": 2}],
    )
    assert bad.balanced is False
    assert bad.status in ("UNBALANCEABLE", "NON_POSITIVE_SOLUTION")

    # Underdetermined independent sub-reactions: A -> A, B -> B
    und = balance_reaction([{"A": 1}, {"B": 1}], [{"A": 1}, {"B": 1}])
    assert und.status == "UNDERDETERMINED"
    assert und.nullity == 2

    with pytest.raises(ValueError):
        balance_reaction([], [{"H": 1}])
    with pytest.raises(ValueError):
        balance_reaction([{"H": -1}], [{"H": 1}])


# ---------------------------------------------------------------------------
# 3. Music & Deterministic Metering: Bjorklund Rhythm & Exact Q Meter
# ---------------------------------------------------------------------------


def test_bjorklund_euclidean_rhythm_and_rational_meter() -> None:
    # Cuban tresillo E(3, 8) and cinquillo E(5, 8)
    assert bjorklund_rhythm(3, 8) == (1, 0, 0, 1, 0, 0, 1, 0)
    assert bjorklund_rhythm(5, 8) == (1, 0, 1, 1, 0, 1, 1, 0)
    assert bjorklund_rhythm(0, 4) == (0, 0, 0, 0)
    assert bjorklund_rhythm(4, 4) == (1, 1, 1, 1)

    with pytest.raises(ValueError):
        bjorklund_rhythm(5, 4)
    with pytest.raises(ValueError):
        bjorklund_rhythm(1, 0)

    # Exact 1/3 + 1/3 + 1/3 == 1 conservation vs drifting voice + LCM super-period + Tenney height
    m = analyze_rational_meter(
        {
            "triplets": [Fraction(1, 3), Fraction(1, 3), Fraction(1, 3)],
            "hemiola": [Fraction(3, 4), Fraction(3, 4)],  # total = 3/2 (drifts vs bar=1!)
        },
        bar_length=1,
    )
    assert isinstance(m, RationalMeterReport)
    assert m.conserved_voices == ("triplets",)
    assert m.drifting_voices == ("hemiola",)
    assert m.all_conserved is False
    # lcm(1, 3/2) == 3
    assert m.super_period == "3"
    # Ratio 3/2 -> Tenney height log2(3 * 2) == log2(6) ≈ 2.584963
    assert math.isclose(m.max_tenney_height, math.log2(6.0), rel_tol=1e-5)


# ---------------------------------------------------------------------------
# 4. Real Codebase & SPL Resource/Lifecycle Stoichiometry Auditing
# ---------------------------------------------------------------------------


def test_resource_stoichiometry_context_managers_vs_leaks_and_polyglot() -> None:
    sources = {
        "safe.py": (
            "def read_clean(p):\n"
            "    with open(p) as fh:\n"
            "        return fh.read()\n"
        ),
        "leaky.py": (
            "import subprocess\n"
            "def leak_proc(cmd):\n"
            "    return subprocess.Popen(cmd)\n"
            "def open_only(p):\n"
            "    return open(p)\n"
        ),
        "paired_lock.py": (
            "def grab(lk):\n"
            "    lk.acquire()\n"
            "def drop(lk):\n"
            "    lk.release()\n"
        ),
        "wire.rs": (
            "// KIND_ADMIT comment ignored\n"
            "fn check() { let a = KIND_ADMIT; let s = KIND_SEAL_LATCH; }\n"
        ),
        "mem.c": (
            "void leak_c() { void *p = malloc(64); /* free(p) commented out! */ }\n"
        ),
    }
    aud = audit_resource_stoichiometry(sources)
    assert isinstance(aud, ResourceAuditReport)
    # safe.py `with open` is auto-balanced -> does NOT appear as unbalanced!
    unbal_names = {fn for fn, _sp, _d in aud.unbalanced_functions}
    assert "safe.py::read_clean" not in unbal_names
    # paired_lock.py grab(+1) + drop(-1) cancel out -> net lock_mutex == 0!
    assert aud.net_species_delta.get("lock_mutex") == 0
    # wire.rs KIND_ADMIT + KIND_SEAL_LATCH balance -> net seal_latch == 0!
    assert aud.net_species_delta.get("seal_latch") == 0
    # leaky.py and mem.c ARE caught with exact positive deltas!
    assert aud.net_species_delta.get("process_vm") == 1
    assert aud.net_species_delta.get("file_handle") == 1
    assert aud.net_species_delta.get("heap_mem") == 1
    assert "leaky.py::leak_proc" in unbal_names
    assert "mem.c::<module>" in unbal_names


# ---------------------------------------------------------------------------
# 5. Core Integrations (mcp_server, tag_team, cli, __init__)
# ---------------------------------------------------------------------------


def test_stoich_mcp_blind_safe_tag_team_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f_leak = tmp_path / "secret_leaker.py"
    f_leak.write_text(
        "import subprocess\n\n"
        "def launch_worker(cmd):\n"
        "    return subprocess.Popen(cmd)\n\n"
        "def helper_open(path):\n"
        "    return open(path)\n",
        encoding="utf-8",
    )
    f_clean = tmp_path / "clean_mod.py"
    f_clean.write_text(
        "def read_ok(path):\n"
        "    with open(path) as f:\n"
        "        return f.read()\n",
        encoding="utf-8",
    )

    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet(
        {"paths": [str(f_leak), str(f_clean)], "task": "audit leaks", "mode": "skeleton", "budget_tokens": 1200}
    )
    assert res["ok"] is True
    assert "stoich" in res.get("fx", {})
    st_fx = res["fx"]["stoich"]
    assert set(st_fx.keys()) == {"balance_ratio", "conserved_moieties", "unbalanced_species", "rank"}
    assert st_fx["unbalanced_species"] >= 1

    # Blind mode: fx.stoich emitted with ZERO filename/symbol leaks outside decode maps
    blind_res = srv.tool_prism_packet(
        {
            "paths": [str(f_leak), str(f_clean)],
            "task": "audit leaks",
            "mode": "skeleton",
            "budget_tokens": 1200,
            "blind": True,
        }
    )
    assert blind_res["ok"] is True
    assert "stoich" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    blob = json.dumps(scrubbed)
    for secret in ("secret_leaker", "launch_worker", "helper_open", "clean_mod"):
        assert secret not in blob

    # Tag-team plan.stoich + STOICH_LEAK guard + brief_tokens invariant + positional compat
    plan = plan_tag_team(
        tmp_path,
        ["secret_leaker.py", "clean_mod.py"],
        "fix leaks",
        workers=2,
        budget_per_worker=1200,
    )
    assert "secret_leaker.py" in plan.stoich.get("leak_files", [])
    assert plan.to_dict()["stoich"] == plan.stoich
    assert "STOICH_LEAK" in "\n".join(w.brief_text for w in plan.workers)
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)

    pos_plan = TagTeamPlan(
        "r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"sel": 1}, {"b0": 1}, {"g": {}}, {"c": 0}, {"k": 1}
    )
    assert pos_plan.kinetics == {"k": 1}
    assert pos_plan.stoich == {}

    # CLI `prism stoich` / `prism balance` / missing path / unreadable path
    rc = cli_main(["stoich", str(f_leak), "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["ok"] is True
    assert "process_vm" in cli_out["audit"]["unbalanced_species"]

    rc_alias = cli_main(["balance", str(f_leak)])
    assert rc_alias == 0
    assert "PRISM EXACT RATIONAL STOICHIOMETRY" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc:
        cli_main(["stoich", str(tmp_path / "missing.py")])
    assert exc.value.code == 2

    with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
        rc_err = cli_main(["stoich", str(f_leak)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    for sym in (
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
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 6. Skeptic Audit Regression Tests (v0.12.0 Opus + Astra P1/P2 Hardening)
# ---------------------------------------------------------------------------


def test_skeptic_rref_ragged_empty_bit_cap_and_semipositive_cones() -> None:
    # Ragged empty leading row must raise ValueError (not silently discard row 1)
    with pytest.raises(ValueError):
        rational_rref([[], [1]])

    # Empty reactions -> every species is trivially conserved (identity left nullspace!)
    rep_empty_rx = analyze_stoichiometry([[], []], species=["A", "B"])
    assert rep_empty_rx.conservation_laws == ((1, 0), (0, 1))
    assert rep_empty_rx.semipositive_conservation_laws == ((1, 0), (0, 1))

    # Adversarial 16x17 bidiagonal 1e308 / 1e-308 hits rational bit-length cap cleanly
    adv = [[0.0] * 17 for _ in range(16)]
    for i in range(16):
        adv[i][i] = 1e308
        adv[i][i + 1] = 1e-308
    with pytest.raises(ValueError, match="bit-length"):
        rational_nullspace(adv)

    # Astra semipositive moiety hidden by signed RREF basis: [[1,0],[0,1],[1,-2],[-2,1]]
    rep_a = analyze_stoichiometry([[1, 0], [0, 1], [1, -2], [-2, 1]])
    assert len(rep_a.semipositive_conservation_laws) >= 2
    assert (0, 3, 2, 1) in rep_a.semipositive_conservation_laws
    assert (3, 0, 1, 2) in rep_a.semipositive_conservation_laws

    # Opus semipositive moiety (0,0,1,1) hidden by signed RREF basis: [[1,0],[0,1],[1,-1],[-1,1]]
    rep_o = analyze_stoichiometry([[1, 0], [0, 1], [1, -1], [-1, 1]])
    assert (0, 0, 1, 1) in rep_o.semipositive_conservation_laws

    # Opus single reaction B -> A + C finds BOTH conserved moieties (1,1,0) and (0,1,1)
    rep_b = analyze_stoichiometry([[1], [-1], [1]], species=["A", "B", "C"])
    assert set(rep_b.semipositive_conservation_laws) == {(1, 1, 0), (0, 1, 1)}

    # Irreversible flux (default): two leaks [[1, 1]] must NOT cancel via signed (1, -1)!
    rep_leaks = analyze_stoichiometry([[1, 1]], species=["fd"], reactions=["leak_a", "leak_b"])
    assert rep_leaks.semipositive_flux_modes == ()
    assert rep_leaks.unbalanced_reactions == ("leak_a", "leak_b")
    assert rep_leaks.balance_ratio == 0.0

    # Zero-mass compound rejected & impossible positive multi-nullity reaction rejected
    with pytest.raises(ValueError, match="zero total"):
        balance_reaction([{"X": 0}], [{"X": 0}])
    imp = balance_reaction([{"X": 1}, {"X": 1}, {"X": 1}, {"Y": 1}], [{"X": 1}])
    assert imp.balanced is False
    assert imp.status == "NON_POSITIVE_SOLUTION"


def test_skeptic_fast_bjorklund_and_meter_edge_cases() -> None:
    import time

    t0 = time.monotonic()
    big = bjorklund_rhythm(1, 64000)
    elapsed = time.monotonic() - t0
    assert len(big) == 64000 and sum(big) == 1 and big[0] == 1
    assert elapsed < 0.5

    assert bjorklund_rhythm(5, 13) == (1, 0, 0, 1, 0, 1, 0, 0, 1, 0, 1, 0, 0)
    assert bjorklund_rhythm(4, 9) == (1, 0, 1, 0, 1, 0, 1, 0, 0)
    assert sum(bjorklund_rhythm(7, 12)) == 7 and len(bjorklund_rhythm(7, 12)) == 12

    # Huge 10**4500 duration raises clean ValueError (not int_max_str_digits crash)
    with pytest.raises(ValueError, match="bit-length"):
        analyze_rational_meter({"a": [10**4500], "b": [1]})

    # Voices containing ':' produce all 6 distinct pair keys without collision
    m_col = analyze_rational_meter({"a": [1], "a:b": [2], "b:c": [3], "c": [4]})
    assert len(m_col.tenney_heights) == 6


def test_skeptic_full_corpus_cap_ast_receivers_rust_lifetimes_and_fault_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. >128 functions: net_species_delta, functions_with_ops & positive_leaks computed over ALL functions!
    lines = []
    for i in range(64):
        lines.append(f"def f{i:03d}(p):\n    return open(p)\n")
    for i in range(64, 128):
        lines.append(f"def f{i:03d}(fh):\n    fh.close()\n")
    lines.append("def f128(p):\n    return open(p)\n")
    aud_big = audit_resource_stoichiometry({"big.py": "\n".join(lines)})
    assert aud_big.truncated is True
    assert aud_big.functions_with_ops == 129
    assert aud_big.net_species_delta["file_handle"] == 1
    assert any(fn == "big.py::f128" for fn, _sp, d in aud_big.positive_leaks if d > 0)

    # 2. Context wrappers, ternary with, local-var with, non-lock acquire, conditional def & duplicate names
    py_tricky = (
        "from contextlib import closing, ExitStack\n"
        "def safe_wrappers(p, cond):\n"
        "    with closing(open(p)) as a:\n"
        "        pass\n"
        "    with ExitStack() as st:\n"
        "        st.enter_context(open(p))\n"
        "    with (open(p) if cond else open(p)) as b:\n"
        "        pass\n"
        "    fh = open(p)\n"
        "    with fh:\n"
        "        pass\n"
        "def rate_governor(self, event, door, sock):\n"
        "    self.acquire('claude', 'opus')\n"
        "    self.rollback()\n"
        "    door.open()\n"
        "    event.wait()\n"
        "    sock.close()\n"
        "if True:\n"
        "    def hidden_leak(p):\n"
        "        return open(p)\n"
        "def dup(p):\n"
        "    return open(p)\n"
        "def dup(p):\n"
        "    return 1\n"
    )
    aud_py = audit_resource_stoichiometry({"tricky.py": py_tricky})
    leak_fns = {fn for fn, _sp, _d in aud_py.positive_leaks}
    assert "tricky.py::safe_wrappers" not in leak_fns
    assert "tricky.py::rate_governor" not in leak_fns
    assert "tricky.py::hidden_leak" in leak_fns
    assert any(fn.startswith("tricky.py::dup@L") for fn in leak_fns)

    # 3. Rust lifetimes must NOT swallow Box::into_raw, and C realloc must NOT double-count malloc!
    aud_poly = audit_resource_stoichiometry(
        {
            "life.rs": "fn f(x: &'static str) { let p = Box::into_raw(Box::new(1)); let y: &'static str = x; }\n",
            "ok.c": "void g() { void *p = malloc(8); p = realloc(p, 16); free(p); }\n",
        }
    )
    assert aud_poly.net_species_delta["heap_mem"] == 1
    assert any(fn == "life.rs::<module>" for fn, _sp, d in aud_poly.positive_leaks if d == 1)
    assert not any(fn == "ok.c::<module>" for fn, _sp, _d in aud_poly.positive_leaks)

    # 4. Syntax-broken Python file propagates parse_errors & exits non-zero in CLI
    f_bad = tmp_path / "broken.py"
    f_bad.write_text("def f(:\n", encoding="utf-8")
    rc_bad = cli_main(["stoich", str(f_bad)])
    assert rc_bad == 1
    assert "failed to parse" in capsys.readouterr().err.lower()

    # 5. Tag-team audit crash sets status="error" & balance_ratio=None (never faking 1.0!)
    f_ok = tmp_path / "m.py"
    f_ok.write_text("def ok():\n    return 1\n", encoding="utf-8")
    with patch("prism.stoich.audit_resource_stoichiometry", side_effect=RuntimeError("boom")):
        p_err = plan_tag_team(tmp_path, ["m.py"], "audit", workers=1, budget_per_worker=1000)
    assert p_err.stoich["status"] == "error"
    assert p_err.stoich["balance_ratio"] is None
    assert p_err.stoich["error"] == "RuntimeError"
