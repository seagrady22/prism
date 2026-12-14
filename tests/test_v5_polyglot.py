"""Tests for Prism v5 Universal 19-Language Skeleton Extractors (10 new languages)."""
from __future__ import annotations

import pytest

from prism.demand_cache import PARSER_CACHE_VERSION
from prism.mcp_server import SERVER_VERSION
from prism.skeleton import SUPPORTED_SKELETON_SUFFIXES, SkeletonEvent, extract_skeleton


def _assert_disjoint_invariants(evs: tuple[SkeletonEvent, ...], total_lines: int) -> None:
    assert len(evs) > 0
    prev_end = 0
    for ev in evs:
        assert 1 <= ev.start_line <= ev.end_line <= total_lines, f"bad span: {ev}"
        assert ev.start_line > prev_end, f"overlap/order violation: {ev.start_line} <= {prev_end} on {ev}"
        assert ev.signature.strip(), f"empty signature on {ev}"
        prev_end = ev.end_line


def test_v5_version_and_19_language_suffixes() -> None:
    assert SERVER_VERSION == "0.6.0"
    assert PARSER_CACHE_VERSION == "prism-skel-v5"
    for ext in (".java", ".cs", ".kt", ".swift", ".php", ".rb", ".sh", ".f90", ".m", ".pl"):
        assert ext in SUPPORTED_SKELETON_SUFFIXES


def test_java_csharp_kotlin_swift_extractors() -> None:
    java_src = (
        "package org.demo;\nimport java.util.List;\n\n"
        "/** Broker record. */\n"
        "public class Broker {\n"
        "    public int send(String msg) {\n"
        "        return msg.length();\n"
        "    }\n"
        "}\n"
    )
    jevs = extract_skeleton(java_src, "Broker.java")
    _assert_disjoint_invariants(jevs, len(java_src.splitlines()))
    assert any("Broker.send" in e.event_id for e in jevs)

    cs_src = (
        "using System;\nnamespace Demo {\n"
        "  public class Engine {\n"
        "    public int Run(string x) {\n"
        "      return x.Length;\n"
        "    }\n"
        "  }\n"
        "}\n"
    )
    cevs = extract_skeleton(cs_src, "Engine.cs")
    _assert_disjoint_invariants(cevs, len(cs_src.splitlines()))
    assert any("Engine.Run" in e.event_id for e in cevs)

    kt_src = (
        "package demo\nimport kotlin.math.max\n\n"
        "class Router {\n"
        "    suspend fun dispatch(path: String): Int {\n"
        "        return path.length\n"
        "    }\n"
        "}\n"
    )
    kevs = extract_skeleton(kt_src, "Router.kt")
    _assert_disjoint_invariants(kevs, len(kt_src.splitlines()))
    assert any("Router.dispatch" in e.event_id for e in kevs)

    sw_src = (
        "import Foundation\n\n"
        "public struct Request {\n"
        "    public func parse() -> Int {\n"
        "        return 1\n"
        "    }\n"
        "}\n"
    )
    sevs = extract_skeleton(sw_src, "Request.swift")
    _assert_disjoint_invariants(sevs, len(sw_src.splitlines()))
    assert any("Request.parse" in e.event_id for e in sevs)


def test_php_ruby_shell_fortran_matlab_perl_extractors() -> None:
    php_src = (
        "<?php\nnamespace App\\Http;\nuse App\\Kernel;\n\n"
        "/** Request router. */\n"
        "class Router {\n"
        "    public const VERSION = 1;\n"
        "    public function dispatch(string $uri): int {\n"
        "        return strlen($uri);\n"
        "    }\n"
        "}\n"
    )
    pevs = extract_skeleton(php_src, "Router.php")
    _assert_disjoint_invariants(pevs, len(php_src.splitlines()))
    assert any("Router.dispatch" in e.event_id for e in pevs)

    rb_src = (
        "require 'json'\n\n"
        "module Billing\n"
        "  class Ledger\n"
        "    def self.balance(rows)\n"
        "      rows.sum { |r| r[:amount] }\n"
        "    end\n"
        "    def post(x)\n"
        "      return 0 if x.nil?\n"
        "      x + 1\n"
        "    end\n"
        "  end\n"
        "end\n"
    )
    revs = extract_skeleton(rb_src, "ledger.rb")
    _assert_disjoint_invariants(revs, len(rb_src.splitlines()))
    assert any("Billing.Ledger.self.balance" in e.event_id for e in revs)
    assert any("Billing.Ledger.post" in e.event_id for e in revs)

    sh_src = (
        "#!/usr/bin/env bash\n"
        "source ./common.sh\n"
        "export MAX_RETRIES=3\n"
        "# Resolve node version\n"
        "nvm_resolve_version() {\n"
        "  local v=\"${1:-lts}\"\n"
        "  echo \"${v}\"\n"
        "}\n"
    )
    shevs = extract_skeleton(sh_src, "nvm.sh")
    _assert_disjoint_invariants(shevs, len(sh_src.splitlines()))
    assert any("nvm_resolve_version" in e.event_id for e in shevs)

    f90_src = (
        "! Quantum energy kernel\n"
        "MODULE qs_energy\n"
        "  USE kinds, ONLY: dp\n"
        "  TYPE :: grid_t\n"
        "    INTEGER :: n\n"
        "  END TYPE grid_t\n"
        "CONTAINS\n"
        "  SUBROUTINE compute_scf(n)\n"
        "    INTEGER, INTENT(IN) :: n\n"
        "  END SUBROUTINE compute_scf\n"
        "END MODULE qs_energy\n"
    )
    fevs = extract_skeleton(f90_src, "qs_energy.F90")
    _assert_disjoint_invariants(fevs, len(f90_src.splitlines()))
    assert any("qs_energy.compute_scf" in e.event_id for e in fevs)

    mat_src = (
        "% Propagate spin state\n"
        "function rho = step(L, rho, dt)\n"
        "  sub = rho(1:end);\n"
        "  if dt > 0\n"
        "    rho = L * sub;\n"
        "  end\n"
        "end\n"
        "function y = helper(x)\n"
        "  y = x' * x;\n"
        "end\n"
    )
    mevs = extract_skeleton(mat_src, "step.m")
    _assert_disjoint_invariants(mevs, len(mat_src.splitlines()))
    assert [e.event_id for e in mevs] == ["step.m::step", "step.m::helper"]
    assert mevs[0].end_line == 7  # `rho(1:end)` inside parens MUST NOT close `function` early!

    pl_src = (
        "package GL;\n"
        "use strict;\n"
        "use warnings;\n\n"
        "# Post double-entry transaction\n"
        "sub post_transaction {\n"
        "    my ($self, $form) = @_;\n"
        "    return 1;\n"
        "}\n"
    )
    plevs = extract_skeleton(pl_src, "GL.pm")
    _assert_disjoint_invariants(plevs, len(pl_src.splitlines()))
    assert any("GL.post_transaction" in e.event_id for e in plevs)


def test_python_whitespace_only_docstring_does_not_crash() -> None:
    src = 'def f():\n    """   \n    """\n    return 1\n'
    evs = extract_skeleton(src, "numba_edge.py")
    assert len(evs) == 1
    assert evs[0].event_id == "numba_edge.py::f"
