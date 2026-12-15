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


def test_v5_version_and_27_language_suffixes() -> None:
    assert SERVER_VERSION == "0.6.2"
    assert PARSER_CACHE_VERSION == "prism-skel-v415"
    for ext in (
        ".java", ".cs", ".kt", ".swift", ".php", ".rb", ".sh", ".f90", ".m", ".pl",
        ".scala", ".sc", ".dart", ".lua", ".ex", ".exs", ".jl", ".r",
        ".hs", ".ml", ".mli",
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
    ):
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


def test_fortran_end_if_and_matlab_nested_function_regressions() -> None:
    # Regression caught on cp2k/src/qs_scf.F: END IF inside SUBROUTINE must NOT close the subroutine early
    ftn = (
        "MODULE qs_demo\n"
        "  USE kinds, ONLY: dp\n"
        "CONTAINS\n"
        "  SUBROUTINE scf_step(flag)\n"
        "    LOGICAL :: flag\n"
        "    IF (flag) THEN\n"
        "      CALL inner_work()\n"
        "    END IF\n"
        "    DO i = 1, 10\n"
        "      CALL inner_work()\n"
        "    END DO\n"
        "  END SUBROUTINE scf_step\n"
        "END MODULE qs_demo\n"
    )
    fevs = extract_skeleton(ftn, "qs_demo.F")
    _assert_disjoint_invariants(fevs, len(ftn.splitlines()))
    scf_ev = [e for e in fevs if e.event_id.endswith("::qs_demo.scf_step")][0]
    assert scf_ev.start_line == 4 and scf_ev.end_line == 12

    # Regression caught on spinach/kernel/hamiltonian.m: nested function inside end-terminated function
    mat = (
        "function H = build_ham(x)\n"
        "  y = x + 1;\n"
        "  function tick()\n"
        "    disp(y);\n"
        "  end\n"
        "  H = y * 2;\n"
        "end\n"
        "function z = helper(a)\n"
        "  z = a + 1;\n"
        "end\n"
    )
    mevs = extract_skeleton(mat, "ham.m")
    _assert_disjoint_invariants(mevs, len(mat.splitlines()))
    assert [e.event_id for e in mevs] == ["ham.m::build_ham", "ham.m::helper"]
    assert mevs[0].end_line == 7


def test_tier6_scala_dart_lua_elixir_julia_r_extractors() -> None:
    scala_src = (
        "package org.apache.spark.scheduler\n"
        "import scala.collection.mutable\n\n"
        "/** DAG stage scheduler. */\n"
        "private[spark] class DAGScheduler(val maxRetries: Int) {\n"
        "  private val stageMap = mutable.Map.empty[Int, String]\n"
        "  def submitStage(id: Int): Unit = {\n"
        "    stageMap(id) = \"\"\"running\"\"\"\n"
        "  }\n"
        "}\n"
    )
    sevs = extract_skeleton(scala_src, "DAGScheduler.scala")
    _assert_disjoint_invariants(sevs, len(scala_src.splitlines()))
    assert any("DAGScheduler.submitStage" in e.event_id for e in sevs)

    dart_src = (
        "import 'dart:ui';\n\n"
        "/// Layout box node.\n"
        "abstract class RenderBox {\n"
        "  static const double minExtent = 0.0;\n"
        "  double get width => minExtent;\n"
        "  void performLayout() {\n"
        "    final s = r'raw $not_interp';\n"
        "  }\n"
        "}\n"
    )
    devs = extract_skeleton(dart_src, "box.dart")
    _assert_disjoint_invariants(devs, len(dart_src.splitlines()))
    assert any("RenderBox.performLayout" in e.event_id for e in devs)
    assert any("RenderBox.width" in e.event_id for e in devs)

    lua_src = (
        "local util = require('vim.util')\n"
        "local M = {}\n\n"
        "--[[ Multi-line doc comment ]]\n"
        "function M.dispatch(req)\n"
        "  if req then\n"
        "    for i = 1, 3 do\n"
        "      util.log(i)\n"
        "    end\n"
        "  end\n"
        "  return true\n"
        "end\n"
    )
    levs = extract_skeleton(lua_src, "client.lua")
    _assert_disjoint_invariants(levs, len(lua_src.splitlines()))
    assert any("M.dispatch" in e.event_id for e in levs)

    ex_src = (
        "defmodule Phoenix.Router do\n"
        "  alias Phoenix.Conn\n"
        "  @doc \"\"\"Match incoming path.\"\"\"\n"
        "  def match_path(conn, path) do\n"
        "    if path == \"/\" do\n"
        "      :ok\n"
        "    end\n"
        "  end\n"
        "  def ping(_conn), do: :pong\n"
        "end\n"
    )
    xevs = extract_skeleton(ex_src, "router.ex")
    _assert_disjoint_invariants(xevs, len(ex_src.splitlines()))
    assert any("Phoenix.Router.match_path" in e.event_id for e in xevs)
    assert any("Phoenix.Router.ping" in e.event_id for e in xevs)

    jl_src = (
        "module OptCore\n"
        "using LinearAlgebra\n"
        "mutable struct AffExpr\n"
        "  constant::Float64\n"
        "end\n"
        "\"\"\"Evaluate affine form.\"\"\"\n"
        "function evaluate(a::AffExpr, x::Vector{Float64})\n"
        "  s = x[1:end]\n"
        "  return a.constant + sum(s)\n"
        "end\n"
        "scale(a::AffExpr, k) = a.constant * k\n"
        "end\n"
    )
    jevs = extract_skeleton(jl_src, "aff_expr.jl")
    _assert_disjoint_invariants(jevs, len(jl_src.splitlines()))
    assert any("OptCore.evaluate" in e.event_id for e in jevs)
    assert any("OptCore.scale" in e.event_id for e in jevs)
    eval_ev = [e for e in jevs if e.event_id.endswith("OptCore.evaluate")][0]
    assert eval_ev.end_line == 10  # `x[1:end]` inside [...] MUST NOT close function early!

    r_src = (
        "library(methods)\n\n"
        "#' Fast radix sort wrapper\n"
        "forderv <- function(x, sort = TRUE) {\n"
        "  if (sort) {\n"
        "    return(order(x))\n"
        "  }\n"
        "  x\n"
        "}\n"
    )
    revs = extract_skeleton(r_src, "data.table.R")
    _assert_disjoint_invariants(revs, len(r_src.splitlines()))
    assert any("forderv" in e.event_id for e in revs)


def test_wave9_real_oss_parser_regressions() -> None:
    # 1. Vue 3 TypeScript: uninitialized `export let activeSub: T | undefined` (ASI, no `;` or `=`)
    ts_src = (
        "export let activeSub: Subscriber | undefined\n\n"
        "export enum EffectFlags {\n  ACTIVE = 1 << 0,\n}\n\n"
        "export class ReactiveEffect {\n  run() { return 1 }\n}\n"
    )
    tevs = extract_skeleton(ts_src, "effect.ts")
    _assert_disjoint_invariants(tevs, len(ts_src.splitlines()))
    active_ev = [e for e in tevs if e.event_id.endswith("::activeSub")][0]
    assert active_ev.start_line == 1 and active_ev.end_line == 1
    assert any(e.event_id.endswith("::EffectFlags") for e in tevs)
    assert any(e.event_id.endswith("::ReactiveEffect") for e in tevs)

    # 2. TimescaleDB SQL: CREATE OR REPLACE AGGREGATE with @extschema@ and $$ body
    sql_src = (
        "-- Bookend aggregate\n"
        "CREATE OR REPLACE AGGREGATE @extschema@.first(anyelement, \"any\") (\n"
        "    SFUNC = _ts.first_sfunc,\n"
        "    STYPE = internal\n"
        ");\n\n"
        "CREATE OR REPLACE FUNCTION @extschema@.helper() RETURNS void AS $$\n"
        "BEGIN\n"
        "    PERFORM 1;\n"
        "END;\n"
        "$$ LANGUAGE plpgsql;\n"
    )
    sevs = extract_skeleton(sql_src, "bookend.sql")
    _assert_disjoint_invariants(sevs, len(sql_src.splitlines()))
    assert len(sevs) == 2 and sevs[0].start_line == 1 and sevs[0].end_line == 5
    assert sevs[1].start_line == 7 and sevs[1].end_line == 11

    # 3. R data.table: quoted S3 operator function `"[.data.table" = function(...)`
    r_s3 = (
        '"[.data.table" = function(x, i, j) {\n'
        '  if (missing(i)) return(x)\n'
        '  x\n'
        '}\n'
    )
    revs = extract_skeleton(r_s3, "data.table.R")
    _assert_disjoint_invariants(revs, len(r_s3.splitlines()))
    assert len(revs) == 1 and revs[0].event_id == "data.table.R::[.data.table" and revs[0].end_line == 4

    # 4. Julia compiler: Unicode operator `⊑` + nested parens `@nospecialize(a)`
    jl_uni = (
        'tmerge_field(::JLTypeLattice, @nospecialize(a), @nospecialize(b)) = nothing\n'
        '"""Lattice order."""\n'
        '⊑(𝕃::AbstractLattice, a, b) = a === b\n'
    )
    jevs = extract_skeleton(jl_uni, "abstractlattice.jl")
    _assert_disjoint_invariants(jevs, len(jl_uni.splitlines()))
    assert [e.event_id for e in jevs] == ["abstractlattice.jl::tmerge_field", "abstractlattice.jl::⊑"]
    assert jevs[1].start_line == 2 and jevs[1].end_line == 3

    # 5. Elixir stdlib/Phoenix: standalone `@moduledoc` + `@doc ~S\"\"\"` attached across blank line
    ex_doc = (
        'defmodule Demo do\n'
        '  @moduledoc """\n'
        '  Module overview.\n'
        '  """\n\n'
        '  @doc ~S"""\n'
        '  Parse string.\n'
        '  """\n\n'
        '  def parse(s) do\n'
        '    s\n'
        '  end\n'
        'end\n'
    )
    xevs = extract_skeleton(ex_doc, "demo.ex")
    _assert_disjoint_invariants(xevs, len(ex_doc.splitlines()))
    assert any(e.event_id.endswith("Demo.__doc__") for e in xevs)
    parse_ev = [e for e in xevs if e.event_id.endswith("Demo.parse")][0]
    assert parse_ev.start_line == 6 and parse_ev.end_line == 12


def test_tier7_haskell_and_ocaml_extractors() -> None:
    hs_src = (
        "-- | Pure zipper stack.\n"
        "module XMonad.StackSet (\n"
        "    Stack(..),\n"
        "    focusUp\n"
        ") where\n\n"
        "import qualified Data.Map as M\n"
        "import Data.List (find)\n\n"
        "-- | Non-empty cursor.\n"
        "data Stack a = Stack { focus :: !a, up :: [a], down :: [a] }\n"
        "  deriving (Show, Eq)\n\n"
        "-- | Move focus up.\n"
        "focusUp :: Stack a -> Stack a\n"
        "focusUp (Stack t [] rs) = Stack t (reverse rs) []\n"
        "focusUp (Stack t (l:ls) rs) = Stack l ls (t:rs)\n"
    )
    hevs = extract_skeleton(hs_src, "StackSet.hs")
    _assert_disjoint_invariants(hevs, len(hs_src.splitlines()))
    assert any("XMonad.StackSet" in e.event_id for e in hevs)
    assert any("StackSet.hs::imports" == e.event_id for e in hevs)
    assert any("StackSet.hs::Stack" == e.event_id for e in hevs)
    fup = [e for e in hevs if e.event_id == "StackSet.hs::focusUp"][0]
    assert fup.start_line == 14 and fup.end_line == 17  # grouped type sig + both clauses!

    ml_src = (
        "open Stdlib\n"
        "open Printf\n\n"
        "(** Memo node state. *)\n"
        "type state =\n"
        "  | Running\n"
        "  | Done of int\n\n"
        "module Cache = struct\n"
        "  let empty = []\n"
        "  let rec lookup k = function\n"
        "    | [] -> None\n"
        "    | (k', v) :: tl -> if k = k' then Some v else lookup k tl\n"
        "end\n\n"
        "let eval x = x + 1\n"
    )
    mevs = extract_skeleton(ml_src, "memo.ml")
    _assert_disjoint_invariants(mevs, len(ml_src.splitlines()))
    assert any("memo.ml::imports" == e.event_id for e in mevs)
    assert any("memo.ml::state" == e.event_id for e in mevs)
    assert any("memo.ml::Cache.lookup" == e.event_id for e in mevs)
    assert any("memo.ml::eval" == e.event_id for e in mevs)


def test_wave10_11_real_oss_parser_regressions() -> None:
    # 1. Semgrep OCaml: multi-line string inside `(* ... *)` comment + `let () =` (dune)
    ml_bug = (
        'let () =\n'
        '  print_endline "init"\n\n'
        'let search x =\n'
        '  (* eg:\n'
        '     " - focus-metavariable:\n'
        '         - $A\n'
        '         - $B"*)\n'
        '  x + 1\n\n'
        'let after_comment y = y * 2\n'
    )
    mevs = extract_skeleton(ml_bug, "Match_search_mode.ml")
    _assert_disjoint_invariants(mevs, len(ml_bug.splitlines()))
    assert any(e.event_id.endswith("::after_comment") for e in mevs)
    assert any(e.event_id.endswith("::_unit") for e in mevs)

    # 2. Riverpod Dart: generic method `NewT map<NewT>({...})`
    dart_gen = (
        "sealed class AsyncValue<T> {\n"
        "  NewT map<NewT>({required NewT Function(T) data}) {\n"
        "    return data(value);\n"
        "  }\n"
        "}\n"
    )
    devs = extract_skeleton(dart_gen, "async_value.dart")
    _assert_disjoint_invariants(devs, len(dart_gen.splitlines()))
    assert any(e.event_id.endswith("::AsyncValue.map") for e in devs)

    # 3. Sidekiq Ruby: setter `def queues=(val)` must NOT be treated as endless 1-line method
    rb_set = (
        "class Capsule\n"
        "  def queues=(val)\n"
        "    @queues = val\n"
        "    @weights = {}\n"
        "  end\n"
        "end\n"
    )
    revs = extract_skeleton(rb_set, "capsule.rb")
    _assert_disjoint_invariants(revs, len(rb_set.splitlines()))
    q_ev = [e for e in revs if e.event_id.endswith("::Capsule.queues=")][0]
    assert q_ev.start_line == 2 and q_ev.end_line == 5

    # 4. Mojolicious Perl: `has` attribute + trailing POD block
    pl_mojo = (
        "package Mojo::IOLoop;\n"
        "use Mojo::Base -base;\n"
        "has max_accepts => 0;\n"
        "sub start { return 1; }\n"
        "1;\n\n"
        "=encoding utf8\n\n"
        "=head1 NAME\n\n"
        "Mojo::IOLoop - Minimalistic event loop\n\n"
        "=cut\n"
    )
    pevs = extract_skeleton(pl_mojo, "IOLoop.pm")
    _assert_disjoint_invariants(pevs, len(pl_mojo.splitlines()))
    assert any(e.event_id.endswith("::Mojo::IOLoop.max_accepts") for e in pevs)
    assert any(e.kind == "doc" for e in pevs)

    # 5. GHC Haskell: standalone `{- Note [...] ... -}` doc block
    hs_note = (
        "module Simpl where\n\n"
        "{- Note [Seed the in-scope set]\n"
        "~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~\n"
        "Line 1 of note.\n"
        "Line 2 of note.\n"
        "Line 3 of note.\n"
        "-}\n\n"
        "simpl :: Int -> Int\n"
        "simpl x = x + 1\n"
    )
    hevs = extract_skeleton(hs_note, "Simplify.hs")
    _assert_disjoint_invariants(hevs, len(hs_note.splitlines()))
    assert any(e.kind == "doc" and "Seed_the_in_scope_set" in e.event_id for e in hevs)


def test_mcp_dir_expand_allows_java_package_named_build_under_src(tmp_path) -> None:
    from prism.mcp_server import PrismMCPServer

    # Caught on bazel_java: `src/main/java/com/google/devtools/build/skyframe/` was pruned by `build`
    pkg_dir = tmp_path / "src" / "main" / "java" / "com" / "google" / "devtools" / "build" / "skyframe"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "Eval.java").write_text("public class Eval { public int run() { return 1; } }\n")
    out_dir = tmp_path / "build"
    out_dir.mkdir()
    (out_dir / "Generated.java").write_text("public class Generated {}\n")

    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet({"paths": ["."], "task": "Eval", "budget_tokens": 2000})
    assert "Eval.java" in res["packet"]
    assert "Generated.java" not in res["packet"]


def test_wave12_cpp_requires_ifdef_dual_sig_and_camelcase_macro_regressions() -> None:
    # 1. Drake C++20 `requires scalar_predicate<T>::is_bool` trailing constraint
    drake_src = (
        "template <typename T>\n"
        "void Plant<T>::CalcContact(int x) const\n"
        "  requires scalar_predicate<T>::is_bool\n"
        "{\n"
        "  return;\n"
        "}\n"
        "void next_fn() { return; }\n"
    )
    devs = extract_skeleton(drake_src, "multibody_plant.cc")
    _assert_disjoint_invariants(devs, len(drake_src.splitlines()))
    assert [e.kind for e in devs] == ["func", "func"]
    assert devs[0].end_line == 6

    # 2. seL4 C `#ifdef ... #else ... #endif` dual function header
    sel4_src = (
        "#ifdef CONFIG_KERNEL_MCS\n"
        "void doReplyTransfer(int a, int b)\n"
        "#else\n"
        "void doReplyTransfer(int a, int b, int c)\n"
        "#endif\n"
        "{\n"
        "  return;\n"
        "}\n"
        "void after_fn(void) { return; }\n"
    )
    sevs = extract_skeleton(sel4_src, "thread.c")
    _assert_disjoint_invariants(sevs, len(sel4_src.splitlines()))
    assert any(e.event_id.endswith("::doReplyTransfer") and e.kind == "func" and e.end_line == 8 for e in sevs)
    assert any(e.event_id.endswith("::after_fn") and e.kind == "func" for e in sevs)

    # 3. PETSc semicolon-free CamelCase top-level macro `MatGetDiagonalMarkers(SeqAIJ, 1)`
    petsc_src = (
        "MatGetDiagonalMarkers(SeqAIJ, 1)\n\n"
        "static int MatSeqAIJSetType(int x)\n"
        "{\n"
        "  return x + 1;\n"
        "}\n"
    )
    pevs = extract_skeleton(petsc_src, "aij.c")
    _assert_disjoint_invariants(pevs, len(petsc_src.splitlines()))
    assert pevs[0].event_id.endswith("::MatGetDiagonalMarkers") and pevs[0].end_line == 1
    assert pevs[1].event_id.endswith("::MatSeqAIJSetType") and pevs[1].kind == "func"


def test_wave13_sql_ocaml_lua_rust_regressions() -> None:
    # 1. pgvector SQL: CREATE OPERATOR <sym>, OPERATOR CLASS, CAST, COMMENT ON
    sql_src = (
        "CREATE OPERATOR <-> (\n"
        "  LEFTARG = vector, RIGHTARG = vector, PROCEDURE = l2_distance\n"
        ");\n"
        "COMMENT ON FUNCTION l2_distance(vector, vector) IS 'Euclidean';\n"
        "CREATE OPERATOR CLASS vector_l2_ops FOR TYPE vector USING hnsw AS\n"
        "  OPERATOR 1 <-> (vector, vector) FOR ORDER BY float_ops;\n"
        "CREATE CAST (vector AS real[]) WITH FUNCTION vector_to_float4(vector, int4, bool);\n"
    )
    sevs = extract_skeleton(sql_src, "vector.sql")
    _assert_disjoint_invariants(sevs, len(sql_src.splitlines()))
    assert len(sevs) == 4
    assert any("<->" in e.event_id for e in sevs)
    assert any("vector_l2_ops" in e.event_id for e in sevs)

    # 2. Jane Street Base OCaml: `open!`, `include struct ... end`, `let[@zero_alloc]`, `let[@tail_mod_cons] rec`
    ml_src = (
        "open! Import\n\n"
        "include struct\n"
        "  type ('k, 'v) t = { mutable length : int }\n"
        "  let construct length = { length }\n"
        "end\n\n"
        "let[@zero_alloc] nth_or_null t n = n\n"
        "let[@tail_mod_cons] rec append_loop l1 l2 = l2\n"
    )
    mevs = extract_skeleton(ml_src, "hashtbl.ml")
    _assert_disjoint_invariants(mevs, len(ml_src.splitlines()))
    assert any(e.event_id.endswith("::construct") for e in mevs)
    assert any(e.event_id.endswith("::nth_or_null") for e in mevs)
    assert any(e.event_id.endswith("::append_loop") for e in mevs)

    # 3. OpenResty lua-resty-core: `ffi.cdef[[ ... ]]` inside top-level `if` block
    lua_src = (
        "local ffi = require 'ffi'\n"
        "if subsystem == 'http' then\n"
        "    ffi.cdef[[\n"
        "int ngx_http_lua_ffi_shdict_get(void *zone);\n"
        "    ]]\n"
        "end\n"
        "function _M.get(zone, key)\n"
        "    return nil\n"
        "end\n"
    )
    levs = extract_skeleton(lua_src, "shdict.lua")
    _assert_disjoint_invariants(levs, len(lua_src.splitlines()))
    assert any("ffi.cdef" in e.event_id and e.start_line == 3 and e.end_line == 5 for e in levs)
    assert any(e.event_id.endswith("::_M.get") for e in levs)

    # 4. wgpu Rust: multi-line `use` / `pub(crate) use` import blocks coalesced cleanly
    rs_src = (
        "use crate::{\n"
        "    binding_model, command,\n"
        "};\n"
        "pub(crate) use buffer::{\n"
        "    BufferTracker,\n"
        "};\n\n"
        "pub struct Tracker {}\n"
    )
    revs = extract_skeleton(rs_src, "track/mod.rs")
    _assert_disjoint_invariants(revs, len(rs_src.splitlines()))
    assert revs[0].kind == "imports" and revs[0].start_line == 1 and revs[0].end_line == 6
    assert revs[1].event_id.endswith("::Tracker")


def test_tier8_erlang_clojure_and_cuda_extractors() -> None:
    # 1. Erlang (.erl): module/export/include, record, macro, -spec + multi-clause func with char literals ($.)
    erl_src = (
        "-module(gen_statem).\n"
        "-export([start/1, handle/2]).\n\n"
        "-record(state, {data, mode = idle}).\n"
        "-define(TIMEOUT, 5000).\n\n"
        "%% Start state machine\n"
        "-spec start(term()) -> {ok, pid()}.\n"
        "start(Args) ->\n"
        "    Sep = $.,\n"
        "    {ok, {Args, Sep}}.\n\n"
        "handle(ping, State) ->\n"
        "    {pong, State};\n"
        "handle(stop, _State) ->\n"
        "    ok.\n"
    )
    eevs = extract_skeleton(erl_src, "gen_statem.erl")
    _assert_disjoint_invariants(eevs, len(erl_src.splitlines()))
    assert eevs[0].kind == "imports" and eevs[0].end_line == 2
    assert any(e.event_id.endswith("::state") and e.kind == "class" for e in eevs)
    assert any(e.event_id.endswith("::TIMEOUT") and e.kind == "const" for e in eevs)
    start_ev = [e for e in eevs if e.event_id.endswith("::start")][0]
    assert start_ev.start_line == 7 and start_ev.end_line == 11  # `$.` char literal must NOT end early!
    handle_ev = [e for e in eevs if e.event_id.endswith("::handle")][0]
    assert handle_ev.start_line == 13 and handle_ev.end_line == 16  # both clauses grouped!

    # 2. Clojure (.cljc): ns, defprotocol, defrecord, defn with metadata & char literal `\)`
    clj_src = (
        "(ns datascript.db\n"
        "  (:require [clojure.set :as set]))\n\n"
        ";; Core protocol\n"
        "(defprotocol ISearch\n"
        "  (-search [data pattern]))\n\n"
        "(defn ^:private parse-char [c]\n"
        "  (= c \\)))\n\n"
        "(defonce empty-db {:eavt []})\n"
    )
    cevs = extract_skeleton(clj_src, "db.cljc")
    _assert_disjoint_invariants(cevs, len(clj_src.splitlines()))
    assert cevs[0].kind == "imports" and cevs[0].end_line == 2
    assert any(e.event_id.endswith("::ISearch") and e.kind == "class" and e.start_line == 4 for e in cevs)
    fn_ev = [e for e in cevs if e.event_id.endswith("::parse-char")][0]
    assert fn_ev.kind == "func" and fn_ev.end_line == 9  # `\`)` char literal must NOT close S-exp early!
    assert any(e.event_id.endswith("::empty-db") and e.kind == "const" for e in cevs)

    # 3. CUDA C++ (.cu/.cuh): __global__ + __launch_bounds__(256)
    cu_src = (
        "template <int BLOCK>\n"
        "__global__ void __launch_bounds__(256, 2) flash_fwd_kernel(const float* q, float* out) {\n"
        "    out[threadIdx.x] = q[threadIdx.x];\n"
        "}\n"
    )
    kuevs = extract_skeleton(cu_src, "flash_fwd.cuh")
    _assert_disjoint_invariants(kuevs, len(cu_src.splitlines()))
    assert len(kuevs) == 1 and kuevs[0].kind == "func" and kuevs[0].end_line == 4

    # 4. CUDA/C++ bare namespace macros (`CUB_NAMESPACE_BEGIN`) & template constraint macros (`DEAL_II_CXX20_REQUIRES`)
    ns_cu = (
        "CUB_NAMESPACE_BEGIN\n\n"
        "namespace detail {\n"
        "template <typename T>\n"
        "DEAL_II_CXX20_REQUIRES((is_valid<T>))\n"
        "const T& get_item(const T& x) {\n"
        "  return x;\n"
        "}\n"
        "template <typename T>\n"
        "struct CCCL_DEPRECATED_BECAUSE(\"use tuning\") DispatchRadixSort {\n"
        "  static void Dispatch() {}\n"
        "};\n"
        "}\n\n"
        "CUB_NAMESPACE_END\n"
    )
    nevs = extract_skeleton(ns_cu, "block_scan.cuh")
    _assert_disjoint_invariants(nevs, len(ns_cu.splitlines()))
    assert any(e.event_id.endswith("::detail.get_item") and e.kind == "func" for e in nevs)
    assert any(e.event_id.endswith("::detail.DispatchRadixSort") and e.kind == "class" for e in nevs)
    assert max((e.end_line - e.start_line + 1) for e in nevs if e.kind == "const") <= 2


def test_tier9_solidity_systemverilog_and_nim_extractors() -> None:
    # 1. Solidity (.sol): pragma/import, contract container, modifier, function, struct, event
    sol_src = (
        "// SPDX-License-Identifier: MIT\n"
        "pragma solidity ^0.8.24;\n"
        "import {IPoolManager} from './IPoolManager.sol';\n\n"
        "contract PoolManager {\n"
        "    struct Slot0 { uint160 sqrtPriceX96; }\n"
        "    event Swap(address indexed sender);\n\n"
        "    modifier onlyUnlocked() {\n"
        "        _;\n"
        "    }\n\n"
        "    /// Execute swap\n"
        "    function swap(int256 amount) external onlyUnlocked returns (int256) {\n"
        "        return amount;\n"
        "    }\n"
        "}\n"
    )
    sevs = extract_skeleton(sol_src, "PoolManager.sol")
    _assert_disjoint_invariants(sevs, len(sol_src.splitlines()))
    assert sevs[0].kind == "imports" and sevs[0].end_line == 3
    assert any(e.event_id.endswith("::PoolManager") and e.kind == "class" and e.container_end_line == 17 for e in sevs)
    assert any(e.event_id.endswith("::PoolManager.swap") and e.kind == "method" and e.start_line == 13 for e in sevs)

    # 2. SystemVerilog (.sv): module container, localparam, always_ff, function
    sv_src = (
        "`include \"prim_assert.sv\"\n"
        "module ibex_core #(\n"
        "  parameter int XLEN = 32\n"
        ") (\n"
        "  input logic clk_i\n"
        ");\n"
        "  localparam int WIDTH = 32;\n"
        "  function automatic logic [31:0] add1(input logic [31:0] x);\n"
        "    return x + 1;\n"
        "  endfunction\n"
        "  always_ff @(posedge clk_i) begin : reg_stage\n"
        "    q <= d;\n"
        "  end\n"
        "endmodule\n"
    )
    vevs = extract_skeleton(sv_src, "ibex_core.sv")
    _assert_disjoint_invariants(vevs, len(sv_src.splitlines()))
    assert vevs[0].kind == "imports"
    assert any(e.event_id.endswith("::ibex_core") and e.kind == "class" and e.container_end_line == 14 for e in vevs)
    assert any(e.event_id.endswith("::ibex_core.add1") and e.kind == "method" for e in vevs)
    assert any(e.event_id.endswith("::ibex_core.reg_stage") for e in vevs)

    # 3. Nim (.nim): import, multi-type section, proc with nested #[ ]# comment
    nim_src = (
        "import std/[tables, sequtils]\n\n"
        "type\n"
        "  NodeKind* = enum\n"
        "    nkInt, nkCall\n"
        "  PNode* = ref object\n"
        "    kind*: NodeKind\n\n"
        "## Evaluate expression\n"
        "proc semExpr*(n: PNode): PNode =\n"
        "  #[ nested #[ comment ]# ]#\n"
        "  result = n\n"
    )
    nmevs = extract_skeleton(nim_src, "sem.nim")
    _assert_disjoint_invariants(nmevs, len(nim_src.splitlines()))
    assert nmevs[0].kind == "imports"
    assert any(e.event_id.endswith("::NodeKind") and e.kind == "class" for e in nmevs)
    assert any(e.event_id.endswith("::PNode") and e.kind == "class" for e in nmevs)
    assert any(e.event_id.endswith("::semExpr") and e.kind == "func" and e.start_line == 9 and e.end_line == 12 for e in nmevs)

    # 4. Wave 15 regressions: Nim col-0 `): Ret =` multi-line proc sig + C inline macro attributes (`METHODDEF`, `BROTLI_MODEL`, `LZ4_PACK`)
    nim_ml = (
        "proc addBlock*(\n"
        "  self: ref Processor\n"
        "): bool {.async.} =\n"
        "  result = true\n"
    )
    nm2 = extract_skeleton(nim_ml, "block_processor.nim")
    _assert_disjoint_invariants(nm2, len(nim_ml.splitlines()))
    assert len(nm2) == 1 and nm2[0].end_line == 4

    c_inline_macros = (
        "METHODDEF(int) decompress_onepass(int x);\n"
        "static BROTLI_MODEL(\"small\") int kSeed[2] = {1, 2};\n"
        "LZ4_PACK(typedef struct { int u16; }) LZ4_unalign16;\n"
        "static int *deadlock_graph ABSL_GUARDED_BY(mu) ABSL_PT_GUARDED_BY(mu);\n"
    )
    cevs = extract_skeleton(c_inline_macros, "codec.c")
    _assert_disjoint_invariants(cevs, len(c_inline_macros.splitlines()))
    assert len(cevs) == 4


def test_tier10_lisp_groovy_fsharp_extractors() -> None:
    # 1. Lisp / Emacs Lisp / Racket
    el_src = (
        "(require 'magit-section)\n\n"
        ";; Refresh status\n"
        "(defun magit-refresh (arg)\n"
        "  (when (eq arg ?\\()\n"
        "    t))\n\n"
        "(defvar magit-status-hook nil)\n"
    )
    eevs = extract_skeleton(el_src, "magit-status.el")
    _assert_disjoint_invariants(eevs, len(el_src.splitlines()))
    assert eevs[0].kind == "imports"
    fn_ev = [e for e in eevs if e.event_id.endswith("::magit-refresh")][0]
    assert fn_ev.start_line == 3 and fn_ev.end_line == 6  # `?\(` char lit must not close S-exp early!
    assert any(e.event_id.endswith("::magit-status-hook") and e.kind == "const" for e in eevs)

    # 2. Groovy
    grv_src = (
        "package nextflow\n"
        "import groovy.transform.CompileStatic\n\n"
        "@CompileStatic\n"
        "class Session {\n"
        "    def start(int n) {\n"
        "        return n + 1\n"
        "    }\n"
        "}\n"
    )
    gevs = extract_skeleton(grv_src, "Session.groovy")
    _assert_disjoint_invariants(gevs, len(grv_src.splitlines()))
    assert gevs[0].kind == "imports" and gevs[0].end_line == 2
    assert any(e.event_id.endswith("::Session") and e.kind == "class" and e.container_end_line == 9 for e in gevs)
    assert any(e.event_id.endswith("::Session.start") and e.kind == "method" for e in gevs)

    # 3. F#
    fs_src = (
        "module FSharp.Compiler.Optimizer\n"
        "open System.Collections.Generic\n\n"
        "type OptEnv =\n"
        "    { InlineLimit: int }\n\n"
        "module Inner =\n"
        "    let rec optimize env expr =\n"
        "        expr\n"
    )
    fevs = extract_skeleton(fs_src, "Optimizer.fs")
    _assert_disjoint_invariants(fevs, len(fs_src.splitlines()))
    assert any(e.event_id.endswith("::OptEnv") and e.kind == "class" for e in fevs)
    assert any(e.event_id.endswith("::Inner.optimize") and e.kind == "method" for e in fevs)

    # 4. Wave 16 C/C++ regressions: MicroPython wrapped fn, TinyCC ElfW(Phdr), Nix ctor `#if` before `,`
    c_w16 = (
        "mp_vm_return_kind_t MICROPY_WRAP(mp_execute_bytecode)(int x) {\n"
        "  return x;\n"
        "}\n"
        "static ElfW(Phdr) *fill_phdr(ElfW(Phdr) *ph) {\n"
        "  return ph;\n"
        "}\n"
        "EvalState::EvalState(int a)\n"
        "  : x{a}\n"
        "#if USE_GC\n"
        "  , y(a)\n"
        "#endif\n"
        "{\n"
        "}\n"
    )
    wevs = extract_skeleton(c_w16, "eval.cc")
    _assert_disjoint_invariants(wevs, len(c_w16.splitlines()))
    assert [e.kind for e in wevs] == ["func", "func", "func"]
    assert wevs[0].event_id.endswith("::mp_execute_bytecode")
    assert wevs[1].event_id.endswith("::fill_phdr")
    assert wevs[2].event_id.endswith("::EvalState.EvalState") and wevs[2].end_line == 13


def test_tier11_vhdl_crystal_ada_gleam_extractors() -> None:
    # 1. VHDL (.vhd)
    vhdl_src = (
        "library ieee;\n"
        "use ieee.std_logic_1164.all;\n\n"
        "entity alu is\n"
        "  port (clk : in std_ulogic);\n"
        "end entity alu;\n\n"
        "architecture rtl of alu is\n"
        "  signal acc : std_ulogic;\n"
        "begin\n"
        "  alu_proc: process(clk)\n"
        "  begin\n"
        "    acc <= clk;\n"
        "  end process alu_proc;\n"
        "end architecture rtl;\n"
    )
    vevs = extract_skeleton(vhdl_src, "alu.vhd")
    _assert_disjoint_invariants(vevs, len(vhdl_src.splitlines()))
    assert vevs[0].kind == "imports"
    assert any(e.event_id.endswith("::alu.rtl.alu_proc") and e.kind == "func" for e in vevs)

    # 2. Crystal (.cr)
    cr_src = (
        'require "./fiber"\n\n'
        "class Channel(T)\n"
        "  def send(value : T)\n"
        "    return if value.nil?\n"
        "    value\n"
        "  end\n"
        "end\n"
    )
    cevs = extract_skeleton(cr_src, "channel.cr")
    _assert_disjoint_invariants(cevs, len(cr_src.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Channel.send") and e.kind == "method" and e.end_line == 7 for e in cevs)

    # 3. Ada (.adb)
    ada_src = (
        "with Ada.Text_IO;\n"
        "package body Solver is\n"
        "  procedure Solve(X : Integer) is\n"
        "  begin\n"
        "    null;\n"
        "  end Solve;\n"
        "end Solver;\n"
    )
    aevs = extract_skeleton(ada_src, "solver.adb")
    _assert_disjoint_invariants(aevs, len(ada_src.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Solver.Solve") and e.kind == "method" for e in aevs)

    # 4. Gleam (.gleam)
    glm_src = (
        "import gleam/order\n\n"
        "pub type Dict(k, v)\n\n"
        "/// Map list values\n"
        "pub fn map(list: List(a), fun: fn(a) -> b) -> List(b) {\n"
        "  do_map(list, fun, [])\n"
        "}\n"
    )
    gevs = extract_skeleton(glm_src, "list.gleam")
    _assert_disjoint_invariants(gevs, len(glm_src.splitlines()))
    assert gevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Dict") and e.kind == "class" for e in gevs)
    assert any(e.event_id.endswith("::map") and e.kind == "func" and e.start_line == 5 and e.end_line == 8 for e in gevs)

    # 5. Wave 17 C regressions: Microsoft SAL `_Success_(...)` & inline anonymous `enum { ... }` return type
    c_w17 = (
        "_Must_inspect_result_\n"
        "_Success_(return == 0)\n"
        "int QuicConnAlloc(int x) {\n"
        "  return x;\n"
        "}\n"
        "static enum { BM_OK, BM_ERR } try_migrate(int a) {\n"
        "  return BM_OK;\n"
        "}\n"
    )
    w17_evs = extract_skeleton(c_w17, "connection.c")
    _assert_disjoint_invariants(w17_evs, len(c_w17.splitlines()))
    assert [e.kind for e in w17_evs] == ["func", "func"]
    assert w17_evs[0].event_id.endswith("::QuicConnAlloc")
    assert w17_evs[1].event_id.endswith("::try_migrate")


def test_tier12_d_odin_wgsl_glsl_nix_hcl_extractors() -> None:
    # 1. D (.d) with nested /+ +/ comment, extern (C++) block, class & unittest
    d_src = (
        "module core.ring;\n"
        "import std.stdio;\n\n"
        "/+ outer /+ inner +/ comment +/\n"
        "extern (C++) {\n"
        "  class RingBuf {\n"
        "    this(size_t n) { len = n; }\n"
        "    size_t push(int x) {\n"
        "      return x;\n"
        "    }\n"
        "  }\n"
        "}\n"
        "unittest {\n"
        "  assert(1 == 1);\n"
        "}\n"
    )
    devs = extract_skeleton(d_src, "ring.d")
    _assert_disjoint_invariants(devs, len(d_src.splitlines()))
    assert devs[0].kind == "imports"
    assert any(e.event_id.endswith("::RingBuf.push") and e.kind == "method" for e in devs)
    assert any("unittest" in e.event_id and e.kind == "func" for e in devs)

    # 2. Odin (.odin) with nested block comment, @(attr), struct, proc & when block
    odin_src = (
        "package alloc\n"
        'import "core:mem"\n\n'
        "Arena :: struct {\n"
        "  buf: []byte,\n"
        "}\n\n"
        "@(optimization_mode=\"favor_size\")\n"
        "arena_alloc :: proc(a: ^Arena, size: int) -> rawptr {\n"
        "  return nil\n"
        "}\n"
    )
    oevs = extract_skeleton(odin_src, "arena.odin")
    _assert_disjoint_invariants(oevs, len(odin_src.splitlines()))
    assert oevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Arena") and e.kind == "class" for e in oevs)
    assert any(e.event_id.endswith("::arena_alloc") and e.kind == "func" and e.start_line == 8 for e in oevs)

    # 3. WGSL (.wgsl) with enable, struct, @group/@binding var, @compute fn
    wgsl_src = (
        "enable subgroups;\n\n"
        "struct Params {\n"
        "  count: u32,\n"
        "}\n\n"
        "@group(0) @binding(0)\n"
        "var<uniform> params: Params;\n\n"
        "@compute @workgroup_size(64)\n"
        "fn main(@builtin(global_invocation_id) gid: vec3<u32>) {\n"
        "  let idx = gid.x;\n"
        "}\n"
    )
    wevs = extract_skeleton(wgsl_src, "reduce.wgsl")
    _assert_disjoint_invariants(wevs, len(wgsl_src.splitlines()))
    assert wevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Params") and e.kind == "class" for e in wevs)
    assert any(e.event_id.endswith("::params") and e.kind == "const" and e.start_line == 7 for e in wevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" and e.start_line == 10 for e in wevs)

    # 4. GLSL (.comp) with #version, #define, layout buffer block, and main()
    glsl_src = (
        "#version 450\n"
        "#extension GL_KHR_shader_subgroup_arithmetic : enable\n\n"
        "#define TILE_K 32\n\n"
        "layout(binding = 0) readonly buffer A {\n"
        "  float data[];\n"
        "} bufA;\n\n"
        "void main() {\n"
        "  uint i = gl_GlobalInvocationID.x;\n"
        "}\n"
    )
    gevs = extract_skeleton(glsl_src, "gemm.comp")
    _assert_disjoint_invariants(gevs, len(glsl_src.splitlines()))
    assert gevs[0].kind == "imports"
    assert any(e.event_id.endswith("::TILE_K") and e.kind == "const" for e in gevs)
    assert any(e.event_id.endswith("::A") and e.kind == "class" for e in gevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" for e in gevs)

    # 5. Nix (.nix) with module args, let..in with nested string interpolation, and attrset
    nix_src = (
        "{ lib, pkgs, ... }:\n"
        "let\n"
        "  inherit (lib) mkIf;\n"
        "  helper = x:\n"
        "    let y = x + 1; in ''value=${toString { a = y; }}'';\n"
        "in {\n"
        "  enable = true;\n"
        "  render = x: helper x;\n"
        "}\n"
    )
    nevs = extract_skeleton(nix_src, "mod.nix")
    _assert_disjoint_invariants(nevs, len(nix_src.splitlines()))
    assert any(e.event_id.endswith("::module_args") and e.kind == "func" for e in nevs)
    assert any(e.event_id.endswith("::let.helper") and e.kind == "func" for e in nevs)
    assert any(e.event_id.endswith("::render") and e.kind == "func" for e in nevs)

    # 6. HCL / Terraform (.tf) with terraform block, variable, resource, and heredoc
    hcl_src = (
        'terraform {\n  required_version = ">= 1.6"\n}\n\n'
        'variable "cluster_name" {\n  type = string\n}\n\n'
        'resource "aws_eks_cluster" "this" {\n'
        '  name = var.cluster_name\n'
        '  policy = <<-EOF\n'
        '    {"Version": "2012-10-17"}\n'
        '  EOF\n'
        '}\n'
    )
    hevs = extract_skeleton(hcl_src, "main.tf")
    _assert_disjoint_invariants(hevs, len(hcl_src.splitlines()))
    assert hevs[0].kind == "imports"
    assert any(e.event_id.endswith("::variable.cluster_name") and e.kind == "class" for e in hevs)
    assert any(e.event_id.endswith("::resource.aws_eks_cluster.this") and e.kind == "class" for e in hevs)

    # 7. Wave 18 real-OSS regressions:
    # (a) Python semicolon-separated same-line class assigns (`tinygrad_py` ops.py)
    py_semi = "class Axis:\n  def id(self): return 0\n  DEVICE = 1; GLOBAL = 2; LOCAL = 3\n"
    pevs = extract_skeleton(py_semi, "ops.py")
    _assert_disjoint_invariants(pevs, len(py_semi.splitlines()))
    assert any("DEVICE" in e.event_id and "GLOBAL" in e.event_id for e in pevs)
    # (b) D standalone @trusted qualifier above fn (`dmd_d` cgelem.d)
    d_attr = "@trusted\nprivate int elbitwise(int e) {\n  return e;\n}\n"
    da_evs = extract_skeleton(d_attr, "cgelem.d")
    _assert_disjoint_invariants(da_evs, len(d_attr.splitlines()))
    assert len(da_evs) == 1 and da_evs[0].kind == "func" and da_evs[0].start_line == 1
    # (c) Odin inline @(require_results) proc (`odin_core` linalg_hlsl.odin)
    od_in = '@(require_results) asfloat :: proc "c" (v: int) -> f32 { return 0 }\n'
    od_evs = extract_skeleton(od_in, "linalg.odin")
    _assert_disjoint_invariants(od_evs, 1)
    assert len(od_evs) == 1 and od_evs[0].kind == "func" and od_evs[0].event_id.endswith("::asfloat")
    # (d) Nix multi-line /** ... \n\n ... */ doc comment (`nixpkgs_lib_nix` attrsets.nix)
    nix_doc = "{\n  /**\n    Line 1.\n\n    Line 2.\n  */\n  fold = x: x;\n}\n"
    nd_evs = extract_skeleton(nix_doc, "attrsets.nix")
    _assert_disjoint_invariants(nd_evs, len(nix_doc.splitlines()))
    assert any(e.event_id.endswith("::fold") and e.start_line == 2 for e in nd_evs)


def test_tier13_proto_powershell_lean_cmake_extractors() -> None:
    # 1. Protobuf (.proto)
    proto_src = (
        'syntax = "proto3";\n'
        "package envoy.v3;\n"
        'import "google/protobuf/any.proto";\n\n'
        "message Cluster {\n"
        "  enum DiscoveryType { STATIC = 0; }\n"
        "  string name = 1;\n"
        "}\n\n"
        "service ClusterDiscoveryService {\n"
        "  rpc StreamClusters(Cluster) returns (Cluster);\n"
        "}\n"
    )
    pevs = extract_skeleton(proto_src, "cluster.proto")
    _assert_disjoint_invariants(pevs, len(proto_src.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Cluster.DiscoveryType") and e.kind == "class" for e in pevs)
    assert any(e.event_id.endswith("::ClusterDiscoveryService.StreamClusters") and e.kind == "method" for e in pevs)

    # 2. PowerShell (.psm1)
    ps_src = (
        "using namespace System.Collections.Generic\n\n"
        "<#\n  Installs a scoop app.\n\n  Returns status.\n#>\n"
        "function Install-App {\n"
        "  param($Name)\n"
        '  $msg = @"\n  hello\n"@\n'
        "  return $msg\n"
        "}\n"
    )
    psevs = extract_skeleton(ps_src, "install.psm1")
    _assert_disjoint_invariants(psevs, len(ps_src.splitlines()))
    assert psevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Install-App") and e.kind == "func" and e.start_line == 3 for e in psevs)

    # 3. Lean 4 (.lean)
    lean_src = (
        "import Lean.Meta.Basic\n"
        "open Lean\n\n"
        "namespace Lean.Meta\n\n"
        "/-- Reduces a term in WHNF. -/\n"
        "@[inline]\n"
        "def whnfCore (e : Expr) : MetaM Expr :=\n"
        "  pure e\n\n"
        "theorem whnf_id (e : Expr) : e = e := rfl\n\n"
        "end Lean.Meta\n"
    )
    levs = extract_skeleton(lean_src, "WHNF.lean")
    _assert_disjoint_invariants(levs, len(lean_src.splitlines()))
    assert levs[0].kind == "imports"
    assert any(e.event_id.endswith("::Lean.Meta.whnfCore") and e.kind == "func" and e.start_line == 6 for e in levs)
    assert any(e.event_id.endswith("::Lean.Meta.whnf_id") and e.kind == "func" for e in levs)

    # 4. CMake (.cmake)
    cm_src = (
        "include_guard(GLOBAL)\n"
        "include(CheckCXXSourceCompiles)\n\n"
        "#[[\n  Finds thread library.\n]]\n"
        "if(NOT COMMAND _find_threads_helper)\n"
        "  function(_find_threads_helper out_var)\n"
        "    set(${out_var} TRUE PARENT_SCOPE)\n"
        "  endfunction()\n"
        "endif()\n"
    )
    cmevs = extract_skeleton(cm_src, "FindThreads.cmake")
    _assert_disjoint_invariants(cmevs, len(cm_src.splitlines()))
    assert cmevs[0].kind == "imports"
    assert any(e.event_id.endswith("::_find_threads_helper") and e.kind == "func" for e in cmevs)

    # 5. Wave 19 C regressions: lowercase trailing qualifier macro (`mimalloc_c` mi_attr_noexcept)
    #    & same-line semicolon-separated macro declarations (`wasm3_c` d_m3UnaryOp_f)
    c_w19 = (
        "extern void* _mi_page_malloc_zero(int sz) mi_attr_noexcept {\n"
        "  return 0;\n"
        "}\n"
        "d_m3UnaryOp_f(f32, Abs, fabsf);   d_m3UnaryOp_f(f64, Abs, fabs);\n"
    )
    w19_evs = extract_skeleton(c_w19, "alloc.c")
    _assert_disjoint_invariants(w19_evs, len(c_w19.splitlines()))
    assert w19_evs[0].kind == "func" and w19_evs[0].event_id.endswith("::_mi_page_malloc_zero") and w19_evs[0].end_line == 3


def test_tier14_graphql_typst_vyper_move_cairo_extractors() -> None:
    # 1. GraphQL (.graphql)
    gql_src = (
        '"""\nA user node.\n\nSupports federation.\n"""\n'
        "type User @key(fields: \"id\") {\n"
        "  id: ID!\n"
        "}\n\n"
        "union SearchResult =\n"
        "  | User\n"
        "  | Post\n"
    )
    gevs = extract_skeleton(gql_src, "schema.graphql")
    _assert_disjoint_invariants(gevs, len(gql_src.splitlines()))
    assert any(e.event_id.endswith("::User") and e.kind == "class" and e.start_line == 1 for e in gevs)
    assert any(e.event_id.endswith("::SearchResult") and e.kind == "const" for e in gevs)

    # 2. Typst (.typ)
    typ_src = (
        '#import "vector.typ": add\n\n'
        "#let draw-line(a, b) = {\n"
        "  (a, b)\n"
        "}\n\n"
        "= Canvas API\n"
        "Draws vector paths.\n"
    )
    tevs = extract_skeleton(typ_src, "draw.typ")
    _assert_disjoint_invariants(tevs, len(typ_src.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::draw-line") and e.kind == "func" for e in tevs)
    assert any(e.kind == "heading" for e in tevs)

    # 3. Vyper (.vy)
    vy_src = (
        "# pragma version ^0.4.0\n\n"
        "struct Position:\n"
        "    collateral: uint256\n\n"
        "total_debt: public(uint256)\n\n"
        "@external\n"
        "def borrow(amount: uint256) -> bool:\n"
        "    return True\n"
    )
    vevs = extract_skeleton(vy_src, "controller.vy")
    _assert_disjoint_invariants(vevs, len(vy_src.splitlines()))
    assert vevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Position") and e.kind == "class" for e in vevs)
    assert any(e.event_id.endswith("::borrow") and e.kind == "func" and e.start_line == 8 for e in vevs)

    # 4. Move (.move)
    mv_src = (
        "module sui::coin {\n"
        "    use sui::balance::Balance;\n"
        "    public struct Coin<phantom T> has key {\n"
        "        value: Balance<T>,\n"
        "    }\n"
        "    public fun split<T>(self: &mut Coin<T>, amt: u64): u64 {\n"
        "        amt\n"
        "    }\n"
        "}\n"
    )
    mevs = extract_skeleton(mv_src, "coin.move")
    _assert_disjoint_invariants(mevs, len(mv_src.splitlines()))
    assert any(e.event_id.endswith("::sui.coin.Coin") and e.kind == "class" for e in mevs)
    assert any(e.event_id.endswith("::sui.coin.split") and e.kind == "method" for e in mevs)

    # 5. Cairo (.cairo)
    ca_src = (
        "use core::array::ArrayTrait;\n\n"
        "#[derive(Drop)]\n"
        "pub struct FeltPair { a: felt252, b: felt252 }\n\n"
        "impl PairImpl of PairTrait {\n"
        "    fn sum(self: FeltPair) -> felt252 {\n"
        "        self.a + self.b\n"
        "    }\n"
        "}\n"
    )
    cevs = extract_skeleton(ca_src, "pair.cairo")
    _assert_disjoint_invariants(cevs, len(ca_src.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::FeltPair") and e.kind == "class" and e.start_line == 3 for e in cevs)
    assert any(e.event_id.endswith("::PairImpl.sum") and e.kind == "method" for e in cevs)

    # 6. Wave 20 C regressions: lowercase pre-name attribute macros across newline (`tmux_c` printflike, `varnish_c` v_matchproto_)
    c_w20 = (
        "static void printflike(3, 4)\n"
        "format_log1(void *es, const char *from, const char *fmt, ...)\n"
        "{\n"
        "  return;\n"
        "}\n"
        "static const struct step * v_matchproto_(vbf_state_f)\n"
        "vbf_stp_mkbereq(void *wrk)\n"
        "{\n"
        "  return 0;\n"
        "}\n"
    )
    w20_evs = extract_skeleton(c_w20, "format.c")
    _assert_disjoint_invariants(w20_evs, len(c_w20.splitlines()))
    assert [e.kind for e in w20_evs] == ["func", "func"]
    assert w20_evs[0].event_id.endswith("::format_log1")
    assert w20_evs[1].event_id.endswith("::vbf_stp_mkbereq")


def test_tier15_awk_tcl_make_sfc_pascal_extractors() -> None:
    # 1. AWK (.awk)
    awk_src = (
        "BEGIN { total = 0 }\n\n"
        "function clamp(x, lo, hi) {\n"
        "  return x < lo ? lo : (x > hi ? hi : x)\n"
        "}\n\n"
        "/^ERROR/ { total += clamp($2, 0, 10) }\n"
    )
    aevs = extract_skeleton(awk_src, "parse.awk")
    _assert_disjoint_invariants(aevs, len(awk_src.splitlines()))
    assert any(e.event_id.endswith("::BEGIN") and e.kind == "func" for e in aevs)
    assert any(e.event_id.endswith("::clamp") and e.kind == "func" for e in aevs)

    # 2. Tcl (.tcl)
    tcl_src = (
        "package require Tcl 8.6\n\n"
        "namespace eval ::sta {\n"
        "  proc report_checks { args } {\n"
        "    return $args\n"
        "  }\n"
        "}\n"
    )
    tevs = extract_skeleton(tcl_src, "sta.tcl")
    _assert_disjoint_invariants(tevs, len(tcl_src.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::sta.report_checks") and e.kind == "method" for e in tevs)

    # 3. Makefile (.mk)
    mk_src = (
        "include rules.mk\n\n"
        "CC := gcc\n\n"
        "define BUILD_PKG\n"
        "\t$(CC) -O2 $(1)\n"
        "endef\n\n"
        "all: main.o\n"
        "\t$(CC) -o app main.o\n"
    )
    mevs = extract_skeleton(mk_src, "pkg.mk")
    _assert_disjoint_invariants(mevs, len(mk_src.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::BUILD_PKG") and e.kind == "func" for e in mevs)
    assert any(e.event_id.endswith("::all") and e.kind == "func" for e in mevs)

    # 4. Svelte/Vue SFC (.vue)
    vue_src = (
        "<script lang=\"ts\">\n"
        "import { ref } from 'vue'\n"
        "function increment(n: number): number {\n"
        "  return n + 1\n"
        "}\n"
        "</script>\n"
        "<template>\n"
        "  <button @click=\"increment\">+</button>\n"
        "</template>\n"
        "<style scoped>\n"
        ".btn { color: red; }\n"
        "</style>\n"
    )
    sevs = extract_skeleton(vue_src, "Counter.vue")
    _assert_disjoint_invariants(sevs, len(vue_src.splitlines()))
    assert any(e.event_id.endswith("::increment") and e.kind == "func" and e.start_line == 3 for e in sevs)
    assert any(e.event_id.endswith("::template") and e.kind == "heading" for e in sevs)

    # 5. Object Pascal (.pas)
    pas_src = (
        "unit MeshCore;\n"
        "interface\n"
        "uses SysUtils;\n"
        "type\n"
        "  TMesh = class\n"
        "    procedure Draw;\n"
        "  end;\n"
        "implementation\n"
        "procedure TMesh.Draw;\n"
        "begin\n"
        "  Exit;\n"
        "end;\n"
        "end.\n"
    )
    pevs = extract_skeleton(pas_src, "MeshCore.pas")
    _assert_disjoint_invariants(pevs, len(pas_src.splitlines()))
    assert any(e.event_id.endswith("::TMesh") and e.kind == "class" for e in pevs)
    assert any(e.event_id.endswith("::TMesh.Draw") and e.kind == "method" and e.start_line == 9 for e in pevs)

    # 6. Wave 21 C++ regression: same-line nested `namespace a { namespace b {` (`freecad_cpp` Application.cpp)
    cpp_ns = (
        "namespace boost { namespace program_options {\n"
        "  const unsigned m_default_line_length = 80;\n"
        "} }\n"
    )
    ns_evs = extract_skeleton(cpp_ns, "Application.cpp")
    _assert_disjoint_invariants(ns_evs, len(cpp_ns.splitlines()))
    assert any(e.event_id.endswith("m_default_line_length") and e.start_line == 2 for e in ns_evs)


def test_tier16_css_elm_vala_wat_objcpp_extractors() -> None:
    # 1. CSS/SCSS (.scss)
    scss_src = (
        '@use "variables";\n\n'
        "$primary: #0d6efd;\n\n"
        "@mixin button-variant($bg) {\n"
        "  background: $bg;\n"
        "}\n\n"
        ".btn-primary {\n"
        "  @include button-variant($primary);\n"
        "}\n"
    )
    cevs = extract_skeleton(scss_src, "buttons.scss")
    _assert_disjoint_invariants(cevs, len(scss_src.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::button-variant") and e.kind == "func" for e in cevs)

    # 2. Elm (.elm)
    elm_src = (
        "module List exposing (map)\n"
        "import Basics exposing (..)\n\n"
        "type Maybe a = Just a | Nothing\n\n"
        "{-| Transform every element. -}\n"
        "map : (a -> b) -> List a -> List b\n"
        "map f xs =\n"
        "    xs\n"
    )
    eevs = extract_skeleton(elm_src, "List.elm")
    _assert_disjoint_invariants(eevs, len(elm_src.splitlines()))
    assert eevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Maybe") and e.kind == "class" for e in eevs)
    assert any(e.event_id.endswith("::map") and e.kind == "func" and e.start_line == 6 for e in eevs)

    # 3. Vala (.vala)
    vala_src = (
        "using GLib;\n\n"
        "namespace Vala {\n"
        "  public class Parser {\n"
        "    public void parse(string src) {\n"
        "      return;\n"
        "    }\n"
        "  }\n"
        "}\n"
    )
    vevs = extract_skeleton(vala_src, "parser.vala")
    _assert_disjoint_invariants(vevs, len(vala_src.splitlines()))
    assert vevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vala.Parser.parse") and e.kind == "method" for e in vevs)

    # 4. WAT (.wat)
    wat_src = (
        "(module $calc\n"
        '  (import "env" "log" (func $log (param i32)))\n'
        "  (func $add (param i32 i32) (result i32)\n"
        "    local.get 0\n"
        "    local.get 1\n"
        "    i32.add)\n"
        ")\n"
    )
    wevs = extract_skeleton(wat_src, "calc.wat")
    _assert_disjoint_invariants(wevs, len(wat_src.splitlines()))
    assert any(e.event_id.endswith("::calc.add") and e.kind == "func" for e in wevs)

    # 5. Objective-C++ (.mm)
    mm_src = (
        "#import <Metal/Metal.h>\n\n"
        "@interface MPSStream : NSObject\n"
        "- (void)synchronize;\n"
        "@end\n\n"
        "@implementation MPSStream\n"
        "- (void)synchronize {\n"
        "  return;\n"
        "}\n"
        "@end\n"
        "namespace {\n"
        "static void run_kernel(int n) {\n"
        "  return;\n"
        "}\n"
        "}\n"
    )
    mevs = extract_skeleton(mm_src, "MPSStream.mm")
    _assert_disjoint_invariants(mevs, len(mm_src.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::MPSStream.synchronize") and e.kind == "method" for e in mevs)
    assert any(e.event_id.endswith("run_kernel") and e.kind == "func" for e in mevs)


def test_tier17_rego_cue_fbs_thrift_purescript_extractors() -> None:
    # 1. Rego (.rego)
    rego_src = (
        "package authz.http\n"
        "import rego.v1\n\n"
        "default allow := false\n\n"
        "# Allow admin requests.\n"
        "allow if {\n"
        '  input.role == "admin"\n'
        "}\n"
    )
    revs = extract_skeleton(rego_src, "policy.rego")
    _assert_disjoint_invariants(revs, len(rego_src.splitlines()))
    assert revs[0].kind == "imports"
    assert any(e.event_id.endswith("::default.allow") and e.kind == "const" for e in revs)
    assert any(e.event_id.endswith("::allow") and e.kind == "func" and e.start_line == 6 for e in revs)

    # 2. CUE (.cue)
    cue_src = (
        "package schema\n\n"
        'import "strings"\n\n'
        "// Service definition.\n"
        "#Service: {\n"
        "  name: string\n"
        "  port: int | *8080\n"
        "}\n\n"
        "api: #Service & {\n"
        '  name: strings.ToLower("API")\n'
        "}\n"
    )
    cevs = extract_skeleton(cue_src, "service.cue")
    _assert_disjoint_invariants(cevs, len(cue_src.splitlines()))
    assert cevs[0].kind == "imports"
    assert any("Service" in e.event_id and e.kind == "class" for e in cevs)
    assert any(e.event_id.endswith("::api") for e in cevs)

    # 3. FlatBuffers (.fbs)
    fbs_src = (
        'include "common.fbs";\n'
        "namespace Game.Schema;\n\n"
        "enum Color : byte { Red = 0, Green = 1 }\n\n"
        "table Monster {\n"
        "  hp: short = 100;\n"
        "  name: string;\n"
        "}\n"
        "root_type Monster;\n"
    )
    fevs = extract_skeleton(fbs_src, "monster.fbs")
    _assert_disjoint_invariants(fevs, len(fbs_src.splitlines()))
    assert fevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Color") and e.kind == "class" for e in fevs)
    assert any(e.event_id.endswith("::Monster") and e.kind == "class" for e in fevs)

    # 4. Thrift IDL (.thrift)
    th_src = (
        "namespace cpp demo\n"
        'include "shared.thrift"\n\n'
        "struct Item {\n"
        "  1: required i64 id,\n"
        "  2: optional string name,\n"
        "}\n\n"
        "service Catalog {\n"
        "  Item getItem(1: i64 id),\n"
        "}\n"
    )
    tevs = extract_skeleton(th_src, "catalog.thrift")
    _assert_disjoint_invariants(tevs, len(th_src.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Item") and e.kind == "class" for e in tevs)
    assert any(e.event_id.endswith("::Catalog.getItem") and e.kind == "method" for e in tevs)

    # 5. PureScript (.purs)
    purs_src = (
        "module Data.Maybe where\n"
        "import Prelude\n\n"
        "data Maybe a = Nothing | Just a\n\n"
        "-- | Unwrap with default.\n"
        "fromMaybe :: forall a. a -> Maybe a -> a\n"
        "fromMaybe d Nothing = d\n"
        "fromMaybe _ (Just x) = x\n"
    )
    pevs = extract_skeleton(purs_src, "Maybe.purs")
    _assert_disjoint_invariants(pevs, len(purs_src.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Maybe") and e.kind == "class" for e in pevs)
    assert any(e.event_id.endswith("::fromMaybe") and e.kind == "func" and e.start_line == 6 for e in pevs)

    # 6. Wave 23 real-OSS regressions:
    # (a) Rust `macro_rules!`, `extern "SQL" { fn ...; }`, and `pub trait Foo: Bar + Sized { fn ... }`
    rs_reg = (
        "#[macro_export]\n"
        "macro_rules! select_internal {\n"
        "  ($x:expr) => { $x };\n"
        "}\n\n"
        'extern "SQL" {\n'
        "  fn abbrev(addr: Text) -> Text;\n"
        "}\n\n"
        "pub trait PgExpr: Expr + Sized {\n"
        "  fn is_distinct(self) -> bool { true }\n"
        "}\n"
    )
    rs_evs = extract_skeleton(rs_reg, "diesel_crossbeam.rs")
    _assert_disjoint_invariants(rs_evs, len(rs_reg.splitlines()))
    assert any(e.event_id.endswith("::select_internal") and e.kind == "func" and e.start_line == 1 for e in rs_evs)
    assert any(e.event_id.endswith("::extern_SQL.abbrev") and e.kind == "method" for e in rs_evs)
    assert any(e.event_id.endswith("::PgExpr.is_distinct") and e.kind == "method" for e in rs_evs)

    # (b) TypeScript multi-line arrow function classified as `func` (not `const`)
    ts_reg = (
        "export const composeHandler = ({\n"
        "  app,\n"
        "  hooks,\n"
        "}: { app: any; hooks: any }) => {\n"
        "  return app;\n"
        "}\n"
    )
    ts_evs = extract_skeleton(ts_reg, "compose.ts")
    _assert_disjoint_invariants(ts_evs, len(ts_reg.splitlines()))
    assert len(ts_evs) == 1 and ts_evs[0].kind == "func" and ts_evs[0].event_id.endswith("::composeHandler")


def test_tier18_llvm_capnp_tla_starlark_jsonnet_extractors() -> None:
    # 1. LLVM IR (.ll)
    ll_src = (
        '; ModuleID = "demo.c"\n'
        'source_filename = "demo.c"\n'
        'target triple = "x86_64-unknown-linux-gnu"\n\n'
        "%struct.Node = type { i32, ptr }\n\n"
        "@global_cnt = global i64 0, align 8\n\n"
        "; Add two integers.\n"
        "define dso_local i32 @add_fast(i32 %a, i32 %b) {\n"
        "entry:\n"
        "  %sum = add nsw i32 %a, %b\n"
        "  ret i32 %sum\n"
        "}\n"
    )
    levs = extract_skeleton(ll_src, "demo.ll")
    _assert_disjoint_invariants(levs, len(ll_src.splitlines()))
    assert levs[0].kind == "imports"
    assert any(e.event_id.endswith("::add_fast") and e.kind == "func" and e.start_line == 9 for e in levs)

    # 2. Cap'n Proto (.capnp)
    capnp_src = (
        "@0xdbb9ad1f14bf0b36;\n"
        'using Cxx = import "/capnp/c++.capnp";\n\n'
        "struct Binding {\n"
        "  name @0 :Text;\n"
        "}\n\n"
        "interface Dispatcher {\n"
        "  fetch @0 (req :Binding) -> (status :UInt16);\n"
        "}\n"
    )
    cevs = extract_skeleton(capnp_src, "worker.capnp")
    _assert_disjoint_invariants(cevs, len(capnp_src.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Dispatcher.fetch") and e.kind == "method" for e in cevs)

    # 3. TLA+ (.tla)
    tla_src = (
        "---- MODULE Raft ----\n"
        "EXTENDS Naturals, FiniteSets\n\n"
        "CONSTANTS Server\n"
        "VARIABLES currentTerm\n\n"
        "\\* Initial predicate.\n"
        "Init ==\n"
        "    currentTerm = 1\n\n"
        "THEOREM ElectionSafety ==\n"
        "    Init => TRUE\n"
        "====\n"
    )
    tevs = extract_skeleton(tla_src, "raft.tla")
    _assert_disjoint_invariants(tevs, len(tla_src.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Init") and e.kind == "func" and e.start_line == 7 for e in tevs)
    assert any(e.event_id.endswith("::ElectionSafety") and e.kind == "func" for e in tevs)

    # 4. Starlark (.bzl)
    star_src = (
        'load("@rules_cc//cc:defs.bzl", "CcInfo")\n\n'
        "def _rust_binary_impl(ctx):\n"
        "    return [DefaultInfo()]\n\n"
        "rust_binary = rule(implementation = _rust_binary_impl)\n"
    )
    sevs = extract_skeleton(star_src, "rust.bzl")
    _assert_disjoint_invariants(sevs, len(star_src.splitlines()))
    assert sevs[0].kind == "imports"
    assert any(e.event_id.endswith("::_rust_binary_impl") and e.kind == "func" for e in sevs)
    assert any(e.event_id.endswith("::rust_binary") and e.kind == "class" for e in sevs)

    # 5. Jsonnet (.libsonnet)
    jn_src = (
        "local k = import 'ksonnet/k.libsonnet';\n\n"
        "{\n"
        "  panel(title):: {\n"
        "    title: title,\n"
        "  },\n"
        "}\n"
    )
    jevs = extract_skeleton(jn_src, "dash.libsonnet")
    _assert_disjoint_invariants(jevs, len(jn_src.splitlines()))
    assert jevs[0].kind == "imports"
    assert any(e.event_id.endswith("::panel") and e.kind == "func" for e in jevs)

    # 6. Wave 24 real-OSS regressions:
    # (a) TypeScript `const enum` must end at `}` instead of swallowing rest of file (`monaco_ts` textModel.ts)
    ts_ce = (
        "const enum StringOffsetValidationType {\n  Relaxed = 0,\n  Strict = 1\n}\n"
        "export class TextModel {\n  getValue() { return ''; }\n}\n"
    )
    tce = extract_skeleton(ts_ce, "textModel.ts")
    _assert_disjoint_invariants(tce, len(ts_ce.splitlines()))
    assert any(e.event_id.endswith("::StringOffsetValidationType") and e.end_line == 4 for e in tce)
    assert any(e.event_id.endswith("::TextModel") and e.kind == "class" for e in tce)

    # (b) TLA+ 1-space indented module (`tlaplus_examples_tla` LevelSpec.tla)
    tla_ind = " ---- MODULE LevelSpec ----\n EXTENDS Naturals\n Init == TRUE\n ====\n"
    tie = extract_skeleton(tla_ind, "LevelSpec.tla")
    _assert_disjoint_invariants(tie, len(tla_ind.splitlines()))
    assert any(e.event_id.endswith("::Init") and e.kind == "func" for e in tie)

    # (c) Comment-only Python module emits `doc` event (`beartype_py` __init__.py)
    py_cmt = "# Design notes only\n# Line 2\n"
    pce = extract_skeleton(py_cmt, "__init__.py")
    _assert_disjoint_invariants(pce, len(py_cmt.splitlines()))
    assert len(pce) == 1 and pce[0].kind == "doc" and pce[0].event_id.endswith("::__comments__")


def test_tier19_idris_agda_dhall_haxe_asm_extractors() -> None:
    # 1. Idris 2 (.idr)
    idr_src = (
        "module Core.TT\n"
        "import Data.Vect\n\n"
        "public export\n"
        "data Term : List Name -> Type where\n"
        "  Local : Nat -> Term vars\n\n"
        "||| Evaluate a term.\n"
        "export\n"
        "eval : Term vars -> Nat\n"
        "eval (Local k) = k\n"
    )
    ievs = extract_skeleton(idr_src, "TT.idr")
    _assert_disjoint_invariants(ievs, len(idr_src.splitlines()))
    assert ievs[0].kind == "imports"
    assert any(e.event_id.endswith("::Term") and e.kind == "class" and e.start_line == 4 for e in ievs)
    assert any(e.event_id.endswith("::eval") and e.kind == "func" and e.start_line == 8 for e in ievs)

    # 2. Agda (.agda)
    agda_src = (
        "{-# OPTIONS --cubical --safe #-}\n"
        "module Cubical.Core.Prelude where\n"
        "open import Agda.Primitive\n\n"
        "data Path {A : Set} (x : A) : A -> Set where\n"
        "  refl : Path x x\n\n"
        "sym : forall {A : Set} -> A -> A\n"
        "sym x = x\n"
    )
    aevs = extract_skeleton(agda_src, "Prelude.agda")
    _assert_disjoint_invariants(aevs, len(agda_src.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Path") and e.kind == "class" for e in aevs)
    assert any(e.event_id.endswith("::sym") and e.kind == "func" for e in aevs)

    # 3. Dhall (.dhall)
    dhall_src = (
        "let Map = ./Map/Type.dhall\n\n"
        "let add = \\(x : Natural) -> x + 1\n\n"
        "in {\n"
        "  Map = Map,\n"
        "  add = add,\n"
        "}\n"
    )
    devs = extract_skeleton(dhall_src, "package.dhall")
    _assert_disjoint_invariants(devs, len(dhall_src.splitlines()))
    assert devs[0].kind == "imports"
    assert any(e.event_id.endswith("::add") and e.kind == "func" for e in devs)

    # 4. Haxe (.hx)
    hx_src = (
        "package h3d.pass;\n"
        "import h3d.Engine;\n\n"
        "class Default extends Base {\n"
        "  public var depth : Bool;\n"
        "  public function draw(ctx : RenderContext) : Void {\n"
        "    return;\n"
        "  }\n"
        "}\n"
    )
    hevs = extract_skeleton(hx_src, "Default.hx")
    _assert_disjoint_invariants(hevs, len(hx_src.splitlines()))
    assert hevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Default.draw") and e.kind == "method" for e in hevs)

    # 5. Assembly (.asm / .s)
    asm_src = (
        '; AVX2 MC kernel\n'
        '%include "x86inc.asm"\n'
        "SECTION_RODATA 32\n\n"
        "%macro MC_FILTER 2\n"
        "    pmaddubsw %1, %2\n"
        "%endmacro\n\n"
        "INIT_YMM avx2\n"
        "cglobal put_8tap_regular, 4, 7, 8, dst, ds, src, ss\n"
        "    ret\n"
    )
    sevs = extract_skeleton(asm_src, "mc_avx2.asm")
    _assert_disjoint_invariants(sevs, len(asm_src.splitlines()))
    assert sevs[0].kind == "imports"
    assert any(e.event_id.endswith("::MC_FILTER") and e.kind == "func" for e in sevs)
    assert any(e.event_id.endswith("::put_8tap_regular") and e.kind == "func" for e in sevs)

    # 6. Wave 25 real-OSS regressions:
    # (a) Kotlin class with multi-line annotated primary constructor (`xtdb_clj` OpenTx.kt)
    kt_reg = (
        "class OpenTx\n"
        "@InternalApi\n"
        "@JvmOverloads constructor(\n"
        "  val x: Int,\n"
        ") : AutoCloseable {\n"
        "  override fun close() {}\n"
        "}\n"
    )
    kevs = extract_skeleton(kt_reg, "OpenTx.kt")
    _assert_disjoint_invariants(kevs, len(kt_reg.splitlines()))
    assert any(e.event_id.endswith("::OpenTx.close") and e.kind == "method" for e in kevs)

    # (b) Haxe inline `@:noCompletion` metadata before method (`openfl_hx` Stage.hx)
    hx_meta = (
        "class Stage {\n"
        "  @:noCompletion private function __onKey(code:Int):Void {\n"
        "    var x = code;\n"
        "  }\n"
        "}\n"
    )
    hmevs = extract_skeleton(hx_meta, "Stage.hx")
    _assert_disjoint_invariants(hmevs, len(hx_meta.splitlines()))
    assert any(e.event_id.endswith("::Stage.__onKey") and e.kind == "method" for e in hmevs)


def test_tier20_dafny_koka_bicep_dockerfile_meson_extractors() -> None:
    # 1. Dafny (.dfy)
    dfy = (
        'include "std.dfy"\n'
        "module Crypto {\n"
        "  datatype Result = Ok(val: int) | Err\n\n"
        "  lemma Safety(x: int)\n"
        "    requires x >= 0\n"
        "  {\n"
        "  }\n"
        "}\n"
    )
    devs = extract_skeleton(dfy, "crypto.dfy")
    _assert_disjoint_invariants(devs, len(dfy.splitlines()))
    assert devs[0].kind == "imports"
    assert any(e.event_id.endswith("::Crypto.Result") and e.kind == "class" for e in devs)
    assert any(e.event_id.endswith("::Crypto.Safety") and e.kind == "func" for e in devs)

    # 2. Koka (.kk)
    kk = (
        "module std/core/list\n"
        "import std/core/types\n\n"
        "pub effect yield<a>\n"
        "  ctl yield(x : a) : ()\n\n"
        "pub fun map(xs : list<a>, f : a -> e b) : e list<b>\n"
        "  Nil\n"
    )
    kevs = extract_skeleton(kk, "list.kk")
    _assert_disjoint_invariants(kevs, len(kk.splitlines()))
    assert kevs[0].kind == "imports"
    assert any(e.event_id.endswith("::yield") and e.kind == "class" for e in kevs)
    assert any(e.event_id.endswith("::map") and e.kind == "func" for e in kevs)

    # 3. Bicep (.bicep)
    bicep = (
        "targetScope = 'resourceGroup'\n\n"
        "@description('Region')\n"
        "param location string = 'westus'\n\n"
        "resource stg 'Microsoft.Storage/storageAccounts@2023-01-01' = {\n"
        "  name: 'demo'\n"
        "}\n"
    )
    bevs = extract_skeleton(bicep, "main.bicep")
    _assert_disjoint_invariants(bevs, len(bicep.splitlines()))
    assert bevs[0].kind == "imports"
    assert any(e.event_id.endswith("::resource.stg") and e.kind == "class" for e in bevs)

    # 4. Dockerfile (Dockerfile)
    df = (
        "FROM rust:1.82 AS builder\n"
        "RUN cargo build \\\n"
        "    --release\n\n"
        "FROM gcr.io/distroless/cc AS runtime\n"
        'ENTRYPOINT ["/app/bin"]\n'
    )
    dfevs = extract_skeleton(df, "Dockerfile")
    _assert_disjoint_invariants(dfevs, len(df.splitlines()))
    assert any(e.event_id.endswith("::stage.builder") and e.kind == "class" for e in dfevs)
    assert any(e.event_id.endswith("::runtime.entrypoint") and e.kind == "func" for e in dfevs)

    # 5. Meson (meson.build)
    meson = (
        "project('pipewire', 'c')\n\n"
        "libpw = shared_library('pipewire',\n"
        "  sources : ['src/core.c'],\n"
        ")\n"
    )
    mevs = extract_skeleton(meson, "meson.build")
    _assert_disjoint_invariants(mevs, len(meson.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::libpw") and e.kind == "class" for e in mevs)

    # 6. Wave 26 real-OSS regressions:
    # (a) GNU C form-feed `^L` (`\f`) must stay aligned with `splitlines()` (`emacs_c`/`grub_c`)
    gnu_c = "#include <stdio.h>\n\f\nint Vcoding_system;\nvoid init_coding(void) {\n  Vcoding_system = 1;\n}\n"
    gce = extract_skeleton(gnu_c, "coding.c")
    _assert_disjoint_invariants(gce, len(gnu_c.splitlines()))
    assert any(e.event_id.endswith("::Vcoding_system") and "Vcoding_system" in e.signature for e in gce)

    # (b) Elixir Nx/Axon `defn`/`defnp` functions (`axon_ex` layers.ex)
    ex_nx = "defmodule Axon.Layers do\n  defnp dense_impl(x, w) do\n    x\n  end\n  defn dense(x, w) do\n    dense_impl(x, w)\n  end\nend\n"
    exevs = extract_skeleton(ex_nx, "layers.ex")
    _assert_disjoint_invariants(exevs, len(ex_nx.splitlines()))
    assert any(e.event_id.endswith("::Axon.Layers.dense_impl") for e in exevs)
    assert any(e.event_id.endswith("::Axon.Layers.dense") for e in exevs)

    # (c) Dockerfile `#` comment inside backslash-continued RUN (`postgres_dockerfile`)
    df_cmt = "FROM debian:slim\nRUN set -eux; \\\n# comment inside RUN\n  echo ok\n"
    dfce = extract_skeleton(df_cmt, "Dockerfile")
    _assert_disjoint_invariants(dfce, len(df_cmt.splitlines()))
    assert any(e.kind == "func" and e.start_line == 2 and e.end_line == 4 for e in dfce)

    # (d) Dafny `{:attr}` before method name + `predicate method` + semicolon-free `type` (`aws_crypto_dfy`)
    dfy_reg = (
        "module KMS {\n"
        "  type AccountId = string\n"
        "  predicate method Valid(x: int) { x > 0 }\n"
        "  method {:vcs_split_on_every_assert} Encrypt(x: int)\n"
        "  {\n"
        "  }\n"
        "}\n"
    )
    dr = extract_skeleton(dfy_reg, "keyring.dfy")
    _assert_disjoint_invariants(dr, len(dfy_reg.splitlines()))
    assert any(e.event_id.endswith("::KMS.AccountId") and e.end_line == 2 for e in dr)
    assert any(e.event_id.endswith("::KMS.Valid") and e.kind == "func" for e in dr)
    assert any(e.event_id.endswith("::KMS.Encrypt") and e.kind == "func" for e in dr)


def test_tier21_antlr_scad_just_mlir_tablegen_extractors() -> None:
    # 1. ANTLR4 Grammar (.g4)
    g4 = (
        "grammar Calc;\n\n"
        "// Addition expression\n"
        "expr\n"
        "  : expr '+' term\n"
        "  | term\n"
        "  ;\n\n"
        "INT : [0-9]+ ;\n"
    )
    gevs = extract_skeleton(g4, "Calc.g4")
    _assert_disjoint_invariants(gevs, len(g4.splitlines()))
    assert gevs[0].kind == "imports"
    assert any(e.event_id.endswith("::expr") and e.kind == "func" for e in gevs)
    assert any(e.event_id.endswith("::INT") and e.kind == "const" for e in gevs)

    # 2. OpenSCAD (.scad)
    scad = (
        "include <std.scad>\n"
        "$fn = 64;\n\n"
        "function radius(d) = d / 2;\n\n"
        "module wheel(d=10) {\n"
        "  cylinder(h=4, r=radius(d));\n"
        "}\n"
    )
    sevs = extract_skeleton(scad, "wheel.scad")
    _assert_disjoint_invariants(sevs, len(scad.splitlines()))
    assert sevs[0].kind == "imports"
    assert any(e.event_id.endswith("::radius") and e.kind == "func" for e in sevs)
    assert any(e.event_id.endswith("::wheel") and e.kind == "func" for e in sevs)

    # 3. Justfile (justfile / .just)
    jf = (
        "set shell := ['bash', '-cu']\n"
        "cc := 'clang'\n\n"
        "# Run unit tests\n"
        "@test target='all':\n"
        "  pytest -q {{target}}\n"
    )
    jevs = extract_skeleton(jf, "justfile")
    _assert_disjoint_invariants(jevs, len(jf.splitlines()))
    assert any(e.event_id.endswith("::test") and e.kind == "func" for e in jevs)

    # 4. MLIR (.mlir)
    mlir = (
        "module @stablehlo_demo {\n"
        "  func.func @add(%a: tensor<4xf32>, %b: tensor<4xf32>) -> tensor<4xf32> {\n"
        "    %0 = stablehlo.add %a, %b : tensor<4xf32>\n"
        "    return %0 : tensor<4xf32>\n"
        "  }\n"
        "}\n"
    )
    mevs = extract_skeleton(mlir, "demo.mlir")
    _assert_disjoint_invariants(mevs, len(mlir.splitlines()))
    assert any("add" in e.event_id and e.kind == "func" for e in mevs)

    # 5. LLVM TableGen (.td)
    td = (
        'include "mlir/IR/OpBase.td"\n\n'
        "class MyOp<string mnemonic> : Op<MyDialect, mnemonic> {\n"
        "  let summary = mnemonic;\n"
        "}\n\n"
        'def AddOp : MyOp<"add"> {\n'
        "  let description = [{ Add two tensors }];\n"
        "}\n"
    )
    tevs = extract_skeleton(td, "Ops.td")
    _assert_disjoint_invariants(tevs, len(td.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::MyOp") and e.kind == "class" for e in tevs)
    assert any(e.event_id.endswith("::AddOp") and e.kind == "class" for e in tevs)

    # 6. Wave 27 real-OSS regressions:
    # (a) ANTLR4 char class `[']` must not swallow to EOF (`antlr_grammars_g4` PythonLexer.g4)
    g4_reg = "lexer grammar Py;\nSQ_END : ['] -> type(END);\nNAME : [a-z]+ ;\n"
    g4e = extract_skeleton(g4_reg, "Py.g4")
    _assert_disjoint_invariants(g4e, len(g4_reg.splitlines()))
    assert any(e.event_id.endswith("::SQ_END") and e.end_line == 2 for e in g4e)
    assert any(e.event_id.endswith("::NAME") and e.start_line == 3 for e in g4e)

    # (b) MLIR inline `{attr = true}` on `func.func` signature + `firrtl.circuit` (`stablehlo_mlir`/`circt_mlir`)
    mlir_reg = (
        'firrtl.circuit "Top" {\n'
        "  firrtl.module @Top(in %a: !firrtl.uint<1>) attributes {conv = #a} {\n"
        "    %0 = firrtl.wire : !firrtl.uint<1>\n"
        "  }\n"
        "}\n"
        "func.func @fold(%x: !tok {jax.tok = true}) -> !tok {\n"
        "  return %x : !tok\n"
        "}\n"
    )
    mre = extract_skeleton(mlir_reg, "reg.mlir")
    _assert_disjoint_invariants(mre, len(mlir_reg.splitlines()))
    assert any(e.event_id.endswith("::Top.Top") and e.end_line == 4 for e in mre)
    assert any(e.event_id.endswith("::fold") and e.start_line == 6 and e.end_line == 8 for e in mre)

    # (c) OCaml `begin ... end` inside `module ... = struct ... end` must not prematurely close module (`frama_c_ml`)
    ml_reg = (
        "module Make = struct\n"
        "  let f x =\n"
        "    begin\n"
        "      x + 1\n"
        "    end\n"
        "  let g y = y * 2\n"
        "end\n"
    )
    mle = extract_skeleton(ml_reg, "logic.ml")
    _assert_disjoint_invariants(mle, len(ml_reg.splitlines()))
    assert any(e.event_id.endswith("::Make.f") for e in mle)
    assert any(e.event_id.endswith("::Make.g") and e.start_line == 6 for e in mle)

    # (d) Rust top-level declarative macro invocation block (`wasmi_rs` exec.rs)
    rs_mac = "handler_binary! {\n  fn i32_eq(a: i32) -> i32 { a }\n}\nfn helper() {}\n"
    rse = extract_skeleton(rs_mac, "exec.rs")
    _assert_disjoint_invariants(rse, len(rs_mac.splitlines()))
    assert any(e.event_id.endswith("::handler_binary!") and e.end_line == 3 for e in rse)
    assert any(e.event_id.endswith("::helper") and e.start_line == 4 for e in rse)


def test_tier22_yacc_raku_cobol_smalltalk_forth_extractors() -> None:
    # 1. Bison/Yacc (.y)
    yacc = (
        "%{\n#include <stdio.h>\n%}\n"
        "%token NUM\n"
        "%%\n"
        "expr\n"
        "  : expr '+' NUM\n"
        "  | NUM\n"
        "  ;\n"
        "%%\n"
        "int yyerror(const char *s) {\n  return 0;\n}\n"
    )
    yevs = extract_skeleton(yacc, "gram.y")
    _assert_disjoint_invariants(yevs, len(yacc.splitlines()))
    assert yevs[0].kind == "imports"
    assert any(e.event_id.endswith("::expr") and e.kind == "func" for e in yevs)
    assert any(e.event_id.endswith("::yyerror") and e.kind == "func" for e in yevs)

    # 2. Raku (.rakumod)
    raku = (
        "use v6.d;\n\n"
        "class Counter {\n"
        "  method inc($n) {\n"
        "    return $n + 1;\n"
        "  }\n"
        "}\n"
    )
    revs = extract_skeleton(raku, "Counter.rakumod")
    _assert_disjoint_invariants(revs, len(raku.splitlines()))
    assert revs[0].kind == "imports"
    assert any(e.event_id.endswith("::Counter.inc") and e.kind == "method" for e in revs)

    # 3. COBOL (.cob)
    cob = (
        "       IDENTIFICATION DIVISION.\n"
        "       PROGRAM-ID. PAYROLL.\n"
        "       DATA DIVISION.\n"
        "       WORKING-STORAGE SECTION.\n"
        "       01 WS-TOTAL PIC 9(5).\n"
        "       PROCEDURE DIVISION.\n"
        "       MAIN-PARA.\n"
        "           STOP RUN.\n"
    )
    cevs = extract_skeleton(cob, "payroll.cob")
    _assert_disjoint_invariants(cevs, len(cob.splitlines()))
    assert any("PROCEDURE_DIVISION" in e.event_id for e in cevs)
    assert any(e.event_id.endswith("::MAIN-PARA") and e.kind == "func" for e in cevs)

    # 4. Smalltalk (.st — Pharo Tonel)
    st = (
        "Class {\n"
        "  #name : #Point2D,\n"
        "  #superclass : #Object\n"
        "}\n\n"
        "Point2D >> norm [\n"
        "  ^ (x * x + y * y) sqrt\n"
        "]\n"
    )
    sevs = extract_skeleton(st, "Point2D.class.st")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert any(e.event_id.endswith("::Point2D") and e.kind == "class" for e in sevs)
    assert any(e.event_id.endswith("::Point2D.norm") and e.kind == "method" for e in sevs)

    # 5. Forth (.fth)
    fth = (
        "require lib.fth\n"
        "variable acc\n"
        ": square ( n -- n2 )\n"
        "  dup * ;\n"
    )
    fevs = extract_skeleton(fth, "math.fth")
    _assert_disjoint_invariants(fevs, len(fth.splitlines()))
    assert fevs[0].kind == "imports"
    assert any(e.event_id.endswith("::acc") and e.kind == "const" for e in fevs)
    assert any(e.event_id.endswith("::square") and e.kind == "func" for e in fevs)

    # 6. Wave 28 real-OSS regressions:
    # (a) Swift 5.9+ `@freestanding(expression) public macro expect(...)` (`swift_testing`)
    sw_mac = (
        "/// Check condition.\n"
        "@freestanding(expression) public macro expect(\n"
        "  _ condition: Bool\n"
        ') = #externalMacro(module: "TestingMacros", type: "ExpectMacro")\n'
    )
    swe = extract_skeleton(sw_mac, "Expectation+Macro.swift")
    _assert_disjoint_invariants(swe, len(sw_mac.splitlines()))
    assert any(e.event_id.endswith("::expect") and e.kind == "func" for e in swe)

    # (b) Java `static { ... }` initializer block (`undertow_java` ALPNBannedCiphers.java)
    jv_st = "class Ciphers {\n  static {\n    int x = 1;\n  }\n}\n"
    jve = extract_skeleton(jv_st, "ALPNBannedCiphers.java")
    _assert_disjoint_invariants(jve, len(jv_st.splitlines()))
    assert any(e.event_id.endswith("::Ciphers.static_init") and e.end_line == 4 for e in jve)

    # (c) CommonJS `module.exports = class Core { ... }` (`hypercore_rs` lib/core.js)
    cjs = "module.exports = class Core {\n  constructor() {}\n}\n"
    cje = extract_skeleton(cjs, "core.js")
    _assert_disjoint_invariants(cje, len(cjs.splitlines()))
    assert any(e.event_id.endswith("::Core") and e.kind == "class" for e in cje)

    # (d) Forth stack-prefixed `0 value foo` (`cforth_fth` ofwcore.fth)
    fth_val = "0 value stand-init-debug?\n: check stand-init-debug? ;\n"
    fve = extract_skeleton(fth_val, "ofwcore.fth")
    _assert_disjoint_invariants(fve, len(fth_val.splitlines()))
    assert any(e.event_id.endswith("::stand-init-debug") and e.kind == "const" for e in fve)


def test_tier23_wit_hlsl_webidl_pony_prolog_isabelle_100_languages() -> None:
    # 1. WIT (.wit) with WASI 0.2 `@since(...)` feature gate + doc comments
    wit = (
        "package wasi:http@0.2.0;\n\n"
        "/// HTTP interface\n"
        "@since(version = 0.2.0)\n"
        "interface types {\n"
        "  /// Incoming request resource\n"
        "  @since(version = 0.2.0)\n"
        "  resource incoming-request {\n"
        "    method: func() -> string;\n"
        "  }\n"
        "}\n"
    )
    wevs = extract_skeleton(wit, "types.wit")
    _assert_disjoint_invariants(wevs, len(wit.splitlines()))
    assert wevs[0].kind == "imports"
    assert any(e.event_id.endswith("::types") and e.start_line == 3 for e in wevs)
    assert any(e.event_id.endswith("::types.incoming-request.method") and e.kind == "method" for e in wevs)

    # 2. HLSL (.hlsl)
    hlsl = (
        '#include "common.hlsli"\n'
        "cbuffer FrameCB { float4x4 viewProj; };\n"
        "RWTexture2D<float4> outTex : register(u0);\n"
        "[numthreads(8, 8, 1)]\n"
        "void CSMain(uint3 id : SV_DispatchThreadID) {\n"
        "  outTex[id.xy] = float4(1, 0, 0, 1);\n"
        "}\n"
    )
    hevs = extract_skeleton(hlsl, "ray.hlsl")
    _assert_disjoint_invariants(hevs, len(hlsl.splitlines()))
    assert hevs[0].kind == "imports"
    assert any(e.event_id.endswith("::FrameCB") and e.kind == "class" for e in hevs)
    assert any(e.event_id.endswith("::CSMain") and e.kind == "func" for e in hevs)

    # 3. WebIDL (.webidl)
    widl = (
        "[Exposed=(Window,Worker)]\n"
        "interface GPUDevice {\n"
        "  readonly attribute DOMString label;\n"
        "};\n"
        "GPUDevice includes EventTarget;\n"
    )
    idevs = extract_skeleton(widl, "WebGPU.webidl")
    _assert_disjoint_invariants(idevs, len(widl.splitlines()))
    assert any(e.event_id.endswith("::GPUDevice") and e.kind == "class" for e in idevs)

    # 4. Pony (.pony)
    pony = (
        'use "net"\n\n'
        "actor EchoServer\n"
        "  let _env: Env\n"
        "  new create(env: Env) =>\n"
        "    _env = env\n"
        "  be send(msg: String) =>\n"
        "    _env.out.print(msg)\n"
    )
    pevs = extract_skeleton(pony, "echo.pony")
    _assert_disjoint_invariants(pevs, len(pony.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::EchoServer.send") and e.kind == "method" for e in pevs)

    # 5. Prolog (.pro)
    pro = (
        ":- module(graph, [path/2]).\n\n"
        "% Transitive closure\n"
        "path(X, Y) :- edge(X, Y).\n"
        "path(X, Z) :- edge(X, Y), path(Y, Z).\n"
    )
    prevs = extract_skeleton(pro, "graph.pro")
    _assert_disjoint_invariants(prevs, len(pro.splitlines()))
    assert prevs[0].kind == "imports"
    assert any(e.event_id.endswith("::path") and e.kind == "func" for e in prevs)

    # 6. Isabelle/HOL (.thy)
    thy = (
        "theory ArchVSpace_AI\n"
        "imports Main\n"
        "begin\n\n"
        "datatype cap = NullCap | PageCap nat\n\n"
        "lemma valid_vspace_inv:\n"
        "  shows \"True\"\n"
        "  by simp\n"
        "end\n"
    )
    tevs = extract_skeleton(thy, "ArchVSpace_AI.thy")
    _assert_disjoint_invariants(tevs, len(thy.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::cap") and e.kind == "class" for e in tevs)
    assert any(e.event_id.endswith("::valid_vspace_inv") and e.kind == "func" for e in tevs)


def test_tier24_gdscript_qml_rescript_fstar_p4_extractors() -> None:
    # 1. GDScript (.gd)
    gd = (
        "extends Node3D\n"
        "class_name IKNode\n"
        "signal solved\n"
        "class Joint:\n"
        "  func solve():\n"
        "    pass\n"
        "func _process(dt):\n"
        "  pass\n"
    )
    gevs = extract_skeleton(gd, "ik.gd")
    _assert_disjoint_invariants(gevs, len(gd.splitlines()))
    assert gevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Joint.solve") and e.kind == "method" for e in gevs)
    assert any(e.event_id.endswith("::_process") and e.kind == "func" for e in gevs)

    # 2. QML (.qml)
    qml = (
        "import QtQuick 2.15\n"
        "Item {\n"
        "  id: root\n"
        "  property int count: 0\n"
        "  function inc() {\n"
        "    count += 1\n"
        "  }\n"
        "}\n"
    )
    qevs = extract_skeleton(qml, "Main.qml")
    _assert_disjoint_invariants(qevs, len(qml.splitlines()))
    assert qevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Item_root.inc") and e.kind == "method" for e in qevs)

    # 3. ReScript (.res)
    res = (
        "open Belt\n"
        "module Math = {\n"
        "  type vec = {x: float, y: float}\n"
        "  let norm = (v) => v.x +. v.y\n"
        "}\n"
    )
    revs = extract_skeleton(res, "Math.res")
    _assert_disjoint_invariants(revs, len(res.splitlines()))
    assert revs[0].kind == "imports"
    assert any(e.event_id.endswith("::Math.norm") and e.kind == "method" for e in revs)

    # 4. F* (.fst)
    fst = (
        "module Hacl.SHA3\n"
        "open FStar.HyperStack\n"
        "type state = int\n"
        "val absorb: state -> state\n"
        "let absorb s = s\n"
    )
    fevs = extract_skeleton(fst, "Hacl.SHA3.fst")
    _assert_disjoint_invariants(fevs, len(fst.splitlines()))
    assert fevs[0].kind == "imports"
    assert any(e.event_id.endswith("::state") and e.kind == "class" for e in fevs)
    assert any(e.event_id.endswith("::absorb") and e.kind == "func" for e in fevs)

    # 5. P4 (.p4)
    p4 = (
        "#include <core.p4>\n"
        "header eth_t { bit<48> dst; }\n"
        "control Ingress(inout eth_t h) {\n"
        "  action drop() { mark_to_drop(); }\n"
        "  apply { drop(); }\n"
        "}\n"
    )
    pevs = extract_skeleton(p4, "switch.p4")
    _assert_disjoint_invariants(pevs, len(p4.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Ingress.drop") and e.kind == "method" for e in pevs)

    # 6. Wave 30 real-OSS regressions:
    # (a) GDScript multi-line signature closing `) -> void:` at indent 0 (`pixelorama_gd`)
    gd_ml = "func update(\n\ta: int,\n) -> void:\n\tvar x = a\n\treturn\n"
    gme = extract_skeleton(gd_ml, "CelTileMap.gd")
    _assert_disjoint_invariants(gme, len(gd_ml.splitlines()))
    assert any(e.event_id.endswith("::update") and e.end_line == 5 for e in gme)

    # (b) P4 top-level `action` & inline `@SaiTable[...]` annotated `table` (`p4c_dataplane_p4`)
    p4_reg = 'action encap() {\n  x = 1;\n}\ncontrol Acl() {\n  @SaiTable[name="acl"] table rule {\n    actions = { encap; }\n  }\n}\n'
    p4e = extract_skeleton(p4_reg, "dash.p4")
    _assert_disjoint_invariants(p4e, len(p4_reg.splitlines()))
    assert any(e.event_id.endswith("::encap") and e.kind == "func" for e in p4e)
    assert any(e.event_id.endswith("::Acl.rule") and e.kind == "method" for e in p4e)


def test_tier25_mojo_chapel_modelica_nushell_sml_extractors() -> None:
    # 1. Mojo (.mojo)
    mojo = (
        "from memory import UnsafePointer\n"
        "alias DType = Int32\n"
        "struct Vec:\n"
        "  fn dot(self) -> Int:\n"
        "    return 0\n"
        "fn main():\n"
        "  pass\n"
    )
    mevs = extract_skeleton(mojo, "vec.mojo")
    _assert_disjoint_invariants(mevs, len(mojo.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vec.dot") and e.kind == "method" for e in mevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" for e in mevs)

    # 2. Chapel (.chpl)
    chpl = (
        "use Math;\n"
        "module Sim {\n"
        "  config param N = 64;\n"
        "  proc step(x: real) {\n"
        "    return x;\n"
        "  }\n"
        "}\n"
    )
    cevs = extract_skeleton(chpl, "sim.chpl")
    _assert_disjoint_invariants(cevs, len(chpl.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Sim.step") and e.kind == "func" for e in cevs)

    # 3. Modelica (.mo)
    mo = (
        "within Modelica.Math;\n"
        "package Distributions\n"
        "  function normal\n"
        "    input Real x;\n"
        "  algorithm\n"
        "    return;\n"
        "  end normal;\n"
        "end Distributions;\n"
    )
    moevs = extract_skeleton(mo, "Dist.mo")
    _assert_disjoint_invariants(moevs, len(mo.splitlines()))
    assert moevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Distributions.normal") and e.kind == "func" for e in moevs)

    # 4. Nushell (.nu)
    nu = (
        "use std log\n"
        'export const VERSION = "1.0"\n'
        'export def "git sync" [--force] {\n'
        '  log info "syncing"\n'
        "}\n"
    )
    nevs = extract_skeleton(nu, "sync.nu")
    _assert_disjoint_invariants(nevs, len(nu.splitlines()))
    assert nevs[0].kind == "imports"
    assert any(e.event_id.endswith("::git_sync") and e.kind == "func" for e in nevs)

    # 5. Standard ML (.sml)
    sml = (
        "open List\n"
        "structure Lex = struct\n"
        "  datatype tok = EOF | ID of string\n"
        "  fun scan xs = xs\n"
        "end\n"
    )
    sevs = extract_skeleton(sml, "lex.sml")
    _assert_disjoint_invariants(sevs, len(sml.splitlines()))
    assert sevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Lex") and e.kind == "class" for e in sevs)
    assert any(e.event_id.endswith("::scan") and e.kind == "func" for e in sevs)

    # 6. Wave 31 real-OSS regressions:
    # (a) UTF-8 BOM `\ufeff` on line 1 (`masstransit_cs` MassTransitStateMachine.cs)
    cs_bom = "\ufeffnamespace MassTransit\n{\n  public class Machine {\n    public void Run() {}\n  }\n}\n"
    cbe = extract_skeleton(cs_bom, "MassTransitStateMachine.cs")
    _assert_disjoint_invariants(cbe, len(cs_bom.splitlines()))
    assert any(e.event_id.endswith("::Machine.Run") for e in cbe)

    # (b) Minified TS `import*as` (`valibot_ts` index.d.ts), `export default { ... }` (`leaflet_js`),
    # `var Name = new Class(...)` (`phaser_js`), and `describe("...", () => { ... })` (`apollo_client_ts`)
    ts_reg = (
        "import*as core from'zod/v4/core';\n"
        "var Tilemap = new Class({\n  x: 1,\n});\n"
        'describe("Cache", () => {\n  it("works", () => {});\n});\n'
        "export default {\n  type: 'FeatureCollection',\n};\n"
    )
    tre = extract_skeleton(ts_reg, "mix.ts")
    _assert_disjoint_invariants(tre, len(ts_reg.splitlines()))
    assert tre[0].kind == "imports"
    assert any(e.event_id.endswith("::Tilemap") for e in tre)
    assert any(e.event_id.endswith("::describe_Cache") and e.end_line == 7 for e in tre)
    assert any(e.event_id.endswith("::default") and e.end_line == 10 for e in tre)


def test_tier26_alloy_promela_fish_squirrel_opencl_extractors() -> None:
    # 1. Alloy (.als)
    als = (
        "module chord\n"
        "open util/ordering[Time]\n"
        "-- Node signature\n"
        "sig Node {\n"
        "  succ: Node\n"
        "}\n"
        "pred valid(n: Node) {\n"
        "  some n.succ\n"
        "}\n"
    )
    aevs = extract_skeleton(als, "chord.als")
    _assert_disjoint_invariants(aevs, len(als.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Node") and e.kind == "class" and e.start_line == 3 for e in aevs)
    assert any(e.event_id.endswith("::valid") and e.kind == "func" for e in aevs)

    # 2. Promela / Spin (.pml)
    pml = (
        "#define N 4\n"
        "mtype = { REQ, ACK };\n"
        "proctype Worker(byte id) {\n"
        "  printf(\"id=%d\\n\", id);\n"
        "}\n"
        "init {\n"
        "  run Worker(1);\n"
        "}\n"
    )
    pevs = extract_skeleton(pml, "proto.pml")
    _assert_disjoint_invariants(pevs, len(pml.splitlines()))
    assert any(e.event_id.endswith("::Worker") and e.kind == "func" for e in pevs)
    assert any(e.event_id.endswith("::init") and e.kind == "func" for e in pevs)

    # 3. Fish Shell (.fish)
    fish = (
        "set -g fish_color_normal normal\n"
        "# Prompt helper\n"
        "function fish_prompt\n"
        "  if test -n \"$USER\"\n"
        "    echo $USER\n"
        "  end\n"
        "end\n"
    )
    fevs = extract_skeleton(fish, "prompt.fish")
    _assert_disjoint_invariants(fevs, len(fish.splitlines()))
    assert any(e.event_id.endswith("::fish_prompt") and e.kind == "func" and e.start_line == 2 and e.end_line == 7 for e in fevs)

    # 4. Squirrel (.nut)
    nut = (
        "class PathFinder {\n"
        "  constructor(grid) {\n"
        "    this.grid = grid;\n"
        "  }\n"
        "  function Find(start) {\n"
        "    return start;\n"
        "  }\n"
        "}\n"
    )
    nevs = extract_skeleton(nut, "pathfinder.nut")
    _assert_disjoint_invariants(nevs, len(nut.splitlines()))
    assert any(e.event_id.endswith("::PathFinder.Find") and e.kind == "method" for e in nevs)

    # 5. OpenCL C (.cl)
    cl = (
        "#include \"common.h\"\n"
        "typedef struct { float r, g, b; } rgb_t;\n"
        "__kernel void blur(__global float *out, int n) {\n"
        "  int i = get_global_id(0);\n"
        "  out[i] = 0.0f;\n"
        "}\n"
    )
    cevs = extract_skeleton(cl, "blur.cl")
    _assert_disjoint_invariants(cevs, len(cl.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::blur") and e.kind == "func" for e in cevs)

    # 6. Wave 32 real-OSS regressions:
    # (a) OpenCL `_CL_OVERLOADABLE` macro qualifier + `static constant` lookup table (`pocl_opencl_cl`)
    cl_reg = (
        "static constant int T1[] = {\n  1, 2, 3,\n};\n"
        "_CL_OVERLOADABLE half log10(half x) {\n  return T1[0];\n}\n"
    )
    clr = extract_skeleton(cl_reg, "log10f16.cl")
    _assert_disjoint_invariants(clr, len(cl_reg.splitlines()))
    assert any(e.event_id.endswith("::T1") for e in clr)
    assert any(e.event_id.endswith("::log10") and e.kind == "func" for e in clr)

    # (b) Squirrel `<-` slot method & slot const (`openttd_ai_nut`)
    nut_reg = (
        "GSWindow.WN_GAME <- 1;\n"
        "AISign.GetMax <- function(x) {\n  return x;\n}\n"
    )
    nr = extract_skeleton(nut_reg, "compat.nut")
    _assert_disjoint_invariants(nr, len(nut_reg.splitlines()))
    assert any(e.event_id.endswith("::AISign.GetMax") and e.kind == "func" for e in nr)

    # (c) Fish config/command lines & top-level `if ... end` (`tide_fish`)
    fish_reg = "tide_color green\nif status is-interactive\n  echo hi\nend\n"
    fr = extract_skeleton(fish_reg, "lean.fish")
    _assert_disjoint_invariants(fr, len(fish_reg.splitlines()))
    assert len(fr) == 2

    # (d) PHP top-level `return [...]`, `$CONFIG = [...]`, and `Route::group(...)` (`moodle_php`, `nextcloud_php`, `firefly_iii_php`)
    php_reg = "<?php\n$CONFIG = [\n  'a' => 1,\n];\nRoute::group(['x'], function() {\n  return 1;\n});\nreturn ['v' => 2];\n"
    pr = extract_skeleton(php_reg, "routes.php")
    _assert_disjoint_invariants(pr, len(php_reg.splitlines()))
    assert any(e.event_id.endswith("::CONFIG") for e in pr)
    assert any(e.event_id.endswith("::Route.group") for e in pr)
    assert any(e.event_id.endswith("::return_config") for e in pr)

    # (e) JS Google Closure `goog.provide` + `ns.Cls = class { ... }` + IIFE (`shaka_player_js`, `cytoscape_js`)
    js_reg = (
        "goog.provide('shaka.Drm');\n"
        "goog.require('shaka.Log');\n"
        "shaka.Drm = class {\n  init() { return 1; }\n};\n"
        "(function(){\n  var x = 1;\n})();\n"
    )
    jr = extract_skeleton(js_reg, "drm.js")
    _assert_disjoint_invariants(jr, len(js_reg.splitlines()))
    assert jr[0].kind == "imports"
    assert any(e.event_id.endswith("::shaka.Drm") and e.kind == "class" for e in jr)
    assert any("iife" in e.event_id for e in jr)


def test_tier27_metal_janet_wren_actionscript_factor_extractors() -> None:
    # 1. Metal Shading Language (.metal)
    mtl = (
        "#include <metal_stdlib>\n"
        "using namespace metal;\n"
        "struct Uniforms { float scale; };\n"
        "kernel void saxpy(device float* y [[buffer(0)]], uint id [[thread_position_in_grid]]) {\n"
        "  y[id] *= 2.0f;\n"
        "}\n"
    )
    mevs = extract_skeleton(mtl, "saxpy.metal")
    _assert_disjoint_invariants(mevs, len(mtl.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::saxpy") and e.kind == "func" for e in mevs)

    # 2. Janet (.janet)
    jnt = "(import spork/http)\n# Route\n(defn handle-req [req]\n  {:status 200})\n(def max-conns 64)\n"
    jevs = extract_skeleton(jnt, "srv.janet")
    _assert_disjoint_invariants(jevs, len(jnt.splitlines()))
    assert jevs[0].kind == "imports"
    assert any(e.event_id.endswith("::handle-req") and e.kind == "func" and e.start_line == 2 for e in jevs)

    # 3. Wren (.wren)
    wrn = 'import "io" for File\nclass Vec2 {\n  construct new(x, y) {\n    _x = x\n  }\n}\n'
    wevs = extract_skeleton(wrn, "vec.wren")
    _assert_disjoint_invariants(wevs, len(wrn.splitlines()))
    assert wevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vec2.new") and e.kind == "method" for e in wevs)

    # 4. ActionScript 3 (.as)
    as3 = (
        "package starling.display {\n"
        "  import flash.geom.Matrix;\n"
        "  public class Sprite {\n"
        "    public function get alpha():Number {\n      return 1.0;\n    }\n"
        "  }\n"
        "}\n"
    )
    aevs = extract_skeleton(as3, "Sprite.as")
    _assert_disjoint_invariants(aevs, len(as3.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Sprite.get_alpha") and e.kind == "method" for e in aevs)

    # 5. Factor (.factor)
    fac = "USING: kernel math ;\nIN: stats\nTUPLE: bucket count sum ;\n: mean ( seq -- n )\n  [ sum ] [ length ] bi / ;\n"
    fevs = extract_skeleton(fac, "stats.factor")
    _assert_disjoint_invariants(fevs, len(fac.splitlines()))
    assert fevs[0].kind == "imports"
    assert any(e.event_id.endswith("::bucket") and e.kind == "class" for e in fevs)
    assert any(e.event_id.endswith("::mean") and e.kind == "func" for e in fevs)

    # 6. Wave 33 real-OSS regressions:
    # (a) Metal anonymous `typedef struct { ... } Alias;` (`gpuimage3_metal`)
    mtl_anon = "typedef struct {\n  float x;\n} HalfToneUniform;\n"
    mae = extract_skeleton(mtl_anon, "HalfTone.metal")
    _assert_disjoint_invariants(mae, len(mtl_anon.splitlines()))
    assert mae[0].event_id.endswith("::HalfToneUniform") and mae[0].end_line == 3

    # (b) Factor multi-line `CONSTANT: NAME { ... }` & `{ ... } [ ... ] unit-test` (`re_factor_factor`)
    fac_reg = 'CONSTANT: NAMES {\n  "a" "b"\n}\n{ t } [\n  1 1 =\n] unit-test\n'
    fre = extract_skeleton(fac_reg, "tests.factor")
    _assert_disjoint_invariants(fre, len(fac_reg.splitlines()))
    assert any(e.event_id.endswith("::NAMES") and e.end_line == 3 for e in fre)
    assert any(e.kind == "block" and e.start_line == 4 and e.end_line == 6 for e in fre)


def test_tier28_wolfram_gherkin_bqn_red_dot_extractors() -> None:
    # 1. Wolfram Language (.wl)
    wl = 'BeginPackage["Demo`"]\nSolveStep::usage = "Solve step.";\nSolveStep[x_] :=\n  x + 1\n'
    wevs = extract_skeleton(wl, "demo.wl")
    _assert_disjoint_invariants(wevs, len(wl.splitlines()))
    assert wevs[0].kind == "imports"
    assert any(e.event_id.endswith("::SolveStep") and e.kind == "func" for e in wevs)

    # 2. Gherkin (.feature)
    ghk = "@smoke\nFeature: Skeleton\n  @fast\n  Scenario: Compress\n    Given a repo\n"
    gevs = extract_skeleton(ghk, "prism.feature")
    _assert_disjoint_invariants(gevs, len(ghk.splitlines()))
    assert any(e.event_id.endswith("::Skeleton") and e.kind == "class" and e.start_line == 1 for e in gevs)
    assert any(e.event_id.endswith("::Compress") and e.kind == "func" and e.start_line == 3 for e in gevs)

    # 3. BQN (.bqn)
    bqn = 'lib ← •Import "math.bqn"\n# Fib\nFib ← {\n  𝕩<2 ? 𝕩; (𝕊 𝕩-1) + 𝕊 𝕩-2\n}\n'
    bevs = extract_skeleton(bqn, "fib.bqn")
    _assert_disjoint_invariants(bevs, len(bqn.splitlines()))
    assert bevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Fib") and e.kind == "func" and e.start_line == 2 for e in bevs)

    # 4. Red (.red)
    red = 'Red [Title: "Lex"]\nlexer: context [\n  pos: 0\n]\nscan: func [s] [\n  length? s\n]\n'
    revs = extract_skeleton(red, "lex.red")
    _assert_disjoint_invariants(revs, len(red.splitlines()))
    assert revs[0].kind == "imports"
    assert any(e.event_id.endswith("::lexer") and e.kind == "class" for e in revs)
    assert any(e.event_id.endswith("::scan") and e.kind == "func" for e in revs)

    # 5. Graphviz DOT (.dot)
    dot = "digraph G {\n  subgraph cluster_a {\n    a -> b;\n  }\n}\n"
    devs = extract_skeleton(dot, "g.dot")
    _assert_disjoint_invariants(devs, len(dot.splitlines()))
    assert any(e.event_id.endswith("::G.cluster_a") and e.kind == "func" for e in devs)

    # 6. Wave 34 real-OSS regressions:
    # (a) Wolfram anonymous `<| ... |>` data file (`wolfram_ast_wl` LongNames.wl)
    wl_data = '(* data *)\n<|\n  "Alpha" -> 945\n|>\n'
    wde = extract_skeleton(wl_data, "LongNames.wl")
    _assert_disjoint_invariants(wde, len(wl_data.splitlines()))
    assert wde[0].kind == "block" and wde[0].end_line == 4

    # (b) Gherkin i18n `#language:fr` (`cucumber_gherkin_feature` i18n_fr.feature)
    ghk_fr = "#language:fr\nFonctionnalité: i18n\n  Scénario: Test\n    Soit x\n"
    gfe = extract_skeleton(ghk_fr, "i18n_fr.feature")
    _assert_disjoint_invariants(gfe, len(ghk_fr.splitlines()))
    assert len(gfe) == 2 and gfe[0].kind == "class" and gfe[1].kind == "func"

    # (c) Rust `include!()` expression fragment (`sysinfo_rs` pcis.rs)
    rs_frag = "// PCI vendor table\nSome(match id {\n  0x1234 => \"Acme\",\n  _ => return None,\n})\n"
    rfe = extract_skeleton(rs_frag, "pcis.rs")
    _assert_disjoint_invariants(rfe, len(rs_frag.splitlines()))
    assert rfe[0].kind == "block" and rfe[0].end_line == 5

    # (d) Redcode `.red` fallback (`drq_red`) & Red `.: context [...]` (`red_tools_red`)
    rc_src = ";redcode\nspacing equ 3044\n  dat #0\n"
    rce = extract_skeleton(rc_src, "warrior.red")
    _assert_disjoint_invariants(rce, len(rc_src.splitlines()))
    assert rce[0].kind == "block" and rce[0].end_line == 3


def test_tier29_uiua_j_pike_eiffel_io_extractors() -> None:
    # 1. Uiua (.ua)
    ua = 'M ~ "math.ua"\n# Sum\nSumSq ← /+ ×.\n┌─╴Vec\n  Norm ← √/+×.\n└─╴\n'
    uevs = extract_skeleton(ua, "vec.ua")
    _assert_disjoint_invariants(uevs, len(ua.splitlines()))
    assert uevs[0].kind == "imports"
    assert any(e.event_id.endswith("::SumSq") and e.kind == "func" for e in uevs)

    # 2. J (.ijs)
    j_src = "coclass 'stats'\nNB. Mean\nmean =: +/ % #\nstep =: 3 : 0\n  y + 1\n)\n"
    jevs = extract_skeleton(j_src, "stats.ijs")
    _assert_disjoint_invariants(jevs, len(j_src.splitlines()))
    assert jevs[0].kind == "imports"
    assert any(e.event_id.endswith("::step") and e.kind == "func" and e.end_line == 6 for e in jevs)

    # 3. Pike (.pike)
    pike = "import Stdio;\nclass Server {\n  int run(int port) {\n    return port;\n  }\n}\n"
    pevs = extract_skeleton(pike, "srv.pike")
    _assert_disjoint_invariants(pevs, len(pike.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Server.run") and e.kind == "method" for e in pevs)

    # 4. Eiffel (.e)
    eif = "class STACK\ninherit\n  ANY\nfeature -- Access\n  item: INTEGER\n    do\n      Result := 1\n    end\nend\n"
    eevs = extract_skeleton(eif, "stack.e")
    _assert_disjoint_invariants(eevs, len(eif.splitlines()))
    assert any(e.event_id.endswith("::STACK") and e.kind == "class" for e in eevs)
    assert any(e.event_id.endswith("::STACK.item") and e.kind == "method" for e in eevs)

    # 5. Io (.io)
    io_src = "Actor := Object clone do(\n  send := method(msg,\n    msg\n  )\n)\n"
    ievs = extract_skeleton(io_src, "actor.io")
    _assert_disjoint_invariants(ievs, len(io_src.splitlines()))
    assert any(e.event_id.endswith("::Actor.send") and e.kind == "method" for e in ievs)

    # 6. Wave 35 real-OSS regressions:
    # (a) Eiffel multi-line `class\n\tMYSQLI_EXTERNALS` (`eiffelstudio_eiffel`, `gobo_eiffel`)
    eif_ml = "note\n  description: \"demo\"\nclass\n\tMYSQLI_EXTERNALS\nfeature\n\tping\n\t\tdo\n\t\tend\nend\n"
    eme = extract_skeleton(eif_ml, "mysqli.e")
    _assert_disjoint_invariants(eme, len(eif_ml.splitlines()))
    assert any(e.event_id.endswith("::MYSQLI_EXTERNALS") and e.kind == "class" for e in eme)
    assert any(e.event_id.endswith("::MYSQLI_EXTERNALS.ping") and e.kind == "method" for e in eme)

    # (b) Io qualified `Proto slot := method(...)` & `setSlot("name", ...)` (`backpacking_io`, `iolanguage_io`)
    io_reg = 'Message firstLine := method(\n  self\n)\nObject setSlot("ok", method(1))\n'
    ire = extract_skeleton(io_reg, "util.io")
    _assert_disjoint_invariants(ire, len(io_reg.splitlines()))
    assert any(e.event_id.endswith("::Message.firstLine") and e.kind == "func" for e in ire)
    assert any(e.event_id.endswith("::Object.ok") and e.kind == "func" for e in ire)


def test_tier30_fennel_bluespec_ballerina_qsharp_hy_extractors() -> None:
    # 1. Fennel (.fnl)
    fnl = '(local core (require :core))\n; Add\n(fn add [a b]\n  (+ a b))\n'
    fevs = extract_skeleton(fnl, "math.fnl")
    _assert_disjoint_invariants(fevs, len(fnl.splitlines()))
    assert fevs[0].kind == "imports"
    assert any(e.event_id.endswith("::add") and e.kind == "func" for e in fevs)

    # 2. Bluespec SystemVerilog (.bsv)
    bsv = "package Core;\nimport FIFO::*;\nmodule mkCore(Empty);\n  rule step;\n    $display(\"hi\");\n  endrule\nendmodule\nendpackage\n"
    bevs = extract_skeleton(bsv, "Core.bsv")
    _assert_disjoint_invariants(bevs, len(bsv.splitlines()))
    assert bevs[0].kind == "imports"
    assert any(e.event_id.endswith("::mkCore.step") and e.kind == "method" for e in bevs)

    # 3. Ballerina (.bal)
    bal = "import ballerina/http;\npublic class Router {\n  public function route(string p) returns int {\n    return 200;\n  }\n}\n"
    baevs = extract_skeleton(bal, "router.bal")
    _assert_disjoint_invariants(baevs, len(bal.splitlines()))
    assert baevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Router.route") and e.kind == "method" for e in baevs)

    # 4. Q# (.qs)
    qs = "namespace Demo {\n  open Microsoft.Quantum.Intrinsic;\n  @EntryPoint()\n  operation Bell() : Result {\n    return Zero;\n  }\n}\n"
    qevs = extract_skeleton(qs, "Bell.qs")
    _assert_disjoint_invariants(qevs, len(qs.splitlines()))
    assert any(e.event_id.endswith("::Demo.Bell") and e.kind == "func" for e in qevs)

    # 5. Hy (.hy)
    hy = "(import math)\n(defclass Vec [object]\n  (defn norm [self] 1))\n(defn main []\n  (Vec))\n"
    hevs = extract_skeleton(hy, "vec.hy")
    _assert_disjoint_invariants(hevs, len(hy.splitlines()))
    assert hevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vec") and e.kind == "class" for e in hevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" for e in hevs)


def test_tier31_coffeescript_moonscript_xquery_ats_ceylon_extractors() -> None:
    # 1. CoffeeScript (.coffee)
    cf = "fs = require 'fs'\n# Lexer class\nclass Lexer\n  tokenize: (code) ->\n    code.split(' ')\nmain = (x) => x + 1\n"
    cevs = extract_skeleton(cf, "lexer.coffee")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Lexer.tokenize") and e.kind == "method" for e in cevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" for e in cevs)

    # 2. MoonScript (.moon)
    mn = "import insert from table\nclass Router\n  dispatch: (path) =>\n    path\nhelper = (x) -> x * 2\n"
    mevs = extract_skeleton(mn, "router.moon")
    _assert_disjoint_invariants(mevs, len(mn.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Router.dispatch") and e.kind == "method" for e in mevs)
    assert any(e.event_id.endswith("::helper") and e.kind == "func" for e in mevs)

    # 3. XQuery (.xq/.xqm/.xql)
    xq = 'xquery version "3.1";\nmodule namespace app = "http://demo/app";\ndeclare function app:sum($a, $b) {\n  $a + $b\n};\n'
    xevs = extract_skeleton(xq, "app.xqm")
    _assert_disjoint_invariants(xevs, len(xq.splitlines()))
    assert any(e.event_id.endswith("::app_sum") and e.kind == "func" for e in xevs)

    # 4. ATS2 (.dats/.sats)
    ats = 'staload "prelude/SATS/integer.sats"\nfun fib (n: int): int =\n  if n <= 1 then n else fib(n - 1)\n'
    aevs = extract_skeleton(ats, "fib.dats")
    _assert_disjoint_invariants(aevs, len(ats.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::fib") and e.kind == "func" for e in aevs)

    # 5. Ceylon (.ceylon)
    cy = "import ceylon.collection { HashMap }\nshared class Cache() {\n    shared Integer size() {\n        return 0;\n    }\n}\n"
    yevs = extract_skeleton(cy, "Cache.ceylon")
    _assert_disjoint_invariants(yevs, len(cy.splitlines()))
    assert yevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Cache.size") and e.kind == "method" for e in yevs)

    # Wave 37 real-OSS regressions: Ceylon multi-line docstrings + module descriptor,
    # and Elixir multi-line @spec closing at base_indent + module-less config script.
    cy_mod = '"\nMulti-line doc\n\n  class Fake() {}\n"\nby("Author")\nmodule demo.app "1.0" {\n  import ceylon.io "1.0";\n}\n'
    cmevs = extract_skeleton(cy_mod, "module.ceylon")
    _assert_disjoint_invariants(cmevs, len(cy_mod.splitlines()))
    assert len(cmevs) == 1 and cmevs[0].start_line == 1 and cmevs[0].end_line == 9

    ex_spec = (
        'defmodule Demo do\n'
        '  @doc """\n  Gets a record.\n  """\n'
        '  @spec get(\n    id :: integer()\n  ) :: map()\n'
        '  def get(id) do\n    %{id: id}\n  end\n'
        'end\n'
    )
    eevs = extract_skeleton(ex_spec, "demo.ex")
    _assert_disjoint_invariants(eevs, len(ex_spec.splitlines()))
    get_ev = next(e for e in eevs if e.event_id.endswith("::Demo.get"))
    assert get_ev.start_line == 2 and get_ev.end_line == 10

    ex_cfg = 'allowed = [:Ecto]\n%{\n  configs: [\n    %{name: "default"}\n  ]\n}\n'
    ecevs = extract_skeleton(ex_cfg, "credo.ex")
    _assert_disjoint_invariants(ecevs, len(ex_cfg.splitlines()))
    assert len(ecevs) == 2 and ecevs[-1].end_line == 6


def test_tier32_slang_nickel_smithy_flix_astro_extractors() -> None:
    # 1. Slang (.slang)
    sl = 'module matmul;\nimport common;\nstruct Tensor {\n  float data[64];\n  float get(int i) { return data[i]; }\n}\n[shader("compute")]\nvoid main(uint3 tid : SV_DispatchThreadID) {\n  // run\n}\n'
    sevs = extract_skeleton(sl, "matmul.slang")
    _assert_disjoint_invariants(sevs, len(sl.splitlines()))
    assert sevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Tensor.get") and e.kind == "method" for e in sevs)
    assert any(e.event_id.endswith("::main") and e.kind == "func" for e in sevs)

    # 2. Nickel (.ncl)
    ncl = '# Config\nlet utils = import "utils.ncl" in\nlet double = fun x => x * 2 in\n{\n  port | Number = 8080,\n  handler = fun req => req,\n}\n'
    nevs = extract_skeleton(ncl, "app.ncl")
    _assert_disjoint_invariants(nevs, len(ncl.splitlines()))
    assert nevs[0].kind == "imports"
    assert any(e.event_id.endswith("::double") and e.kind == "func" for e in nevs)
    assert any(e.event_id.endswith("::handler") and e.kind == "func" for e in nevs)

    # 3. Smithy (.smithy)
    sm = '$version: "2"\nnamespace com.example\nuse aws.protocols#restJson1\n@restJson1\nservice Weather {\n  version: "2024-01-01"\n}\noperation GetForecast {\n  input: ForecastInput\n}\n'
    smevs = extract_skeleton(sm, "weather.smithy")
    _assert_disjoint_invariants(smevs, len(sm.splitlines()))
    assert smevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Weather") and e.kind == "class" for e in smevs)
    assert any(e.event_id.endswith("::GetForecast") and e.kind == "func" for e in smevs)

    # 4. Flix (.flix)
    fx = "mod Math {\n  use Std.List\n  pub trait Ring[a] {\n    pub def zero(): a\n  }\n  pub def add(x: Int32, y: Int32): Int32 = x + y\n}\n"
    fevs = extract_skeleton(fx, "Math.flix")
    _assert_disjoint_invariants(fevs, len(fx.splitlines()))
    assert any(e.event_id.endswith("::Math.Ring.zero") and e.kind == "method" for e in fevs)
    assert any(e.event_id.endswith("::Math.add") and e.kind == "method" for e in fevs)

    # 5. Astro (.astro)
    ast = '---\nimport Layout from "../layouts/Layout.astro";\nfunction formatTitle(t: string) { return t.toUpperCase(); }\n---\n<Layout>\n  <h1>Hi</h1>\n</Layout>\n<style>\n  h1 { color: red; }\n</style>\n'
    aevs = extract_skeleton(ast, "Index.astro")
    _assert_disjoint_invariants(aevs, len(ast.splitlines()))
    assert any(e.event_id.endswith("::formatTitle") and e.kind == "func" for e in aevs)
    assert any(e.event_id.endswith("::template") for e in aevs)
    assert any(e.event_id.endswith("::style") for e in aevs)

    # Wave 38 real-OSS regressions: Flix effect-set braces in sig, Nickel bare-line field,
    # Kotlin multi-line generic superclass `<`, and Julia top-level `@eval`/`for` metaprogramming.
    fx_eff = "def main(): Unit \\ { IO, Chan } =\n  region rc {\n    println(1)\n  }\n"
    fe2 = extract_skeleton(fx_eff, "Main.flix")
    _assert_disjoint_invariants(fe2, len(fx_eff.splitlines()))
    assert len(fe2) == 1 and fe2[0].start_line == 1 and fe2[0].end_line == 4

    ncl_ml = '{\n  singleton\n    : forall a. a -> (Array a)\n    | doc m%"\n      Make array\n    "%\n    = fun x => [x],\n}\n'
    ne2 = extract_skeleton(ncl_ml, "lists.ncl")
    _assert_disjoint_invariants(ne2, len(ncl_ml.splitlines()))
    assert any(e.event_id.endswith("::singleton") and e.start_line == 2 and e.end_line == 7 for e in ne2)

    kt_gen = "class Adapter(\n  val x: Int\n) :\n  Base<\n    Item>(),\n  Filterable {\n  fun count(): Int = 1\n}\n"
    ke2 = extract_skeleton(kt_gen, "Adapter.kt")
    _assert_disjoint_invariants(ke2, len(kt_gen.splitlines()))
    assert any(e.event_id.endswith("::Adapter.count") and e.kind == "method" for e in ke2)

    jl_meta = "for f in (:+, :-)\n  @eval begin\n    function ($f)(a, b)\n      a + b\n    end\n  end\nend\n"
    je2 = extract_skeleton(jl_meta, "ops.jl")
    _assert_disjoint_invariants(je2, len(jl_meta.splitlines()))
    assert len(je2) == 1 and je2[0].start_line == 1 and je2[0].end_line == 7


def test_tier33_livescript_grain_gnuplot_rexx_d2_extractors() -> None:
    # 1. LiveScript (.ls)
    ls = "require! <[ fs path ]>\nclass Parser\n  parse: (src) ->\n    src.split ' '\nrun = (x) -> x + 1\n"
    levs = extract_skeleton(ls, "parser.ls")
    _assert_disjoint_invariants(levs, len(ls.splitlines()))
    assert levs[0].kind == "imports"
    assert any(e.event_id.endswith("::Parser.parse") and e.kind == "method" for e in levs)
    assert any(e.event_id.endswith("::run") and e.kind == "func" for e in levs)

    # 2. Grain (.gr)
    gr = 'module Math\nfrom "list" include List\nprovide record Vec { x: Number, y: Number }\nprovide let add = (a, b) => {\n  a + b\n}\n'
    gevs = extract_skeleton(gr, "math.gr")
    _assert_disjoint_invariants(gevs, len(gr.splitlines()))
    assert gevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vec") and e.kind == "class" for e in gevs)
    assert any(e.event_id.endswith("::add") and e.kind == "func" for e in gevs)

    # 3. Gnuplot (.gp/.gnuplot)
    gp = '# Plot\nset terminal png\nf(x) = a * x + b\n$DATA << EOD\n1 2\nEOD\nplot $DATA with lines\n'
    gpevs = extract_skeleton(gp, "plot.gp")
    _assert_disjoint_invariants(gpevs, len(gp.splitlines()))
    assert any(e.event_id.endswith("::f") and e.kind == "func" for e in gpevs)
    assert any(e.event_id.endswith("::DATA") for e in gpevs)

    # 4. REXX / ooRexx (.rex/.rexx)
    rx = '/* Header */\nsay "start"\nexit\nhelper:\n  return 42\n::class Stack\n::method push\n  return\n'
    revs = extract_skeleton(rx, "stack.rexx")
    _assert_disjoint_invariants(revs, len(rx.splitlines()))
    assert any(e.event_id.endswith("::helper") and e.kind == "func" for e in revs)
    assert any(e.event_id.endswith("::Stack.push") and e.kind == "method" for e in revs)

    # 5. D2 (.d2)
    d2 = 'vars: {\n  d2-config: { layout-engine: elk }\n}\napi: API Server {\n  auth: Auth\n}\napi -> db: SQL\n'
    devs = extract_skeleton(d2, "arch.d2")
    _assert_disjoint_invariants(devs, len(d2.splitlines()))
    assert any(e.event_id.endswith("::vars") and e.kind == "class" for e in devs)
    assert any(e.event_id.endswith("::api") and e.kind == "class" for e in devs)

    # Wave 39 real-OSS regression: Zig wrapper-function container (`pub const Impl = sysgpu.Interface(struct { ... });`)
    zig_wrap = "pub const Impl = sysgpu.Interface(struct {\n    pub fn init() void {\n        return;\n    }\n    pub fn deinit() void {\n        return;\n    }\n});\n"
    zevs = extract_skeleton(zig_wrap, "main.zig")
    _assert_disjoint_invariants(zevs, len(zig_wrap.splitlines()))
    assert any(e.event_id.endswith("::Impl") and e.kind == "class" for e in zevs)
    assert any(e.event_id.endswith("::Impl.init") and e.kind == "method" for e in zevs)
    assert any(e.event_id.endswith("::Impl.deinit") and e.kind == "method" for e in zevs)


def test_tier34_plantuml_shaderlab_logtalk_clean_imba_extractors() -> None:
    # 1. PlantUML (.puml/.plantuml)
    pu = "@startuml\n!include std.puml\n!procedure box($n)\n  rectangle $n\n!endprocedure\nclass Engine {\n  +run()\n}\n@enduml\n"
    pevs = extract_skeleton(pu, "arch.puml")
    _assert_disjoint_invariants(pevs, len(pu.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::box") and e.kind == "func" for e in pevs)
    assert any(e.event_id.endswith("::Engine") and e.kind == "class" for e in pevs)

    # 2. Unity ShaderLab (.shader/.cginc/.compute)
    sh = 'Shader "Custom/Lit" {\n  Properties {\n    _Color ("Color", Color) = (1,1,1,1)\n  }\n  SubShader {\n    Pass {\n      CGPROGRAM\n      float4 frag(float2 uv : TEXCOORD0) : SV_Target {\n        return float4(uv, 0, 1);\n      }\n      ENDCG\n    }\n  }\n}\n'
    sevs = extract_skeleton(sh, "Lit.shader")
    _assert_disjoint_invariants(sevs, len(sh.splitlines()))
    assert any(e.event_id.endswith("::Custom_Lit.SubShader.Pass.frag") and e.kind == "func" for e in sevs)

    # 3. Logtalk (.lgt/.logtalk)
    lg = ":- object(stack).\n  :- public(push/2).\n  push(X, S) :-\n    write(X).\n:- end_object.\n"
    levs = extract_skeleton(lg, "stack.lgt")
    _assert_disjoint_invariants(levs, len(lg.splitlines()))
    assert any(e.event_id.endswith("::stack.push") and e.kind == "method" for e in levs)

    # 4. Clean (.icl/.dcl)
    cl = "implementation module Math\nimport StdEnv\n:: Vec = { x :: Real, y :: Real }\nadd :: Int Int -> Int\nadd a b = a + b\n"
    cevs = extract_skeleton(cl, "Math.icl")
    _assert_disjoint_invariants(cevs, len(cl.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::add") and e.kind == "func" for e in cevs)

    # 5. Imba (.imba)
    im = 'import { store } from "./store"\ntag app-root\n\tprop count = 0\n\tdef inc\n\t\tcount += 1\ncss body bg:white\n'
    ievs = extract_skeleton(im, "app.imba")
    _assert_disjoint_invariants(ievs, len(im.splitlines()))
    assert any(e.event_id.endswith("::app-root.inc") and e.kind == "method" for e in ievs)

    # Wave 40 real-OSS regressions: C++ single-line inline-member class disjoint invariant,
    # K&R C parameter declarations, Scala 3 extension blocks, Ruby DSL config, and SGML/MCU `.dcl`.
    cpp_inline = "class Foo {public: int bar(int x) {\n  return x + 1;\n}\n};\n"
    cfevs = extract_skeleton(cpp_inline, "foo.cpp")
    _assert_disjoint_invariants(cfevs, len(cpp_inline.splitlines()))
    assert len(cfevs) == 1 and cfevs[0].start_line == 1 and cfevs[0].end_line == 4

    kr_c = "int eisinf(x)\nunsigned short x[];\n{\n  return x[0] == 0;\n}\n"
    krevs = extract_skeleton(kr_c, "ieee.c")
    _assert_disjoint_invariants(krevs, len(kr_c.splitlines()))
    assert any(e.event_id.endswith("::eisinf") and e.kind == "func" and e.end_line == 5 for e in krevs)

    sc_ext = "package demo\nextension (req: Request) {\n  def method: String = \"GET\"\n}\n"
    scevs = extract_skeleton(sc_ext, "Request.scala")
    _assert_disjoint_invariants(scevs, len(sc_ext.splitlines()))
    assert any(e.event_id.endswith("::ext_Request.method") and e.kind == "method" for e in scevs)

    rb_dsl = "Rails.application.configure do\n  config.eager_load = true\nend\n"
    rbevs = extract_skeleton(rb_dsl, "production.rb")
    _assert_disjoint_invariants(rbevs, len(rb_dsl.splitlines()))
    assert len(rbevs) == 1 and rbevs[0].end_line == 3

    sgml_dcl = '<!SGML "ISO 8879:1986"\n  CHARSET\n    BASESET "UCS"\n>\n'
    dcle = extract_skeleton(sgml_dcl, "xml.dcl")
    _assert_disjoint_invariants(dcle, len(sgml_dcl.splitlines()))
    assert len(dcle) >= 1


def test_tier35_ahk_clarity_abap_ptx_xslt_extractors() -> None:
    # 1. AutoHotkey (.ahk)
    ahk = "#Requires AutoHotkey v2.0\n#Include Lib.ahk\nclass Window {\n  Focus() {\n    return 1\n  }\n}\n^!a:: {\n  MsgBox('hi')\n}\n"
    aevs = extract_skeleton(ahk, "win.ahk")
    _assert_disjoint_invariants(aevs, len(ahk.splitlines()))
    assert aevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Window.Focus") and e.kind == "method" for e in aevs)

    # 2. Clarity (.clar)
    clar = "(use-trait ft-trait .sip-010)\n(define-data-var total uint u0)\n(define-public (transfer (amount uint))\n  (ok amount))\n"
    cevs = extract_skeleton(clar, "token.clar")
    _assert_disjoint_invariants(cevs, len(clar.splitlines()))
    assert cevs[0].kind == "imports"
    assert any(e.event_id.endswith("::transfer") and e.kind == "func" for e in cevs)

    # 3. ABAP (.abap)
    abap = "REPORT zdemo.\nCLASS lcl_calc IMPLEMENTATION.\n  METHOD add.\n    rv = iv_a + iv_b.\n  ENDMETHOD.\nENDCLASS.\n"
    abevs = extract_skeleton(abap, "calc.abap")
    _assert_disjoint_invariants(abevs, len(abap.splitlines()))
    assert any(e.event_id.endswith("::lcl_calc_impl.add") and e.kind == "method" for e in abevs)

    # 4. NVIDIA PTX (.ptx)
    ptx = ".version 7.8\n.target sm_80\n.visible .entry vec_add(\n  .param .u64 a\n)\n{\n  ret;\n}\n"
    pevs = extract_skeleton(ptx, "vec.ptx")
    _assert_disjoint_invariants(pevs, len(ptx.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::vec_add") and e.kind == "func" for e in pevs)

    # 5. XSLT (.xsl/.xslt)
    xsl = '<xsl:stylesheet version="2.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">\n  <xsl:import href="base.xsl"/>\n  <xsl:template match="root">\n    <out/>\n  </xsl:template>\n</xsl:stylesheet>\n'
    xevs = extract_skeleton(xsl, "tr.xsl")
    _assert_disjoint_invariants(xevs, len(xsl.splitlines()))
    assert xevs[0].kind == "imports"
    assert any(e.event_id.endswith("::root") and e.kind == "func" for e in xevs)

    # Wave 41 real-OSS regressions: C++ Unicode letter/digit tokenizer crash guard,
    # PTX `.section .debug_info { ... }`, AHK inline hotkeys + `label:`, and Nim `routes:` DSL.
    cpp_uni = "int café(int x) {\n  return x + 1;\n}\nint x² = 2;\n"
    cuevs = extract_skeleton(cpp_uni, "uni.cpp")
    _assert_disjoint_invariants(cuevs, len(cpp_uni.splitlines()))
    assert any(e.kind == "func" for e in cuevs)

    ptx_dbg = ".version 6.5\n.section .debug_info {\n  .b32 0\n}\n"
    pdev = extract_skeleton(ptx_dbg, "dbg.ptx")
    _assert_disjoint_invariants(pdev, len(ptx_dbg.splitlines()))
    assert any(e.event_id.endswith("::section_.debug_info") for e in pdev)

    ahk_cfg = "CapsLock & 1::switchDesktop(1)\nsettingsInit:\n  x := 1\n  return\n"
    ahe = extract_skeleton(ahk_cfg, "cfg.ahk")
    _assert_disjoint_invariants(ahe, len(ahk_cfg.splitlines()))
    assert len(ahe) == 2 and ahe[1].event_id.endswith("::settingsInit")

    nim_dsl = 'routes:\n  get "/":\n    resp "ok"\n'
    ndev = extract_skeleton(nim_dsl, "routes.nim")
    _assert_disjoint_invariants(ndev, len(nim_dsl.splitlines()))
    assert len(ndev) == 1 and ndev[0].end_line == 3


def test_tier36_less_processing_gml_ink_tact_extractors() -> None:
    # 1. Less (.less)
    less = "@import 'base.less';\n@primary: #336699;\n.rounded(@r: 4px) {\n  border-radius: @r;\n}\n.btn {\n  .rounded(6px);\n}\n"
    levs = extract_skeleton(less, "theme.less")
    _assert_disjoint_invariants(levs, len(less.splitlines()))
    assert levs[0].kind == "imports"
    assert any(e.kind == "func" and "rounded" in e.event_id for e in levs)

    # 2. Processing (.pde)
    pde = "import processing.opengl.*;\nclass Particle {\n  void step(float dt) {\n    x += dt;\n  }\n}\nvoid setup() {\n  size(640, 480);\n}\n"
    pevs = extract_skeleton(pde, "sketch.pde")
    _assert_disjoint_invariants(pevs, len(pde.splitlines()))
    assert pevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Particle.step") and e.kind == "method" for e in pevs)
    assert any(e.event_id.endswith("::setup") and e.kind == "func" for e in pevs)

    # 3. GameMaker Language (.gml)
    gml = "#macro TILE_SIZE 16\nfunction Vec2(_x, _y) constructor {\n  x = _x;\n  static len = function() {\n    return sqrt(x * x);\n  }\n}\nfunction step_world(dt) {\n  return dt;\n}\n"
    gevs = extract_skeleton(gml, "vec.gml")
    _assert_disjoint_invariants(gevs, len(gml.splitlines()))
    assert any(e.event_id.endswith("::step_world") and e.kind == "func" for e in gevs)

    # 4. Ink (.ink)
    ink = "INCLUDE helpers.ink\nVAR gold = 10\n=== tavern ===\nYou enter.\n= talk\n\"Hello.\"\n-> END\n=== function add_gold(n) ===\n~ gold += n\n~ return gold\n"
    ievs = extract_skeleton(ink, "story.ink")
    _assert_disjoint_invariants(ievs, len(ink.splitlines()))
    assert ievs[0].kind == "imports"
    assert any("tavern" in e.event_id for e in ievs)
    assert any("add_gold" in e.event_id and e.kind == "func" for e in ievs)

    # 5. Tact (.tact)
    tact = 'import "@stdlib/deploy";\nstruct Balance { amount: Int; }\ncontract Vault with Deployable {\n  receive("ping") {\n    self.reply("pong".asComment());\n  }\n  get fun balance(): Int {\n    return 0;\n  }\n}\n'
    tevs = extract_skeleton(tact, "vault.tact")
    _assert_disjoint_invariants(tevs, len(tact.splitlines()))
    assert tevs[0].kind == "imports"
    assert any(e.event_id.endswith("::Vault") and e.kind == "class" for e in tevs)
    assert any(e.event_id.endswith("::Vault.balance") and e.kind == "method" for e in tevs)

    # Wave 42 real-OSS regressions: comment-only Java file, Clojure EDN profiles.clj,
    # Elixir Phoenix router DSL blocks, OCaml trailing odoc comments, Less separated comments.
    j_cmt = "// package demo;\n// public class Disabled {}\n"
    jce = extract_skeleton(j_cmt, "Disabled.java")
    _assert_disjoint_invariants(jce, len(j_cmt.splitlines()))
    assert len(jce) == 1 and jce[0].event_id.endswith("::comment_only")

    clj_edn = ";; Leiningen profiles\n{:dev {:dependencies [[ring \"1.2\"]]}}\n"
    cee = extract_skeleton(clj_edn, "profiles.clj")
    _assert_disjoint_invariants(cee, len(clj_edn.splitlines()))
    assert len(cee) == 1 and cee[0].event_id.endswith("::edn_map")

    ex_phx = 'defmodule AppWeb.Router do\n  pipeline :browser do\n    plug :accepts, ["html"]\n  end\nend\n'
    epe = extract_skeleton(ex_phx, "router.ex")
    _assert_disjoint_invariants(epe, len(ex_phx.splitlines()))
    assert any("pipeline_browser" in e.event_id for e in epe)

    mli_doc = "val pf : int -> unit\n(** [pf] prints formatted output.\n    Multi-line odoc. *)\nval pr : int -> unit\n"
    mde = extract_skeleton(mli_doc, "fmt.mli")
    _assert_disjoint_invariants(mde, len(mli_doc.splitlines()))
    assert any(e.event_id.endswith("::pf") and e.end_line == 3 for e in mde)

    less_cmt = "/* header */\n\n// section comment\n\nbody {\n  margin: 0;\n}\n"
    lce = extract_skeleton(less_cmt, "norm.less")
    _assert_disjoint_invariants(lce, len(less_cmt.splitlines()))
    assert lce[0].start_line == 1


def test_tier37_bitbake_asn1_stylus_pug_twig_extractors() -> None:
    # 1. BitBake (.bb/.bbclass)
    bb = 'inherit cmake\nSUMMARY = "demo"\ndo_compile() {\n  oe_runmake\n}\npython do_check() {\n  bb.note("ok")\n}\n'
    bevs = extract_skeleton(bb, "demo.bb")
    _assert_disjoint_invariants(bevs, len(bb.splitlines()))
    assert bevs[0].kind == "imports"
    assert any("do_compile" in e.event_id for e in bevs)
    assert any("do_check" in e.event_id for e in bevs)

    # 2. ASN.1 (.asn/.asn1)
    asn = "Demo DEFINITIONS ::= BEGIN\nIMPORTS Foo FROM Bar;\nPacket ::= SEQUENCE {\n  id INTEGER\n}\nEND\n"
    aevs = extract_skeleton(asn, "proto.asn1")
    _assert_disjoint_invariants(aevs, len(asn.splitlines()))
    assert any("Packet" in e.event_id for e in aevs)

    # 3. Stylus (.styl)
    styl = "@import 'vars'\nprimary = #336699\nbox-shadow(args...)\n  box-shadow args\n.btn\n  color primary\n"
    sevs = extract_skeleton(styl, "app.styl")
    _assert_disjoint_invariants(sevs, len(styl.splitlines()))
    assert sevs[0].kind == "imports"
    assert any("box-shadow" in e.event_id or "box_shadow" in e.event_id for e in sevs)

    # 4. Pug/Jade (.pug/.jade)
    pug = "extends layout\ninclude mixins\nmixin badge(txt)\n  span.badge= txt\nblock content\n  +badge('ok')\n"
    pevs = extract_skeleton(pug, "view.pug")
    _assert_disjoint_invariants(pevs, len(pug.splitlines()))
    assert pevs[0].kind == "imports"
    assert any("badge" in e.event_id for e in pevs)

    # 5. Twig/Nunjucks (.twig/.njk)
    twig = "{% extends 'base.twig' %}\n{% macro btn(label) %}\n  <button>{{ label }}</button>\n{% endmacro %}\n{% block body %}\n  {{ btn('go') }}\n{% endblock %}\n"
    tevs = extract_skeleton(twig, "page.twig")
    _assert_disjoint_invariants(tevs, len(twig.splitlines()))
    assert tevs[0].kind == "imports"
    assert any("btn" in e.event_id for e in tevs)

    # Wave 43 real-OSS regressions: TS `export async function*` generators, Julia top-level
    # Dict assignment scripts, BitBake Kirkstone `${PN}` override vars, Twig `{# ... #}` docs.
    ts_gen = "export async function* query(x: number): AsyncGenerator<number> {\n  yield x + 1;\n}\nfunction* seq() {\n  yield 1;\n}\n"
    tge = extract_skeleton(ts_gen, "query.ts")
    _assert_disjoint_invariants(tge, len(ts_gen.splitlines()))
    assert any(e.event_id.endswith("::query") and e.kind == "async_func" for e in tge)
    assert any(e.event_id.endswith("::seq") and e.kind == "func" for e in tge)

    jl_tbl = 'mime_types = Dict(\n  "a" => "b",\n)\n'
    jte = extract_skeleton(jl_tbl, "mime.jl")
    _assert_disjoint_invariants(jte, len(jl_tbl.splitlines()))
    assert len(jte) == 1 and jte[0].event_id.endswith("::mime_types")

    bb_ov = 'FILES:${PN}-minimal = " \\\n  ${bindir}/emacs \\\n"\n'
    boe = extract_skeleton(bb_ov, "emacs.bb")
    _assert_disjoint_invariants(boe, len(bb_ov.splitlines()))
    assert len(boe) == 1 and boe[0].end_line == 3

    tw_doc = "{#\n # Header doc\n #}\n\n{% macro get(k) %}\n  {{ k }}\n{% endmacro %}\n"
    tde = extract_skeleton(tw_doc, "cookies.twig")
    _assert_disjoint_invariants(tde, len(tw_doc.splitlines()))
    assert tde[0].start_line == 1 and any("get" in e.event_id for e in tde)


def test_tier38_openqasm_datalog_minizinc_osl_ldscript_extractors() -> None:
    # 1. OpenQASM (.qasm)
    qasm = 'OPENQASM 3.0;\ninclude "stdgates.inc";\ngate bell a, b {\n  h a;\n  cx a, b;\n}\nqubit[2] q;\nbell q[0], q[1];\n'
    qevs = extract_skeleton(qasm, "bell.qasm")
    _assert_disjoint_invariants(qevs, len(qasm.splitlines()))
    assert qevs[0].kind == "imports"
    assert any(e.event_id.endswith("::bell") and e.kind == "func" for e in qevs)

    # 2. Souffle Datalog (.dl)
    dl = '#include "base.dl"\n.comp Reach {\n  .decl edge(x:number, y:number)\n  path(x, y) :- edge(x, y).\n}\n'
    devs = extract_skeleton(dl, "reach.dl")
    _assert_disjoint_invariants(devs, len(dl.splitlines()))
    assert devs[0].kind == "imports"
    assert any(e.event_id.endswith("::Reach.path") and e.kind == "method" for e in devs)

    # 3. MiniZinc (.mzn/.dzn)
    mzn = 'include "alldifferent.mzn";\nenum Color = {R, G, B};\npredicate ok(var int: a) = a > 0;\nsolve satisfy;\n'
    mevs = extract_skeleton(mzn, "q.mzn")
    _assert_disjoint_invariants(mevs, len(mzn.splitlines()))
    assert mevs[0].kind == "imports"
    assert any(e.event_id.endswith("::ok") and e.kind == "func" for e in mevs)

    # 4. Open Shading Language (.osl)
    osl = '#include "stdosl.h"\nfloat fresnel(float x) {\n  return x * x;\n}\nshader glass(float ior = 1.5) {\n  Ci = 0;\n}\n'
    oevs = extract_skeleton(osl, "glass.osl")
    _assert_disjoint_invariants(oevs, len(osl.splitlines()))
    assert oevs[0].kind == "imports"
    assert any(e.event_id.endswith("::glass") and e.kind == "class" for e in oevs)

    # 5. GNU Linker Script (.ld/.lds)
    ld = 'ENTRY(_start)\nMEMORY {\n  RAM (rwx) : ORIGIN = 0x1000, LENGTH = 64K\n}\nSECTIONS {\n  .text : {\n    *(.text*)\n  } > RAM\n}\n'
    levs = extract_skeleton(ld, "kernel.ld")
    _assert_disjoint_invariants(levs, len(ld.splitlines()))
    assert levs[0].kind == "imports"
    assert any(e.event_id.endswith("::SECTIONS.text") and e.kind == "method" for e in levs)

    # Wave 44 real-OSS regressions: Elixir Absinthe GraphQL DSL + module-body data assignments,
    # and GNU Linker Script / Datalog blank-line-separated license banners.
    ex_gql = 'defmodule App.Schema do\n  object :user do\n    field :id, :id\n  end\n  items = [\n    %{id: 1}\n  ]\nend\n'
    ege = extract_skeleton(ex_gql, "schema.ex")
    _assert_disjoint_invariants(ege, len(ex_gql.splitlines()))
    assert any("object_user" in e.event_id for e in ege) and any("items" in e.event_id for e in ege)

    ld_hdr = "/*\n * License\n */\n\nENTRY(_start)\n"
    lhe = extract_skeleton(ld_hdr, "boot.ld")
    _assert_disjoint_invariants(lhe, len(ld_hdr.splitlines()))
    assert lhe[0].start_line == 1


def test_tier39_handlebars_haml_liquid_ejs_jinja_extractors() -> None:
    # 1. Handlebars/Mustache (.hbs/.mustache)
    hbs = "{{> header}}\n{{#each items}}\n  <li>{{name}}</li>\n{{/each}}\n"
    hevs = extract_skeleton(hbs, "list.hbs")
    _assert_disjoint_invariants(hevs, len(hbs.splitlines()))
    assert hevs[0].kind == "imports" and any("each" in e.event_id for e in hevs)

    # 2. Haml (.haml)
    haml = "%html\n  %body\n    %h1 Hello\n:javascript\n  alert(1);\n"
    hmevs = extract_skeleton(haml, "app.haml")
    _assert_disjoint_invariants(hmevs, len(haml.splitlines()))
    assert any("html" in e.event_id for e in hmevs) and any("javascript" in e.event_id for e in hmevs)

    # 3. Liquid (.liquid)
    liq = "{% render 'nav' %}\n{% assign n = 5 %}\n{% schema %}\n{}\n{% endschema %}\n"
    levs = extract_skeleton(liq, "grid.liquid")
    _assert_disjoint_invariants(levs, len(liq.splitlines()))
    assert levs[0].kind == "imports" and any("schema" in e.event_id for e in levs)

    # 4. EJS (.ejs)
    ejs = "<%- include('head') %>\n<% function badge(x) { %>\n  <span><%= x %></span>\n<% } %>\n"
    eevs = extract_skeleton(ejs, "page.ejs")
    _assert_disjoint_invariants(eevs, len(ejs.splitlines()))
    assert eevs[0].kind == "imports" and any("badge" in e.event_id for e in eevs)

    # 5. Jinja2 (.j2/.jinja/.jinja2)
    j2 = "{% extends 'base.j2' %}\n{% macro row(r) %}\n  <tr>{{ r }}</tr>\n{% endmacro %}\n{% block main %}\n  ok\n{% endblock %}\n"
    jevs = extract_skeleton(j2, "page.j2")
    _assert_disjoint_invariants(jevs, len(j2.splitlines()))
    assert jevs[0].kind == "imports" and any("row" in e.event_id for e in jevs)


def test_tier40_erb_rpmspec_kdl_why3_mermaid_extractors() -> None:
    # 1. ERB (.erb)
    erb = "<%= render 'nav' %>\n<% items.each do |it| %>\n  <li><%= it %></li>\n<% end %>\n"
    eevs = extract_skeleton(erb, "idx.erb")
    _assert_disjoint_invariants(eevs, len(erb.splitlines()))
    assert eevs[0].kind == "imports" and len(eevs) == 2

    # 2. RPM Spec (.spec)
    sp = "%global commit abc\nName: demo\n%build\n%cmake_build\n%files\n%{_bindir}/demo\n"
    sevs = extract_skeleton(sp, "demo.spec")
    _assert_disjoint_invariants(sevs, len(sp.splitlines()))
    assert any("build" in e.event_id for e in sevs) and any("files" in e.event_id for e in sevs)

    # 3. KDL (.kdl)
    kdl = 'layout {\n  pane size=1 {\n    plugin location="bar"\n  }\n}\ntheme "nord"\n'
    kevs = extract_skeleton(kdl, "cfg.kdl")
    _assert_disjoint_invariants(kevs, len(kdl.splitlines()))
    assert any(e.event_id.endswith("::layout.pane") for e in kevs)

    # 4. Why3 (.mlw)
    mlw = "module Sort\n  use int.Int\n  let sort (a: int) = a\nend\n"
    wevs = extract_skeleton(mlw, "sort.mlw")
    _assert_disjoint_invariants(wevs, len(mlw.splitlines()))
    assert any(e.event_id.endswith("::Sort.sort") for e in wevs)

    # 5. Mermaid (.mmd)
    mmd = "flowchart TD\n  subgraph Core\n    A --> B\n  end\n"
    mevs = extract_skeleton(mmd, "arch.mmd")
    _assert_disjoint_invariants(mevs, len(mmd.splitlines()))
    assert mevs[0].kind == "imports" and any("Core" in e.event_id for e in mevs)

    # Wave 46 real-OSS regressions: Python NUL-byte file no-crash guard & Why3 `val function (*)`
    py_nul = "x = 1\x00\ny = 2\n"
    pne = extract_skeleton(py_nul, "corrupt.py")
    _assert_disjoint_invariants(pne, len(py_nul.splitlines()))
    assert len(pne) == 1 and "not parsed" in pne[0].signature

    mlw_mul = "module Int\n  let constant zero : int = 0\n  val function (*) int int : int\n  val function (+) int int : int\nend\n"
    mme = extract_skeleton(mlw_mul, "int.mlw")
    _assert_disjoint_invariants(mme, len(mlw_mul.splitlines()))
    assert len(mme) >= 4


def test_tier41_spvasm_viper_oberon_dylan_lobster_extractors() -> None:
    # 1. SPIR-V Assembly (.spvasm)
    spv = "OpCapability Shader\n%void = OpTypeVoid\n%main = OpFunction %void None %t\nOpReturn\nOpFunctionEnd\n"
    sevs = extract_skeleton(spv, "tri.spvasm")
    _assert_disjoint_invariants(sevs, len(spv.splitlines()))
    assert sevs[0].kind == "imports" and any("main" in e.event_id for e in sevs)

    # 2. Viper (.vpr)
    vpr = "field val: Int\ndomain Pair {\n  function fst(p: Pair): Int\n}\nmethod inc(x: Ref) {\n  x.val := 1\n}\n"
    vevs = extract_skeleton(vpr, "inc.vpr")
    _assert_disjoint_invariants(vevs, len(vpr.splitlines()))
    assert any(e.event_id.endswith("::Pair.fst") for e in vevs) and any("inc" in e.event_id for e in vevs)

    # 3. Oberon (.ob2/.obn)
    ob = "MODULE Demo;\nIMPORT Out;\nPROCEDURE Add(a, b: INTEGER): INTEGER;\nBEGIN\n  RETURN a + b\nEND Add;\nEND Demo.\n"
    oevs = extract_skeleton(ob, "Demo.ob2")
    _assert_disjoint_invariants(oevs, len(ob.splitlines()))
    assert any("Add" in e.event_id for e in oevs)

    # 4. Dylan (.dylan)
    dyl = "Module: demo\n\ndefine class <pt> (<object>)\n  slot x :: <integer>;\nend class;\ndefine method norm (p :: <pt>)\n  p.x\nend method;\n"
    devs = extract_skeleton(dyl, "pt.dylan")
    _assert_disjoint_invariants(devs, len(dyl.splitlines()))
    assert devs[0].kind == "imports" and any("norm" in e.event_id for e in devs)

    # 5. Lobster (.lobster)
    lob = "import std\nclass Vec2:\n    x:float\n    def len():\n        return x\n"
    levs = extract_skeleton(lob, "vec.lobster")
    _assert_disjoint_invariants(levs, len(lob.splitlines()))
    assert levs[0].kind == "imports" and any(e.event_id.endswith("::Vec2.len") for e in levs)

    # Wave 47 real-OSS regressions:
    # (a) Haskell `{- \n\n ... -}` block comment must never produce empty signature (`hare_hs` TypeUtils.hs)
    hs_doc = "module M where\n{-\n\nThe code\n  foo = 1\n  bar = 2\n  baz = 3\n-}\n\nf x = x\n"
    hdevs = extract_skeleton(hs_doc, "TypeUtils.hs")
    _assert_disjoint_invariants(hdevs, len(hs_doc.splitlines()))
    assert any(e.kind == "doc" and e.signature.strip() == "The code" for e in hdevs)

    # (b) Go comment-only exercise file emits doc fallback instead of 0 events (`go_mastery_go`)
    go_cmt = "// Instructions:\n// Implement strings.\n"
    gevs = extract_skeleton(go_cmt, "main.go")
    _assert_disjoint_invariants(gevs, len(go_cmt.splitlines()))
    assert len(gevs) == 1 and gevs[0].kind == "doc"

    # (c) Dylan custom macro definers (`define binary-data <dhcp-message> ... end;`) (`network_night_vision_dylan`)
    dyl_mac = "module: dhcp\n\ndefine binary-data <dhcp-msg> (<frame>)\n  field op :: <byte> = 1;\nend;\n"
    dmevs = extract_skeleton(dyl_mac, "dhcp.dylan")
    _assert_disjoint_invariants(dmevs, len(dyl_mac.splitlines()))
    assert any("dhcp_msg" in e.event_id and e.end_line == 5 for e in dmevs)

    # (d) Oberon blank-line license banner + standalone `(** ... *)` doc block (`obnc_oberon`)
    ob_doc = "(*Copyright*)\n\nMODULE Ext;\n(**Example:\n  line 1\n  line 2\n*)\nEND Ext.\n"
    odevs = extract_skeleton(ob_doc, "Ext.obn")
    _assert_disjoint_invariants(odevs, len(ob_doc.splitlines()))
    assert odevs[0].start_line == 1 and any(e.kind == "doc" for e in odevs)

    # (e) Clojure Clay/Clerk literate Markdown `;; # Heading` prose blocks (`clojure_data_cookbook_clj`)
    clj_lit = "^{:hide true}\n(ns book.demo)\n\n;; # Welcome\n;; Paragraph one.\n\n;; ## Goals\n;; More prose.\n"
    clevs = extract_skeleton(clj_lit, "index.clj")
    _assert_disjoint_invariants(clevs, len(clj_lit.splitlines()))
    assert clevs[0].start_line == 1 and sum(1 for e in clevs if e.kind == "doc") >= 2


def test_tier42_cython_circom_stan_faust_yang_extractors() -> None:
    # 1. Cython (.pyx/.pxd/.pxi)
    cy = "cimport cython\ncdef class Vec:\n    cdef double x\n    cpdef double norm(self):\n        return self.x\n"
    cevs = extract_skeleton(cy, "vec.pyx")
    _assert_disjoint_invariants(cevs, len(cy.splitlines()))
    assert cevs[0].kind == "imports" and any("Vec.norm" in e.event_id for e in cevs)

    # 2. Circom (.circom)
    cir = 'pragma circom 2.0.0;\ninclude "poseidon.circom";\ntemplate Mul() {\n    signal input a;\n    signal output c;\n    c <== a * a;\n}\ncomponent main = Mul();\n'
    xevs = extract_skeleton(cir, "mul.circom")
    _assert_disjoint_invariants(xevs, len(cir.splitlines()))
    assert xevs[0].kind == "imports" and any("Mul" in e.event_id for e in xevs)

    # 3. Stan (.stan)
    st = "functions {\n  real sq(real x) {\n    return x * x;\n  }\n}\ndata {\n  int N;\n}\nmodel {\n  target += 0;\n}\n"
    sevs = extract_skeleton(st, "m.stan")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert any("functions.sq" in e.event_id for e in sevs) and any("model" in e.event_id for e in sevs)

    # 4. FAUST DSP (.dsp)
    dsp = 'declare name "Osc";\nimport("stdfaust.lib");\ngain(x) = x * 0.5;\nprocess = gain;\n'
    fevs = extract_skeleton(dsp, "osc.dsp")
    _assert_disjoint_invariants(fevs, len(dsp.splitlines()))
    assert fevs[0].kind == "imports" and any("gain" in e.event_id for e in fevs)

    # 5. YANG (.yang)
    yg = 'module net-if {\n  import ietf-inet-types { prefix inet; }\n  container interfaces {\n    list interface {\n      key "name";\n    }\n  }\n}\n'
    yevs = extract_skeleton(yg, "net.yang")
    _assert_disjoint_invariants(yevs, len(yg.splitlines()))
    assert any("interfaces" in e.event_id for e in yevs)

    # Wave 48 real-OSS regressions:
    # (a) Ada multi-param function with `;` inside `(...)` must find full `is ... end Name;` body (`gtkada_adb`)
    ada_mp = (
        "-- Copyright banner\n\nwith System;\npackage body P is\n"
        "   function Foo\n     (A : Integer; B : Integer)\n     return Integer\n   is\n"
        "   begin\n      return A + B;\n   end Foo;\nend P;\n"
    )
    aevs = extract_skeleton(ada_mp, "p.adb")
    _assert_disjoint_invariants(aevs, len(ada_mp.splitlines()))
    assert any(e.event_id.endswith("::P.Foo") and e.end_line == 11 for e in aevs)

    # (b) Cython col-0 `#` banner inside `cdef extern from` + 12-line signature (`h5py_cython_pyx`, `pyql_pyx`)
    cy_ext = 'cdef extern from "hdf5.h":\n  ctypedef int hid_t\n# === H5D ===\n  ctypedef int htri_t\n'
    cx = extract_skeleton(cy_ext, "api.pxd")
    _assert_disjoint_invariants(cx, len(cy_ext.splitlines()))
    assert len(cx) == 1 and cx[0].end_line == 4

    cy_long = "def make(\n" + "".join(f"    int a{k},\n" for k in range(12)) + "):\n    return 1\n"
    cl = extract_skeleton(cy_long, "ctor.pyx")
    _assert_disjoint_invariants(cl, len(cy_long.splitlines()))
    assert len(cl) == 1 and cl[0].end_line == 15


def test_tier43_noir_supercollider_gdshader_nsis_jq_extractors() -> None:
    # 1. Noir (.nr)
    nr = "use dep::std;\nstruct Point { x: Field }\nimpl Point {\n  fn sum(self) -> Field {\n    self.x\n  }\n}\nfn main(p: Point) {\n  assert(p.sum() == 1);\n}\n"
    nevs = extract_skeleton(nr, "main.nr")
    _assert_disjoint_invariants(nevs, len(nr.splitlines()))
    assert nevs[0].kind == "imports" and any("Point.sum" in e.event_id for e in nevs)

    # 2. SuperCollider (.scd)
    scd = 'SynthDef(\\sine, {\n  Out.ar(0, SinOsc.ar(440));\n}).add;\n~play = {\n  Synth(\\sine);\n};\n'
    sevs = extract_skeleton(scd, "synth.scd")
    _assert_disjoint_invariants(sevs, len(scd.splitlines()))
    assert any("sine" in e.event_id for e in sevs) and any("play" in e.event_id for e in sevs)

    # 3. Godot Shader (.gdshader)
    gd = "shader_type spatial;\nuniform float gain = 1.0;\nvoid fragment() {\n  ALBEDO = vec3(gain);\n}\n"
    gevs = extract_skeleton(gd, "mat.gdshader")
    _assert_disjoint_invariants(gevs, len(gd.splitlines()))
    assert gevs[0].kind == "imports" and any("fragment" in e.event_id for e in gevs)

    # 4. NSIS (.nsi/.nsh)
    nsi = '!include "MUI2.nsh"\n!macro Check a\n  DetailPrint "${a}"\n!macroend\nSection "Main"\n  SetOutPath $INSTDIR\nSectionEnd\n'
    xevs = extract_skeleton(nsi, "setup.nsi")
    _assert_disjoint_invariants(xevs, len(nsi.splitlines()))
    assert xevs[0].kind == "imports" and any("Main" in e.event_id for e in xevs)

    # 5. jq (.jq)
    jq = 'import "util" as u;\ndef sq:\n  . * .;\ndef sum_sq:\n  map(sq) | add;\n'
    jevs = extract_skeleton(jq, "math.jq")
    _assert_disjoint_invariants(jevs, len(jq.splitlines()))
    assert jevs[0].kind == "imports" and any("sq" in e.event_id for e in jevs)

    # Wave 49 real-OSS regressions:
    # (a) SuperCollider comment-only scratchpad emits doc fallback instead of 0 events (`dx7_supercollider_scd`)
    scd_cmt = "// DX7 CC notes\n/*\n  CC 0 -> Coarse\n*/\n"
    sce = extract_skeleton(scd_cmt, "CC_update.scd")
    _assert_disjoint_invariants(sce, len(scd_cmt.splitlines()))
    assert len(sce) == 1 and sce[0].kind == "doc"

    # (b) Elixir module attribute multi-line data list `@core_checks [ ... ]` (`ex_slop_ex`)
    ex_attr = "defmodule ExSlop do\n  @core_checks [\n    Check.A,\n    Check.B\n  ]\n  def init(x), do: x\nend\n"
    exe = extract_skeleton(ex_attr, "ex_slop.ex")
    _assert_disjoint_invariants(exe, len(ex_attr.splitlines()))
    assert any("core_checks" in e.event_id and e.end_line == 5 for e in exe)


def test_tier44_m4_peg_avdl_cddl_inno_extractors() -> None:
    # 1. GNU M4 / Autoconf (.m4/.ac)
    m4 = "AC_INIT([demo], [1.0])\nAC_DEFUN([AX_CHECK], [\n  echo ok\n])\n"
    mevs = extract_skeleton(m4, "configure.ac")
    _assert_disjoint_invariants(mevs, len(m4.splitlines()))
    assert mevs[0].kind == "imports" and any("AX_CHECK" in e.event_id for e in mevs)

    # 2. PEG / Peggy (.peg/.pegjs/.peggy)
    peg = "Expr\n  = Term ('+' Term)* { return 1; }\nTerm\n  = [0-9]+\n"
    pevs = extract_skeleton(peg, "calc.peggy")
    _assert_disjoint_invariants(pevs, len(peg.splitlines()))
    assert any("Expr" in e.event_id for e in pevs) and any("Term" in e.event_id for e in pevs)

    # 3. Apache Avro IDL (.avdl)
    avdl = 'protocol RPC {\n  record Ping {\n    long ts;\n  }\n  Ping ping(Ping req);\n}\n'
    aevs = extract_skeleton(avdl, "rpc.avdl")
    _assert_disjoint_invariants(aevs, len(avdl.splitlines()))
    assert any("RPC.Ping" in e.event_id for e in aevs)

    # 4. IETF CDDL (.cddl)
    cddl = "; CBOR spec\nheader = {\n  alg: int,\n}\ntx = [header, bytes]\n"
    cevs = extract_skeleton(cddl, "ledger.cddl")
    _assert_disjoint_invariants(cevs, len(cddl.splitlines()))
    assert any("header" in e.event_id for e in cevs) and any("tx" in e.event_id for e in cevs)

    # 5. Inno Setup (.iss)
    iss = '[Setup]\nAppName=Demo\n[Code]\nprocedure InitializeWizard;\nbegin\n  Log(\x27hi\x27);\nend;\n'
    ievs = extract_skeleton(iss, "setup.iss")
    _assert_disjoint_invariants(ievs, len(iss.splitlines()))
    assert any("Setup" in e.event_id for e in ievs) and any("InitializeWizard" in e.event_id for e in ievs)


def test_tier45_rst_asciidoc_batch_yul_smt2_extractors() -> None:
    # 1. reStructuredText (.rst)
    rst = "=====\nTitle\n=====\n\nIntro.\n\nInstall\n-------\n\nPip.\n"
    revs = extract_skeleton(rst, "guide.rst")
    _assert_disjoint_invariants(revs, len(rst.splitlines()))
    assert any("Title" in e.event_id for e in revs) and any("Install" in e.event_id for e in revs)

    # 2. AsciiDoc (.adoc/.asciidoc)
    adoc = ":toc: left\n\n= Manual\n\n== Section\nBody.\n"
    aevs = extract_skeleton(adoc, "doc.adoc")
    _assert_disjoint_invariants(aevs, len(adoc.splitlines()))
    assert any("Manual" in e.event_id for e in aevs) and any("Section" in e.event_id for e in aevs)

    # 3. Windows Batch (.bat/.cmd)
    bat = "@echo off\ncall :init\ngoto :eof\n\n:init\necho ok\n"
    bevs = extract_skeleton(bat, "build.bat")
    _assert_disjoint_invariants(bevs, len(bat.splitlines()))
    assert any("main" in e.event_id for e in bevs) and any("init" in e.event_id for e in bevs)

    # 4. Yul / EVM IR (.yul)
    yul = 'object "Tok" {\n  code {\n    function f(x) -> y { y := x }\n  }\n  data ".meta" hex"00"\n}\n'
    yevs = extract_skeleton(yul, "tok.yul")
    _assert_disjoint_invariants(yevs, len(yul.splitlines()))
    assert any("Tok.code.f" in e.event_id for e in yevs) and any("meta" in e.event_id for e in yevs)

    # 5. SMT-LIB 2 (.smt2)
    smt = "(set-logic QF_BV)\n(declare-const x (_ BitVec 32))\n(assert (= x x))\n(check-sat)\n"
    sevs = extract_skeleton(smt, "b.smt2")
    _assert_disjoint_invariants(sevs, len(smt.splitlines()))
    assert sevs[0].kind == "imports" and any("declare-const:x" in e.event_id for e in sevs)


def test_tier46_org_sway_usf_sdc_ron_extractors() -> None:
    # 1. Org-mode (.org)
    org = "#+TITLE: Spec\n\n* Overview\nIntro.\n** Details\nBody.\n"
    oevs = extract_skeleton(org, "plan.org")
    _assert_disjoint_invariants(oevs, len(org.splitlines()))
    assert any("Overview" in e.event_id for e in oevs) and any("Details" in e.event_id for e in oevs)

    # 2. Sway (.sw)
    sw = "contract;\nstorage {\n  v: u64 = 0,\n}\nabi Foo {\n  fn bar() -> u64;\n}\n"
    sevs = extract_skeleton(sw, "main.sw")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    assert sevs[0].kind == "imports" and any("Foo.bar" in e.event_id for e in sevs)

    # 3. Unreal Shader (.usf/.ush) — including uppercase INLINE macro qualifier (`rive_unreal_usf`)
    usf = '#include "/Engine/Common.ush"\nstruct FData {\n  float4 c;\n};\nINLINE float2x2 find_tangents(float2 p) {\n  return 0;\n}\nvoid MainCS() {\n  int x = 1;\n}\n'
    uevs = extract_skeleton(usf, "pass.usf")
    _assert_disjoint_invariants(uevs, len(usf.splitlines()))
    assert uevs[0].kind == "imports" and any("find_tangents" in e.event_id for e in uevs) and any("MainCS" in e.event_id for e in uevs)

    # 4. SDC / XDC (.sdc/.xdc)
    sdc = "create_clock -period 10.0 [get_ports clk]\nset_property PACKAGE_PIN E3 [get_ports clk]\n"
    devs = extract_skeleton(sdc, "timing.xdc")
    _assert_disjoint_invariants(devs, len(sdc.splitlines()))
    assert any("create_clock" in e.event_id for e in devs) and any("set_property" in e.event_id for e in devs)

    # 5. RON (.ron)
    ron = '(\n  title: "Demo",\n  vsync: true,\n)\n'
    revs = extract_skeleton(ron, "scene.ron")
    _assert_disjoint_invariants(revs, len(ron.splitlines()))
    assert any("root.title" in e.event_id for e in revs) and any("root.vsync" in e.event_id for e in revs)


def test_tier47_vbscript_autoit_leo_huff_ebnf_extractors() -> None:
    # 1. VBScript (.vbs)
    vbs = "Option Explicit\nClass Calc\n  Public Function Add(a, b)\n    Add = a + b\n  End Function\nEnd Class\n"
    vevs = extract_skeleton(vbs, "app.vbs")
    _assert_disjoint_invariants(vevs, len(vbs.splitlines()))
    assert vevs[0].kind == "imports" and any("Calc.Add" in e.event_id for e in vevs)

    # 2. AutoIt (.au3)
    au3 = "#include <MsgBoxConstants.au3>\nFunc _Run($x)\n  Return $x\nEndFunc\n"
    aevs = extract_skeleton(au3, "win.au3")
    _assert_disjoint_invariants(aevs, len(au3.splitlines()))
    assert aevs[0].kind == "imports" and any("_Run" in e.event_id for e in aevs)

    # 3. Leo / Aleo (.leo)
    leo = "import credits.aleo;\nprogram tok.aleo {\n  transition mint(a: u64) -> u64 {\n    return a;\n  }\n}\n"
    levs = extract_skeleton(leo, "tok.leo")
    _assert_disjoint_invariants(levs, len(leo.splitlines()))
    assert levs[0].kind == "imports" and any("tok.aleo.mint" in e.event_id for e in levs)

    # 4. Huff (.huff)
    huff = '#include "./u.huff"\n#define macro MAIN() = takes (0) returns (0) {\n  0x00 calldataload\n}\n'
    hevs = extract_skeleton(huff, "erc.huff")
    _assert_disjoint_invariants(hevs, len(huff.splitlines()))
    assert hevs[0].kind == "imports" and any("MAIN" in e.event_id for e in hevs)

    # 5. EBNF / ABNF (.ebnf/.abnf)
    ebnf = "; HTTP\nrequest-line = method SP target CRLF\nmethod = token\n"
    eevs = extract_skeleton(ebnf, "http.abnf")
    _assert_disjoint_invariants(eevs, len(ebnf.splitlines()))
    assert any("request-line" in e.event_id for e in eevs) and any("method" in e.event_id for e in eevs)


def test_tier48_reasonml_gcode_sed_texinfo_bc_extractors() -> None:
    # 1. ReasonML (.re/.rei)
    re_src = "open Belt;\ntype point = {x: float, y: float};\nmodule Vec = {\n  let norm = (p) => sqrt(p.x *. p.x +. p.y *. p.y);\n};\nlet origin = {x: 0.0, y: 0.0};\n"
    revs = extract_skeleton(re_src, "vec.re")
    _assert_disjoint_invariants(revs, len(re_src.splitlines()))
    assert revs[0].kind == "imports" and any("Vec.norm" in e.event_id for e in revs)

    # 2. G-code (.gcode/.ngc)
    gc = "; Printer init\nG28\n;LAYER:0\nG1 X10 Y10 E0.5\nO100 sub\n  G0 Z5\nO100 endsub\n"
    gevs = extract_skeleton(gc, "part.gcode")
    _assert_disjoint_invariants(gevs, len(gc.splitlines()))
    assert any("LAYER" in e.event_id or "O100" in e.event_id for e in gevs)

    # 3. GNU sed (.sed)
    sed = "#!/usr/bin/sed -f\n:loop\ns/foo/bar/g\nt loop\n"
    sevs = extract_skeleton(sed, "xform.sed")
    _assert_disjoint_invariants(sevs, len(sed.splitlines()))
    assert any("loop" in e.event_id for e in sevs)

    # 4. GNU Texinfo (.texi)
    texi = "@setfilename demo.info\n@chapter Overview\nIntro text.\n@section Usage\nRun demo.\n@macro hi{}\nHello\n@end macro\n"
    tevs = extract_skeleton(texi, "demo.texi")
    _assert_disjoint_invariants(tevs, len(texi.splitlines()))
    assert any("Overview" in e.event_id for e in tevs) and any("Usage" in e.event_id for e in tevs)

    # 5. GNU bc (.bc) — including trailing top-level script after `define` (`gh_bc_lib_bc`)
    bc = "/* Math lib */\nscale = 20\ndefine fib(n) {\n  if (n <= 1) return n;\n  return fib(n-1) + fib(n-2);\n}\nfib(10)\n"
    bevs = extract_skeleton(bc, "math.bc")
    _assert_disjoint_invariants(bevs, len(bc.splitlines()))
    assert any("fib" in e.event_id for e in bevs) and any("bc_main" in e.event_id for e in bevs)


def test_tier49_ispc_futhark_vcl_gn_boogie_extractors() -> None:
    # 1. Intel ISPC (.ispc)
    ispc = '#include "m.isph"\nstruct Ray { float<3> o; };\nexport void trace(uniform int n) {\n  foreach (i = 0 ... n) {}\n}\n'
    ievs = extract_skeleton(ispc, "trace.ispc")
    _assert_disjoint_invariants(ievs, len(ispc.splitlines()))
    assert ievs[0].kind == "imports" and any("trace" in e.event_id for e in ievs)

    # 2. Futhark (.fut)
    fut = 'import "lib"\nmodule R = {\n  type t = f32\n  def add (x: f32) = x\n}\nentry main (x: f32) = R.add x\n'
    fevs = extract_skeleton(fut, "ops.fut")
    _assert_disjoint_invariants(fevs, len(fut.splitlines()))
    assert fevs[0].kind == "imports" and any("R.add" in e.event_id for e in fevs) and any("main" in e.event_id for e in fevs)

    # 3. Varnish VCL (.vcl)
    vcl = 'vcl 4.1;\nbackend origin { .host = "127.0.0.1"; }\nsub vcl_recv {\n  return (synth(200, {"{ok}"}));\n}\n'
    vevs = extract_skeleton(vcl, "default.vcl")
    _assert_disjoint_invariants(vevs, len(vcl.splitlines()))
    assert vevs[0].kind == "imports" and any("vcl_recv" in e.event_id for e in vevs)

    # 4. GN Build (.gn/.gni)
    gn = 'import("//b.gni")\ndeclare_args() { x = true }\nsource_set("core") {\n  sources = [ "a.cc" ]\n}\n'
    gevs = extract_skeleton(gn, "BUILD.gn")
    _assert_disjoint_invariants(gevs, len(gn.splitlines()))
    assert gevs[0].kind == "imports" and any("source_set:core" in e.event_id for e in gevs)

    # 5. Boogie (.bpl) — including datatype, CIVL `pure procedure`, and SMT `{trigger}` inside `axiom`
    bpl = (
        "datatype Node<T> { Node(val: T) }\n"
        "axiom (forall<T> x: T :: {f(x)}\n  f(x) == x);\n"
        "pure procedure Bump(x: int) returns (r: int)\n"
        "  requires x >= 0;\n  ensures r > x;\n{\n  r := x + 1;\n}\n"
    )
    bevs = extract_skeleton(bpl, "v.bpl")
    _assert_disjoint_invariants(bevs, len(bpl.splitlines()))
    assert any("Node" in e.event_id for e in bevs) and any("Bump" in e.event_id for e in bevs)
    ax = [e for e in bevs if "axiom" in e.event_id][0]
    assert ax.end_line == 3, f"Boogie SMT trigger truncated axiom: {ax}"

    # 6. TS barrel re-exports + top-level script fallback (`react_fabric_ts`, `wudooh_ts`)
    ts_barrel = "export { default as Foo } from './Foo'\nexport type { Bar } from './Bar'\n"
    tbevs = extract_skeleton(ts_barrel, "index.ts")
    _assert_disjoint_invariants(tbevs, len(ts_barrel.splitlines()))
    assert tbevs and tbevs[0].kind == "imports"
    ts_scr = "let n = 1;\nsetInterval(() => { n += 1; }, 100);\n"
    tsevs = extract_skeleton(ts_scr, "run.ts")
    _assert_disjoint_invariants(tsevs, len(ts_scr.splitlines()))
    assert tsevs and tsevs[0].event_id.endswith("__script__")


def test_tier50_cadence_renpy_pddl_bpftrace_sail_extractors() -> None:
    # 1. Cadence / Flow (.cdc)
    cdc = "import FT from 0x01\naccess(all) contract App {\n  access(all) fun ping(): Int { return 1 }\n}\n"
    cevs = extract_skeleton(cdc, "App.cdc")
    _assert_disjoint_invariants(cevs, len(cdc.splitlines()))
    assert cevs[0].kind == "imports" and any("App.ping" in e.event_id for e in cevs)

    # 2. Ren'Py (.rpy)
    rpy = 'define e = Character("E")\ninit python:\n    def boost(x):\n        return x + 1\nlabel start:\n    e "hi"\n'
    revs = extract_skeleton(rpy, "s.rpy")
    _assert_disjoint_invariants(revs, len(rpy.splitlines()))
    assert any("init_python.boost" in e.event_id for e in revs) and any("label:start" in e.event_id for e in revs)

    # 3. PDDL (.pddl)
    pddl = "(define (domain d)\n  (:requirements :strips)\n  (:action go\n    :parameters (?x)\n    :effect (at ?x)\n  )\n)\n"
    pevs = extract_skeleton(pddl, "d.pddl")
    _assert_disjoint_invariants(pevs, len(pddl.splitlines()))
    assert any("action:go" in e.event_id for e in pevs)

    # 4. bpftrace (.bt)
    bt = '#include <linux/sched.h>\nBEGIN { printf("go"); }\nkprobe:do_sys_open { @c = count(); }\n'
    bevs = extract_skeleton(bt, "t.bt")
    _assert_disjoint_invariants(bevs, len(bt.splitlines()))
    assert bevs[0].kind == "imports" and any("kprobe:do_sys_open" in e.event_id for e in bevs)

    # 5. Sail ISA (.sail) — including `private function` (`sail_riscv_isa_sail`)
    sail = "default Order dec\ntype xlen = bits(64)\nval add : (xlen, xlen) -> xlen\nprivate function add(a, b) = {\n  let t = a + b;\n  t\n}\nunion clause ast = ADDI : bits(12)\n"
    sevs = extract_skeleton(sail, "isa.sail")
    _assert_disjoint_invariants(sevs, len(sail.splitlines()))
    assert sevs[0].kind == "imports" and any("add" in e.event_id for e in sevs) and any("ast" in e.event_id for e in sevs)
    assert not any("::t" in e.event_id for e in sevs)


def test_tier51_applescript_firrtl_nusmv_systemtap_clingo_extractors() -> None:
    # 1. AppleScript (.applescript)
    as_src = 'use AppleScript version "2.4"\non greet(x)\n  return x\nend greet\n'
    aevs = extract_skeleton(as_src, "h.applescript")
    _assert_disjoint_invariants(aevs, len(as_src.splitlines()))
    assert aevs[0].kind == "imports" and any("greet" in e.event_id for e in aevs)

    # 2. FIRRTL (.fir) — including >120L module split with blank line after ports (`treadle_fir`)
    fir = "FIRRTL version 3.3.0\ncircuit Top :\n  module Adder :\n    input a : UInt<8>\n    output y : UInt<8>\n\n" + "".join(f"    node n{i} = a\n" for i in range(130))
    fevs = extract_skeleton(fir, "top.fir")
    _assert_disjoint_invariants(fevs, len(fir.splitlines()))
    assert any("Adder" in e.event_id for e in fevs) and any("Adder.body" in e.event_id for e in fevs)

    # 3. NuSMV (.smv)
    smv = "MODULE main\nVAR\n  s : boolean;\nASSIGN\n  init(s) := FALSE;\nCTLSPEC AG s\n"
    sevs = extract_skeleton(smv, "m.smv")
    _assert_disjoint_invariants(sevs, len(smv.splitlines()))
    assert any("main.VAR" in e.event_id for e in sevs) and any("main.CTLSPEC" in e.event_id for e in sevs)

    # 4. SystemTap (.stap/.stp)
    stp = 'global cnt\nfunction f(x:long) { return x }\nprobe syscall.read { cnt <<< 1 }\n'
    tevs = extract_skeleton(stp, "io.stp")
    _assert_disjoint_invariants(tevs, len(stp.splitlines()))
    assert any("f" in e.event_id for e in tevs) and any("probe:syscall.read" in e.event_id for e in tevs)

    # 5. Clingo ASP (.lp)
    lp = "#const k = 3.\ncolor(1..k).\n:- edge(U, V), assign(U, C), assign(V, C).\n#show assign/2.\n"
    cevs = extract_skeleton(lp, "c.lp")
    _assert_disjoint_invariants(cevs, len(lp.splitlines()))
    assert any("#const" in e.event_id for e in cevs) and any("color" in e.event_id for e in cevs)


def test_tier52_sas_stata_postscript_ninja_povray_extractors() -> None:
    # 1. SAS (.sas)
    sas = 'libname raw "/d";\n%macro fit(ds);\n  proc reg data=&ds;\n  run;\n%mend;\ndata out;\n  set raw.a;\nrun;\n'
    sevs = extract_skeleton(sas, "m.sas")
    _assert_disjoint_invariants(sevs, len(sas.splitlines()))
    assert sevs[0].kind == "imports" and any("fit" in e.event_id for e in sevs) and any("data:out" in e.event_id for e in sevs)

    # 2. Stata (.ado)
    ado = "program define myreg\n  reg y x\nend\nmata:\nreal scalar f(real scalar x) { return(x) }\nend\n"
    aevs = extract_skeleton(ado, "myreg.ado")
    _assert_disjoint_invariants(aevs, len(ado.splitlines()))
    assert any("myreg" in e.event_id for e in aevs) and any("mata" in e.event_id for e in aevs)

    # 3. PostScript (.ps) — including next-line `{` proc body and trailing page body (`afdko_ps`, `bwipp_barcode_ps`)
    ps = "%!PS-Adobe-3.0\n/prt\n{ 0 0 moveto } bind def\n72 72 translate prt showpage\n"
    pevs = extract_skeleton(ps, "c.ps")
    _assert_disjoint_invariants(pevs, len(ps.splitlines()))
    assert any("prt" in e.event_id for e in pevs) and any("ps_body" in e.event_id for e in pevs)

    # 3b. LuaLS EmmyLua annotation-only file fallback (`wf_nvim_lua`)
    lua_types = '---@alias WFTheme "a"|"b"\n---@class WFKeymaps\n---@field escape string\n'
    levs = extract_skeleton(lua_types, "types.lua")
    _assert_disjoint_invariants(levs, len(lua_types.splitlines()))
    assert levs and levs[0].kind == "doc"

    # 4. Ninja Build (.ninja)
    nj = "ninja_required_version = 1.8\nrule cc\n  command = clang -c $in -o $out\nbuild a.o: cc a.c\n"
    nevs = extract_skeleton(nj, "build.ninja")
    _assert_disjoint_invariants(nevs, len(nj.splitlines()))
    assert nevs[0].kind == "imports" and any("rule:cc" in e.event_id for e in nevs) and any("build:a.o" in e.event_id for e in nevs)

    # 5. POV-Ray (.pov)
    pov = '#version 3.7;\n#declare R = 1;\n#macro Orb(P)\n  sphere { P, R }\n#end\ncamera { location <0,0,-5> }\n'
    vevs = extract_skeleton(pov, "s.pov")
    _assert_disjoint_invariants(vevs, len(pov.splitlines()))
    assert vevs[0].kind == "imports" and any("Orb" in e.event_id for e in vevs) and any("camera" in e.event_id for e in vevs)


def test_tier53_spice_selinux_asl_cfengine_roff_extractors() -> None:
    # 1. SPICE (.sp/.cir) — including top-level circuit element cards (`rspice_sp`)
    sp = '* Title\n.include "sky130.lib"\n.subckt inv in out\n  Mn out in 0 0 nfet\n.ends inv\nV1 1 0 SIN(0 1 1k)\nR1 1 0 1k\n.tran 1n 100n\n'
    spevs = extract_skeleton(sp, "inv.sp")
    _assert_disjoint_invariants(spevs, len(sp.splitlines()))
    assert spevs[0].kind == "imports" and any("inv" in e.event_id for e in spevs) and any("netlist" in e.event_id for e in spevs)

    # 1b. Laravel Blade `.blade.php` structured extraction (`tweety_php` / Wave 229 Core Heal #15)
    blade = "<x-master>\n  <form method='POST'>@csrf</form>\n</x-master>\n"
    bevs = extract_skeleton(blade, "login.blade.php")
    _assert_disjoint_invariants(bevs, len(blade.splitlines()))
    assert bevs and "blade:x-master" in bevs[0].event_id and bevs[0].start_line == 1 and bevs[0].end_line == 3

    # 2. SELinux TE (.te)
    te = "policy_module(app, 1.0)\ntype app_t;\nallow app_t self:process fork;\n"
    tevs = extract_skeleton(te, "app.te")
    _assert_disjoint_invariants(tevs, len(te.splitlines()))
    assert any("type:app_t" in e.event_id for e in tevs) and any("allow:app_t" in e.event_id for e in tevs)

    # 3. ACPI / ARM ASL (.asl)
    asl = 'DefinitionBlock ("", "DSDT", 2, "OEM", "B", 1)\n{\n  Device (PCI0)\n  {\n    Name (_HID, "PNP0A08")\n    Method (_STA, 0) { Return (0x0F) }\n  }\n}\n'
    aevs = extract_skeleton(asl, "dsdt.asl")
    _assert_disjoint_invariants(aevs, len(asl.splitlines()))
    assert any("DSDT" in e.event_id for e in aevs) and any("Method:_STA" in e.event_id for e in aevs)

    # 4. CFEngine (.cf)
    cf = 'bundle agent main {\n  reports:\n    "ok";\n}\nbody perms p { mode => "644"; }\n'
    cevs = extract_skeleton(cf, "p.cf")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert any("agent:main" in e.event_id for e in cevs) and any("perms:p" in e.event_id for e in cevs)

    # 5. Groff / Troff (.man/.roff)
    man = '.TH PRISM 1\n.SH NAME\nprism\n.de M\n.B \\$1\n..\n'
    mevs = extract_skeleton(man, "prism.man")
    _assert_disjoint_invariants(mevs, len(man.splitlines()))
    assert any("NAME" in e.event_id for e in mevs) and any("::M" in e.event_id for e in mevs)


def test_tier54_salt_kicad_xcconfig_zon_bmethod_extractors() -> None:
    # 1. SaltStack SLS (.sls)
    sls = '{% from "m.jinja" import x %}\ninclude:\n  - a\npkg_install:\n  pkg.installed:\n    - name: git\n'
    sevs = extract_skeleton(sls, "init.sls")
    _assert_disjoint_invariants(sevs, len(sls.splitlines()))
    assert sevs[0].kind == "imports" and any("pkg_install" in e.event_id for e in sevs)

    # 2. KiCad (.kicad_sch/.kicad_pcb) including gr_curve/gr_line/text depth-1 forms
    kc = '(kicad_pcb (version 20221018)\n  (net 0 "")\n  (gr_line (start 0 0) (end 10 10))\n  (gr_curve (pts (xy 0 0) (xy 1 1)))\n  (footprint "R_0603"\n    (layer "F.Cu")\n  )\n)\n'
    kevs = extract_skeleton(kc, "b.kicad_pcb")
    _assert_disjoint_invariants(kevs, len(kc.splitlines()))
    assert any("footprint:R_0603" in e.event_id for e in kevs)
    assert any("net_group" in e.event_id or "gr_line_group" in e.event_id for e in kevs)
    ksch = '(kicad_sch\n  (version 20260306)\n  (text "Specs"\n    (at 10 20 0)\n  )\n)\n'
    ksevs = extract_skeleton(ksch, "ref.kicad_sch")
    _assert_disjoint_invariants(ksevs, len(ksch.splitlines()))
    assert any("text" in e.event_id or "version" in e.event_id for e in ksevs)

    # 3. Xcode (.xcconfig)
    xc = '#include "Base.xcconfig"\nSWIFT_VERSION = 5.9\n'
    xevs = extract_skeleton(xc, "R.xcconfig")
    _assert_disjoint_invariants(xevs, len(xc.splitlines()))
    assert xevs[0].kind == "imports" and any("SWIFT_VERSION" in e.event_id for e in xevs)

    # 4. Zig ZON (.zon)
    zon = '.{\n  .name = "prism",\n  .dependencies = .{\n    .a = .{ .url = "u" },\n  },\n}\n'
    zevs = extract_skeleton(zon, "build.zig.zon")
    _assert_disjoint_invariants(zevs, len(zon.splitlines()))
    assert any("zon_root.name" in e.event_id for e in zevs) and any("zon_root.dependencies" in e.event_id for e in zevs)

    # 5. B-Method (.mch/.ref/.imp)
    bm = "MACHINE Cnt\nVARIABLES x\nINVARIANT x : NAT\nOPERATIONS\n  inc = BEGIN x := x + 1 END\nEND\n"
    bevs = extract_skeleton(bm, "Cnt.mch")
    _assert_disjoint_invariants(bevs, len(bm.splitlines()))
    assert any("Cnt.INVARIANT" in e.event_id for e in bevs) and any("Cnt.OPERATIONS" in e.event_id for e in bevs)


def test_tier55_sparql_turtle_cypher_prql_systemd_extractors() -> None:
    # 1. SPARQL (.rq/.sparql)
    rq = "PREFIX ex: <http://example.org/>\nSELECT ?s ?p WHERE {\n  ?s ex:rel ?p .\n}\n"
    revs = extract_skeleton(rq, "q.rq")
    _assert_disjoint_invariants(revs, len(rq.splitlines()))
    assert revs[0].kind == "imports" and any("SELECT" in e.event_id.upper() or "select" in e.event_id.lower() for e in revs)

    # 2. RDF Turtle (.ttl)
    ttl = "@prefix ex: <http://example.org/> .\nex:Person a owl:Class ;\n  rdfs:label \"Person\" .\n"
    tevs = extract_skeleton(ttl, "onto.ttl")
    _assert_disjoint_invariants(tevs, len(ttl.splitlines()))
    assert tevs[0].kind == "imports" and len(tevs) >= 2

    # 3. Cypher / CQL (.cypher/.cql)
    cyp = "MATCH (n:Person)-[:KNOWS]->(m)\nRETURN n.name, m.name;\nCREATE INDEX idx_name FOR (n:Person) ON (n.name);\n"
    cevs = extract_skeleton(cyp, "graph.cypher")
    _assert_disjoint_invariants(cevs, len(cyp.splitlines()))
    assert len(cevs) >= 2

    # 4. PRQL (.prql)
    prql = "prql target:sql.postgres\nlet avg_sal = func x -> average x\nfrom employees\nfilter dept == 'eng'\nselect {name, salary}\n"
    pevs = extract_skeleton(prql, "q.prql")
    _assert_disjoint_invariants(pevs, len(prql.splitlines()))
    assert len(pevs) >= 2

    # 5. Systemd Units (.service/.timer/.socket)
    svc = "[Unit]\nDescription=Demo\n\n[Service]\nExecStart=/usr/bin/demo\n\n[Install]\nWantedBy=multi-user.target\n"
    sevs = extract_skeleton(svc, "demo.service")
    _assert_disjoint_invariants(sevs, len(svc.splitlines()))
    assert len(sevs) == 3 and any("Service" in e.event_id for e in sevs)

    # Wave 61 regressions: imperative shell script & package-global Perl hash file
    sh_imp = "cat > /tmp/x << 'EOF'\necho hi\nEOF\n"
    she = extract_skeleton(sh_imp, "uninstall.sh")
    _assert_disjoint_invariants(she, len(sh_imp.splitlines()))
    assert len(she) >= 1 and any("sh_main" in e.event_id for e in she)

    pl_hash = "%dbx = (\n  driver => 'Pg',\n);\n"
    ple = extract_skeleton(pl_hash, "dbx_Pg.pl")
    _assert_disjoint_invariants(ple, len(pl_hash.splitlines()))
    assert len(ple) >= 1 and any("pl_main" in e.event_id for e in ple)


def test_tier56_vimscript_prisma_pkl_automake_usda_extractors() -> None:
    # 1. Vimscript (.vim)
    vim = '" Plugin\nlet g:x = 1\nfunction! s:Run() abort\n  return 1\nendfunction\nexport class Box\n  def Get(): number\n    return 1\n  enddef\nendclass\n'
    vevs = extract_skeleton(vim, "demo.vim")
    _assert_disjoint_invariants(vevs, len(vim.splitlines()))
    assert any("s_Run" in e.event_id for e in vevs) and any("Box.Get" in e.event_id for e in vevs)

    # 2. Prisma (.prisma)
    pr = 'datasource db {\n  provider = "postgresql"\n}\nmodel User {\n  id Int @id\n}\nenum Role {\n  USER\n}\n'
    prevs = extract_skeleton(pr, "schema.prisma")
    _assert_disjoint_invariants(prevs, len(pr.splitlines()))
    assert any("model_User" in e.event_id for e in prevs) and any("enum_Role" in e.event_id for e in prevs)

    # 3. Apple Pkl (.pkl) including multiline union typealias & `#"""..."""#` raw strings
    pkl = 'module App\nimport "a.pkl"\ntypealias TZ =\n  "UTC"\n  | "PST"\nclass Srv {\n  function port(): Int = 80\n}\nlocal pat = Regex(\n  #"""\n  (a|b)\n  """#\n)\nprod: Srv = new {\n  x = 1\n}\n'
    kevs = extract_skeleton(pkl, "App.pkl")
    _assert_disjoint_invariants(kevs, len(pkl.splitlines()))
    assert any("Srv.port" in e.event_id for e in kevs) and any("TZ" in e.event_id and e.end_line == 5 for e in kevs)
    assert any("pat" in e.event_id and e.end_line == 13 for e in kevs)

    # 4. GNU Automake (.am)
    am = 'include common.mk\nbin_PROGRAMS = app\nif TLS\napp_SOURCES = a.c\nendif\ncheck: app\n\t./app\n'
    aevs = extract_skeleton(am, "Makefile.am")
    _assert_disjoint_invariants(aevs, len(am.splitlines()))
    assert aevs[0].kind == "imports" and any("rule_check" in e.event_id for e in aevs)

    # 5. Pixar OpenUSD ASCII (.usda)
    usda = '#usda 1.0\n(\n  defaultPrim = "W"\n)\ndef Xform "W" {\n  def Mesh "M" {\n    int x = 1\n  }\n}\n'
    uevs = extract_skeleton(usda, "scene.usda")
    _assert_disjoint_invariants(uevs, len(usda.splitlines()))
    assert any("usda_layer" in e.event_id for e in uevs) and any("Xform_W" in e.event_id for e in uevs)


def test_tier57_gettext_fluent_ini_plist_nginx_extractors() -> None:
    # 1. GNU Gettext PO (.po/.pot)
    po = '# hdr\nmsgid ""\nmsgstr "Language: en\\n"\n\nmsgid "Hi"\nmsgstr "Hi"\n'
    pevs = extract_skeleton(po, "en.po")
    _assert_disjoint_invariants(pevs, len(po.splitlines()))
    assert pevs[0].kind == "imports" and len(pevs) >= 2

    # 2. Mozilla Fluent (.ftl)
    ftl = "-brand = Prism\nwelcome = Hello { -brand }\n    .tip = Go\n"
    fevs = extract_skeleton(ftl, "app.ftl")
    _assert_disjoint_invariants(fevs, len(ftl.splitlines()))
    assert any("brand" in e.event_id for e in fevs) and any("welcome" in e.event_id for e in fevs)

    # 3. INI / CFG (.ini/.cfg)
    ini = "[metadata]\nname = prism\n\n[options]\nzip_safe = False\n"
    ievs = extract_skeleton(ini, "setup.cfg")
    _assert_disjoint_invariants(ievs, len(ini.splitlines()))
    assert len(ievs) == 2 and any("metadata" in e.event_id for e in ievs)

    # 4. Apple Plist / Xcode PBXProj (.plist/.pbxproj)
    pl = '<?xml version="1.0"?>\n<plist version="1.0">\n<dict>\n  <key>CFBundleName</key>\n  <string>Prism</string>\n</dict>\n</plist>\n'
    plevs = extract_skeleton(pl, "Info.plist")
    _assert_disjoint_invariants(plevs, len(pl.splitlines()))
    assert any("CFBundleName" in e.event_id for e in plevs)
    pbx = "// !$*UTF8*$!\n{\n/* Begin PBXBuildFile section */\n  A1 = {};\n/* End PBXBuildFile section */\n}\n"
    pbevs = extract_skeleton(pbx, "project.pbxproj")
    _assert_disjoint_invariants(pbevs, len(pbx.splitlines()))
    assert any("PBXBuildFile" in e.event_id for e in pbevs)

    # 5. Nginx (.nginx)
    ngx = "worker_processes auto;\nhttp {\n  upstream api {\n    server 127.0.0.1:8080;\n  }\n  server {\n    listen 80;\n  }\n}\n"
    nevs = extract_skeleton(ngx, "site.nginx")
    _assert_disjoint_invariants(nevs, len(ngx.splitlines()))
    assert any("http.upstream_api" in e.event_id for e in nevs) and any("http.server" in e.event_id for e in nevs)


def test_tier58_desktop_winreg_bazel_hxml_msbuild_extractors() -> None:
    # 1. Freedesktop (.desktop)
    dsk = "[Desktop Entry]\nName=Prism\n\n[Desktop Action New]\nName=New\n"
    devs = extract_skeleton(dsk, "prism.desktop")
    _assert_disjoint_invariants(devs, len(dsk.splitlines()))
    assert len(devs) == 2 and any("Desktop_Entry" in e.event_id for e in devs)

    # 2. Windows Registry (.reg)
    reg = 'Windows Registry Editor Version 5.00\n\n[HKEY_CURRENT_USER\\Software\\Prism]\n"On"=dword:1\n'
    revs = extract_skeleton(reg, "tweak.reg")
    _assert_disjoint_invariants(revs, len(reg.splitlines()))
    assert revs[0].kind == "imports" and any("Prism" in e.event_id for e in revs)

    # 3. Bazel (.bazel)
    bzl = 'load("@rules_cc//cc:defs.bzl", "cc_library")\ncc_library(\n  name = "core",\n  srcs = ["a.cc"],\n)\n'
    bevs = extract_skeleton(bzl, "BUILD.bazel")
    _assert_disjoint_invariants(bevs, len(bzl.splitlines()))
    assert bevs[0].kind == "imports" and any("cc_library:core" in e.event_id for e in bevs)

    # 4. Haxe Build (.hxml)
    hx = "-cp src\n--each\n--next\n-js out.js\n"
    hevs = extract_skeleton(hx, "build.hxml")
    _assert_disjoint_invariants(hevs, len(hx.splitlines()))
    assert len(hevs) >= 2

    # 5. MSBuild XML (.csproj/.props/.targets)
    msb = '<Project Sdk="Microsoft.NET.Sdk">\n  <Import Project="Base.props" />\n  <PropertyGroup>\n    <TargetFramework>net8.0</TargetFramework>\n  </PropertyGroup>\n  <Target Name="Post">\n    <Message Text="ok" />\n  </Target>\n</Project>\n'
    mevs = extract_skeleton(msb, "App.csproj")
    _assert_disjoint_invariants(mevs, len(msb.splitlines()))
    assert mevs[0].kind == "imports" and any("Target:Post" in e.event_id for e in mevs)

    # Wave 64 regressions: Rust `//!` doc-only file & Julia callable-struct functor `function (obj::Type)(...)`
    rs_doc = "//! # Example\n//! ```\n//! fn x() {}\n//! ```\n"
    rde = extract_skeleton(rs_doc, "example.rs")
    _assert_disjoint_invariants(rde, len(rs_doc.splitlines()))
    assert len(rde) == 1 and rde[0].kind == "doc"

    jl_functor = "function (imp::ImplicitFunction)(x::AbstractArray)\n    return imp.solver(x)\nend\n"
    jfe = extract_skeleton(jl_functor, "callable.jl")
    _assert_disjoint_invariants(jfe, len(jl_functor.splitlines()))
    assert len(jfe) == 1 and "ImplicitFunction" in jfe[0].event_id


def test_tier59_svg_patch_sln_csh_qmake_extractors() -> None:
    # 1. SVG (.svg)
    svg = '<svg>\n  <defs>\n    <linearGradient id="g"/>\n  </defs>\n  <g id="main">\n    <path d="M0 0"/>\n  </g>\n</svg>\n'
    sevs = extract_skeleton(svg, "icon.svg")
    _assert_disjoint_invariants(sevs, len(svg.splitlines()))
    assert any("defs" in e.event_id for e in sevs) and any("g:main" in e.event_id for e in sevs)

    # 2. Unified Diff / Patch (.patch/.diff)
    pat = "From 1\ndiff --git a/a.c b/a.c\n@@ -1 +1 @@\n-old\n+new\n"
    pevs = extract_skeleton(pat, "fix.patch")
    _assert_disjoint_invariants(pevs, len(pat.splitlines()))
    assert any("diff:a.c" in e.event_id for e in pevs)

    # 3. Visual Studio Solution (.sln)
    sln = 'Microsoft Visual Studio Solution File\nProject("{1}") = "Core", "Core.csproj", "{2}"\nEndProject\nGlobalSection(Cfg) = pre\nEndGlobalSection\n'
    levs = extract_skeleton(sln, "App.sln")
    _assert_disjoint_invariants(levs, len(sln.splitlines()))
    assert any("Project:Core" in e.event_id for e in levs)

    # 4. C-Shell / KornShell (.csh/.tcsh/.ksh)
    ksh = 'source env.ksh\nfunction run {\n  echo ok\n}\nalias ll "ls -la"\n'
    kevs = extract_skeleton(ksh, "run.ksh")
    _assert_disjoint_invariants(kevs, len(ksh.splitlines()))
    assert kevs[0].kind == "imports" and any("run" in e.event_id for e in kevs)

    # 5. Qt QMake (.pri/.qmake)
    pri = "include(base.pri)\nSOURCES += a.cpp\ndefineTest(chk) {\n  return(true)\n}\nunix {\n  LIBS += -lm\n}\n"
    qevs = extract_skeleton(pri, "core.pri")
    _assert_disjoint_invariants(qevs, len(pri.splitlines()))
    assert qevs[0].kind == "imports" and any("chk" in e.event_id for e in qevs)


def test_tier60_podspec_subtitles_pod_latex_tptp_extractors() -> None:
    # 1. CocoaPods Podspec (.podspec)
    ps = 'Pod::Spec.new do |s|\n  s.name = "Demo"\n  s.subspec "Core" do |ss|\n    ss.source_files = "Core/*"\n  end\nend\n'
    pevs = extract_skeleton(ps, "Demo.podspec")
    _assert_disjoint_invariants(pevs, len(ps.splitlines()))
    assert any("PodSpec.subspec:Core" in e.event_id for e in pevs)

    # 2. WebVTT / SubRip (.vtt/.srt)
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHi\n"
    vevs = extract_skeleton(vtt, "demo.vtt")
    _assert_disjoint_invariants(vevs, len(vtt.splitlines()))
    assert vevs[0].kind == "imports" and len(vevs) >= 2

    # 3. Perl POD (.pod)
    pod = "=head1 NAME\n\nPrism\n\n=head2 API\n\nrun()\n"
    odevs = extract_skeleton(pod, "Doc.pod")
    _assert_disjoint_invariants(odevs, len(pod.splitlines()))
    assert any("NAME" in e.event_id for e in odevs) and any("API" in e.event_id for e in odevs)

    # 4. LaTeX2e / LaTeX3 expl3 Package/Class (.sty/.cls)
    sty = "\\ProvidesExplPackage{prism}{2026}{1.0}{demo}\n\\tl_new:N \\l_prism_tl\n\\cs_new_protected:Npn \\prism_run:\n  {\n    \\tl_use:N \\l_prism_tl\n  }\n\\newcommand{\\foo}[1]{#1}\n"
    sevs = extract_skeleton(sty, "prism.sty")
    _assert_disjoint_invariants(sevs, len(sty.splitlines()))
    assert sevs[0].kind == "imports" and any("prism_run" in e.event_id and e.end_line == 6 for e in sevs) and any("foo" in e.event_id for e in sevs)

    # 5. TPTP ATP (.tptp/.ax)
    tptp = "include('grp.ax').\nfof(id, axiom, ![X]: f(X)=X).\nfof(g, conjecture, f(a)=a).\n"
    tevs = extract_skeleton(tptp, "grp.tptp")
    _assert_disjoint_invariants(tevs, len(tptp.splitlines()))
    assert tevs[0].kind == "imports" and any("fof:g" in e.event_id for e in tevs)


def test_tier61_lef_haproxy_razor_xliff_avsc_extractors() -> None:
    # 1. Silicon ASIC LEF/DEF (.lef/.def/.sdf)
    lef = "LAYER M1\n  TYPE ROUTING ;\nEND M1\nMACRO INV_X1\n  CLASS CORE ;\nEND INV_X1\n"
    levs = extract_skeleton(lef, "cells.lef")
    _assert_disjoint_invariants(levs, len(lef.splitlines()))
    assert any("MACRO:INV_X1" in e.event_id for e in levs)

    # 2. HAProxy / Caddy (.haproxy/.caddy) — including Go-templated blocks & @named matchers
    cad = "{{- range .Entries}}\n@custom_{{.Name}} host {{.Host}}\nhandle @custom_{{.Name}} {\n  reverse_proxy localhost:8080\n}\n{{- end}}\n"
    cevs = extract_skeleton(cad, "site.caddy")
    _assert_disjoint_invariants(cevs, len(cad.splitlines()))
    assert any("matcher:@custom_" in e.event_id for e in cevs) and any("handle" in e.event_id and e.end_line == 5 for e in cevs)

    # 3. ASP.NET Blazor / Razor (.razor/.cshtml)
    raz = '@page "/counter"\n@inject NavigationManager Nav\n<div class="box">Hi</div>\n@code {\n  private int count = 0;\n}\n'
    revs = extract_skeleton(raz, "Counter.razor")
    _assert_disjoint_invariants(revs, len(raz.splitlines()))
    assert revs[0].kind == "imports" and any("@code" in e.event_id for e in revs)

    # 4. XLIFF XML (.xliff)
    xlf = '<xliff version="1.2">\n  <file original="a.c">\n    <body></body>\n  </file>\n</xliff>\n'
    xevs = extract_skeleton(xlf, "es.xliff")
    _assert_disjoint_invariants(xevs, len(xlf.splitlines()))
    assert any("file:a.c" in e.event_id for e in xevs)

    # 5. Apache Avro Schema (.avsc)
    avsc = '{\n  "type": "record",\n  "name": "User",\n  "fields": [\n    {"name": "id", "type": "long"}\n  ]\n}\n'
    aevs = extract_skeleton(avsc, "user.avsc")
    _assert_disjoint_invariants(aevs, len(avsc.splitlines()))
    assert aevs[0].kind == "imports" and any("avro_fields" in e.event_id for e in aevs)


def test_tier62_owl_n3_ass_tmux_nuspec_extractors() -> None:
    # 1. OWL / RDF XML (.owl/.rdf) — both prefixed & default-xmlns unprefixed tags
    owl = '<?xml version="1.0"?>\n<rdf:RDF xmlns="http://www.w3.org/2002/07/owl#">\n  <Class rdf:about="#Person">\n    <rdfs:label>Person</rdfs:label>\n  </Class>\n</rdf:RDF>\n'
    oevs = extract_skeleton(owl, "onto.owl")
    _assert_disjoint_invariants(oevs, len(owl.splitlines()))
    assert oevs[0].kind == "imports" and any("Class:Person" in e.event_id for e in oevs)

    # 2. Notation3 (.n3) — IRI `#` fragments inside `<...>` & `"..."` plus `[` blank-node proofs
    n3 = '@prefix ex: <http://example.org/#>.\n[ a ex:Proof; ex:uri "http://ex/#x" ].\n{ ?x a ex:Man } => { ?x a ex:Mortal }.\n'
    nevs = extract_skeleton(n3, "logic.n3")
    _assert_disjoint_invariants(nevs, len(n3.splitlines()))
    assert nevs[0].kind == "imports" and len(nevs) == 3 and nevs[1].end_line == 2

    # 3. SubStation Alpha (.ass)
    ass = "[Script Info]\nTitle: Demo\n[V4+ Styles]\nStyle: Default,Arial,20\n[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,Hi\n"
    sevs = extract_skeleton(ass, "sub.ass")
    _assert_disjoint_invariants(sevs, len(ass.splitlines()))
    assert len(sevs) >= 3

    # 4. Tmux (.tmux)
    tmx = "set -g mouse on\nbind-key r source-file ~/.tmux.conf\n"
    tevs = extract_skeleton(tmx, "plugin.tmux")
    _assert_disjoint_invariants(tevs, len(tmx.splitlines()))
    assert len(tevs) >= 1

    # 5. NuGet Package Spec (.nuspec)
    nus = '<?xml version="1.0"?>\n<package>\n  <metadata>\n    <id>Demo</id>\n  </metadata>\n  <files>\n    <file src="a.dll" target="lib" />\n  </files>\n</package>\n'
    uevs = extract_skeleton(nus, "demo.nuspec")
    _assert_disjoint_invariants(uevs, len(nus.splitlines()))
    assert any("metadata" in e.event_id for e in uevs) and any("files" in e.event_id for e in uevs)


def test_tier63_historic_300_lang_extractors() -> None:
    # 1. Terraform Vars (.tfvars) — #297
    tfv = 'region = "us-west-2"\ncluster = {\n  nodes = 3\n}\n'
    tevs = extract_skeleton(tfv, "prod.tfvars")
    _assert_disjoint_invariants(tevs, len(tfv.splitlines()))
    assert any("cluster" in e.event_id for e in tevs)

    # 2. Apple Localizable Strings (.strings) — #298
    strs = '/* Greeting */\n"hello" = "Hello";\n"bye" = "Goodbye";\n'
    sevs = extract_skeleton(strs, "Localizable.strings")
    _assert_disjoint_invariants(sevs, len(strs.splitlines()))
    assert len(sevs) >= 1

    # 3. VS Native Project XML (.vcxproj/.fsproj/.vbproj) — #299
    vcx = '<Project>\n  <PropertyGroup Label="Globals">\n    <RootNamespace>App</RootNamespace>\n  </PropertyGroup>\n  <ItemGroup>\n    <ClCompile Include="main.cpp" />\n  </ItemGroup>\n</Project>\n'
    vevs = extract_skeleton(vcx, "app.vcxproj")
    _assert_disjoint_invariants(vevs, len(vcx.splitlines()))
    assert any("PropertyGroup" in e.event_id for e in vevs) and any("ItemGroup" in e.event_id for e in vevs)

    # 4. PlantUML Include (.iuml) — HISTORIC #300! (procedures + Allman-brace enum + diagram body)
    iuml = '!include "s.iuml"\nagent a\n!procedure $Person($alias, $label)\n  rectangle $label as $alias\n!endprocedure\nenum Chan\n{\n  Stable\n}\n'
    ievs = extract_skeleton(iuml, "C4.iuml")
    _assert_disjoint_invariants(ievs, len(iuml.splitlines()))
    assert any("Person" in e.event_id for e in ievs) and any("enum:Chan" in e.event_id for e in ievs) and any("diagram_body" in e.event_id for e in ievs)

    # 5. Yacc / Lex / BNF (.yacc/.lex/.bnf) — #301!
    bnf = "expr ::= term '+' expr | term\nterm ::= IDENT\n"
    bevs = extract_skeleton(bnf, "lang.bnf")
    _assert_disjoint_invariants(bevs, len(bnf.splitlines()))
    assert any("expr" in e.event_id for e in bevs)


def test_tier64_velocity_liberty_upf_docstrip_jsp_extractors() -> None:
    # 1. Apache Velocity (.vm/.vtl)
    vtl = '#parse("hdr.vm")\n#macro(row $x)\n  <tr>$x</tr>\n#end\n<div>ok</div>\n'
    vevs = extract_skeleton(vtl, "page.vm")
    _assert_disjoint_invariants(vevs, len(vtl.splitlines()))
    assert vevs[0].kind == "imports" and any("macro:row" in e.event_id for e in vevs)

    # 2. Synopsys Liberty Timing (.lib)
    lib = "library (sky130) {\n  delay_model : table_lookup;\n  cell (inv1) {\n    area : 3.5;\n  }\n}\n"
    levs = extract_skeleton(lib, "cells.lib")
    _assert_disjoint_invariants(levs, len(lib.splitlines()))
    assert any("library:sky130" in e.event_id for e in levs) and any("cell:inv1" in e.event_id for e in levs)

    # 3. IEEE 1801 UPF (.upf) — multiline `{ ... }` elements & indented continuations
    upf = "upf_version 2.1\ncreate_power_domain PD_TOP -elements {\n  u_core/alu\n}\nset_domain_supply_net PD_TOP -primary_power_net VDD\n                             -primary_ground_net VSS\n"
    uevs = extract_skeleton(upf, "chip.upf")
    _assert_disjoint_invariants(uevs, len(upf.splitlines()))
    assert any("PD_TOP" in e.event_id and e.end_line == 4 for e in uevs) and uevs[-1].end_line == 6

    # 3b. Finkel Lisp-syntax Haskell `.hs` fallback
    fnk = ";;; -*- mode: finkel -*-\n(defmodule Foo.Bar\n  (export main))\n(defn main [] (putStrLn \"hi\"))\n"
    fevs = extract_skeleton(fnk, "Repl.hs")
    _assert_disjoint_invariants(fevs, len(fnk.splitlines()))
    assert len(fevs) >= 1

    # 4. TeX DocStrip (.dtx/.ins)
    dtx = "% \\section{Impl}\n% \\begin{macro}{\\foo}\n\\newcommand{\\foo}[1]{#1}\n% \\end{macro}\n"
    devs = extract_skeleton(dtx, "pkg.dtx")
    _assert_disjoint_invariants(devs, len(dtx.splitlines()))
    assert any("macro:\\foo" in e.event_id for e in devs)

    # 5. Java Server Pages (.jsp)
    jsp = '<%@ page contentType="text/html" %>\n<%! int n = 0; %>\n<html><body>hi</body></html>\n'
    jevs = extract_skeleton(jsp, "index.jsp")
    _assert_disjoint_invariants(jevs, len(jsp.splitlines()))
    assert jevs[0].kind == "imports" and any("jsp_decl" in e.event_id for e in jevs)


def test_tier65_xaml_textproto_ragel_fea_vbnet_extractors() -> None:
    # 1. XAML / Avalonia (.xaml/.axaml)
    xaml = '<Window x:Class="App.Main">\n  <Style x:Key="Btn">\n    <Setter Property="Padding" Value="4"/>\n  </Style>\n</Window>\n'
    xevs = extract_skeleton(xaml, "Main.axaml")
    _assert_disjoint_invariants(xevs, len(xaml.splitlines()))
    assert any("Style:Btn" in e.event_id for e in xevs)

    # 2. TextProto / Prototxt (.textproto/.prototxt)
    tp = 'name: "resnet"\nlayer {\n  name: "conv1"\n  type: "Convolution"\n}\n'
    tevs = extract_skeleton(tp, "net.prototxt")
    _assert_disjoint_invariants(tevs, len(tp.splitlines()))
    assert any("layer:conv1" in e.event_id for e in tevs)

    # 3. Ragel (.rl)
    rl = "/* host */\n%%{\n  machine http_parser;\n  action mark { p = fpc; }\n  main := [a-z]+ @mark;\n}%%\n"
    revs = extract_skeleton(rl, "http.rl")
    _assert_disjoint_invariants(revs, len(rl.splitlines()))
    assert any("machine:http_parser" in e.event_id for e in revs) and any("action:mark" in e.event_id for e in revs)

    # 4. OpenType Feature File (.fea)
    fea = "languagesystem DFLT dflt;\n@vowels = [a e i o u];\nfeature liga {\n  sub f i by fi;\n} liga;\n"
    fevs = extract_skeleton(fea, "font.fea")
    _assert_disjoint_invariants(fevs, len(fea.splitlines()))
    assert fevs[0].kind == "imports" and any("feature:liga" in e.event_id for e in fevs)

    # 5. Visual Basic / VB.NET (.vb/.bas)
    vb = "Imports System\nModule Demo\n  Public Function Add(a As Integer) As Integer\n    Return a\n  End Function\nEnd Module\n"
    vevs = extract_skeleton(vb, "Demo.vb")
    _assert_disjoint_invariants(vevs, len(vb.splitlines()))
    assert vevs[0].kind == "imports" and any("Function:Add" in e.event_id for e in vevs)

    # 5b. Ruby comment-only & R Roxygen2 package-doc-only fallbacks
    rb_doc = "# auto-index\n# item1\n# item2\n"
    r_doc = "#' pkg: docs\n#' @docType package\n\"_PACKAGE\"\n"
    assert len(extract_skeleton(rb_doc, "idx.rb")) == 1 and len(extract_skeleton(r_doc, "pkg.R")) == 1


def test_tier66_q_apl_jcl_rpgle_qss_extractors() -> None:
    # 1. Q / kdb+ (.q/.k)
    q = "\\l util.q\n\\d .app\nvwap:{[p;v] (sum p*v) % sum v}\nN:100\n"
    qevs = extract_skeleton(q, "tick.q")
    _assert_disjoint_invariants(qevs, len(q.splitlines()))
    assert qevs[0].kind == "imports" and any("vwap" in e.event_id for e in qevs)

    # 2. APL / Dyalog (.apl/.dyalog)
    apl = ":Namespace Math\n  mean←{(+/⍵)÷≢⍵}\n:EndNamespace\n"
    aevs = extract_skeleton(apl, "math.dyalog")
    _assert_disjoint_invariants(aevs, len(apl.splitlines()))
    assert any("Namespace:Math" in e.event_id for e in aevs) and any("dfn:mean" in e.event_id for e in aevs)

    # 3. IBM Mainframe JCL (.jcl)
    jcl = "//MYJOB JOB (ACCT),CLASS=A\n//STEP1 EXEC PGM=IEFBR14\n//DD1 DD SYSOUT=*\n"
    jevs = extract_skeleton(jcl, "batch.jcl")
    _assert_disjoint_invariants(jevs, len(jcl.splitlines()))
    assert any("JOB:MYJOB" in e.event_id for e in jevs) and any("EXEC:STEP1" in e.event_id for e in jevs)

    # 4. IBM ILE RPG / RPGLE (.rpgle/.rpg)
    rpg = "ctl-opt dftactgrp(*no);\ndcl-ds cust_t qualified template;\n  id int(10);\nend-ds;\ndcl-proc calcTax;\n  return 0;\nend-proc;\n"
    revs = extract_skeleton(rpg, "tax.rpgle")
    _assert_disjoint_invariants(revs, len(rpg.splitlines()))
    assert any("dcl-ds:cust_t" in e.event_id for e in revs) and any("dcl-proc:calcTax" in e.event_id for e in revs)

    # 5. Qt Style Sheets (.qss)
    qss = "/* theme */\nQPushButton#ok:hover {\n  background: #333;\n}\n"
    sevs = extract_skeleton(qss, "dark.qss")
    _assert_disjoint_invariants(sevs, len(qss.splitlines()))
    assert any("QPushButton#ok:hover" in e.event_id for e in sevs)


def test_tier67_conf_editorconfig_resx_apple_ib_fpga_extractors() -> None:
    # 1. Apache / Unix Server Config (.conf/.htaccess)
    conf = "Include /etc/httpd/mods.conf\n<VirtualHost *:80>\n  ServerName demo\n</VirtualHost>\n"
    cevs = extract_skeleton(conf, "site.conf")
    _assert_disjoint_invariants(cevs, len(conf.splitlines()))
    assert cevs[0].kind == "imports" and any("VirtualHost" in e.event_id for e in cevs)

    # 2. EditorConfig (.editorconfig — bare dotfile basename!)
    ec = "root = true\n[*]\nindent_style = space\n[*.py]\nindent_size = 4\n"
    eevs = extract_skeleton(ec, ".editorconfig")
    _assert_disjoint_invariants(eevs, len(ec.splitlines()))
    assert eevs[0].kind == "imports" and any("glob:*.py" in e.event_id for e in eevs)

    # 3. .NET ResX XML (.resx)
    rx = '<root>\n  <resheader name="resmimetype"><value>text/microsoft-resx</value></resheader>\n  <data name="Hello"><value>Hi</value></data>\n</root>\n'
    revs = extract_skeleton(rx, "App.resx")
    _assert_disjoint_invariants(revs, len(rx.splitlines()))
    assert any("resheader" in e.event_id for e in revs) and any("data:Hello" in e.event_id for e in revs)

    # 4. Apple Interface Builder (.xib/.storyboard)
    xib = '<document type="com.apple.InterfaceBuilder3">\n  <dependencies/>\n  <scenes>\n    <scene sceneID="s1">\n      <viewController customClass="HomeVC"/>\n    </scene>\n  </scenes>\n</document>\n'
    xevs = extract_skeleton(xib, "Main.storyboard")
    _assert_disjoint_invariants(xevs, len(xib.splitlines()))
    assert any("viewController:HomeVC" in e.event_id for e in xevs)

    # 5. FPGA Constraints (.ucf/.qsf/.lpf) + leading banner header & Nim non-empty fallback
    qsf = '# Altera banner\n\nset_global_assignment -name FAMILY "Cyclone V"\nset_location_assignment PIN_A1 -to clk\n'
    fevs = extract_skeleton(qsf, "top.qsf")
    _assert_disjoint_invariants(fevs, len(qsf.splitlines()))
    assert fevs[0].kind == "doc" and fevs[1].kind == "imports" and len(fevs) == 3
    nim_fb = "MODULE IO;\n  proc OpenInput*;\n  BEGIN\n  END OpenInput;\nEND IO.\n"
    assert len(extract_skeleton(nim_fb, "IO.nim")) == 1


def test_tier68_aspx_gsp_slim_inf_font_extractors() -> None:
    # 1. ASP.NET WebForms (.aspx/.asp)
    aspx = '<%@ Page Language="C#" %>\n<asp:GridView ID="gv1" runat="server">\n</asp:GridView>\n<div>Hi</div>\n'
    aevs = extract_skeleton(aspx, "Default.aspx")
    _assert_disjoint_invariants(aevs, len(aspx.splitlines()))
    assert aevs[0].kind == "imports" and any("gv1" in e.event_id for e in aevs)

    # 2. Groovy Server Pages (.gsp)
    gsp = '<%@ page contentType="text/html" %>\n<g:form action="save">\n  <input name="x"/>\n</g:form>\n'
    gevs = extract_skeleton(gsp, "edit.gsp")
    _assert_disjoint_invariants(gevs, len(gsp.splitlines()))
    assert gevs[0].kind == "imports" and any("g:form" in e.event_id for e in gevs)

    # 3. Ruby Slim (.slim)
    slim = "doctype html\nhtml\n  body\n    h1 Hello\n- items.each do |i|\n  p= i\n"
    sevs = extract_skeleton(slim, "show.slim")
    _assert_disjoint_invariants(sevs, len(slim.splitlines()))
    assert sevs[0].kind == "imports" and len(sevs) >= 3

    # 4. Windows INF Driver Setup (.inf)
    inf = '[Version]\nSignature="$WINDOWS NT$"\n[Strings]\nProvider="Acme"\n'
    ievs = extract_skeleton(inf, "drv.inf")
    _assert_disjoint_invariants(ievs, len(inf.splitlines()))
    assert ievs[0].kind == "imports" and any("inf:Strings" in e.event_id for e in ievs)

    # 5. FontForge SFD / BDF (.sfd/.bdf)
    bdf = "STARTFONT 2.1\nFONT demo\nSTARTCHAR A\nENCODING 65\nENDCHAR\n"
    bevs = extract_skeleton(bdf, "font.bdf")
    _assert_disjoint_invariants(bevs, len(bdf.splitlines()))
    assert bevs[0].kind == "imports" and any("glyph:A" in e.event_id for e in bevs)


def test_tier69_kicad_gerber_vcd_arb_xbase_extractors() -> None:
    # 1. KiCad Footprint / Symbol Libraries (.kicad_mod/.kicad_sym)
    kmod = '(footprint "R_0603"\n  (layer "F.Cu")\n  (pad "1" smd rect (at -0.8 0))\n  (model "R_0603.step"\n    (offset (xyz 0 0 0))\n  )\n)\n'
    kevs = extract_skeleton(kmod, "R_0603.kicad_mod")
    _assert_disjoint_invariants(kevs, len(kmod.splitlines()))
    assert kevs[0].kind == "imports" and any("model:" in e.event_id for e in kevs)

    # 2. Gerber / Excellon (.gbr/.drl)
    gbr = "%FSLAX36Y36*%\n%MOMM*%\n%ADD10C,0.25*%\nD10*\nX1000Y2000D02*\nX3000Y2000D01*\nM02*\n"
    gevs = extract_skeleton(gbr, "board.gbr")
    _assert_disjoint_invariants(gevs, len(gbr.splitlines()))
    assert gevs[0].kind == "imports" and any("tool:D10" in e.event_id for e in gevs)

    # 3. Verilog VCD Waveforms (.vcd)
    vcd = "$timescale 1ns $end\n$scope module top $end\n$var wire 1 ! clk $end\n$upscope $end\n$enddefinitions $end\n#0\n0!\n#10\n1!\n"
    vevs = extract_skeleton(vcd, "wave.vcd")
    _assert_disjoint_invariants(vevs, len(vcd.splitlines()))
    assert vevs[0].kind == "imports" and any("scope:top" in e.event_id for e in vevs) and any("vcd_waveform" in e.event_id for e in vevs)

    # 4. Flutter ARB (.arb)
    arb = '{\n  "@@locale": "en",\n  "appTitle": "Demo",\n  "@appTitle": {\n    "description": "Main title"\n  }\n}\n'
    aevs = extract_skeleton(arb, "app_en.arb")
    _assert_disjoint_invariants(aevs, len(arb.splitlines()))
    assert aevs[0].kind == "imports" and any("arb:appTitle" in e.event_id for e in aevs)

    # 5. xBase / Harbour / Clipper (.prg/.ch)
    prg = '#include "hbclass.ch"\nCLASS TWindow\n  METHOD Show()\nENDCLASS\nFUNCTION Main()\n  RETURN NIL\n'
    pevs = extract_skeleton(prg, "main.prg")
    _assert_disjoint_invariants(pevs, len(prg.splitlines()))
    assert pevs[0].kind == "imports" and any("CLASS:TWindow" in e.event_id for e in pevs) and any("FUNCTION:Main" in e.event_id for e in pevs)


def test_tier70_properties_soong_ebuild_wavefront_nasm_extractors() -> None:
    # 1. Java Properties (.properties)
    props = "# Server\nserver.port=8080\nserver.host=0.0.0.0\ndb.url=jdbc:sqlite:a.db\n"
    pevs = extract_skeleton(props, "application.properties")
    _assert_disjoint_invariants(pevs, len(props.splitlines()))
    assert pevs[0].kind == "imports" and any("prop:server" in e.event_id for e in pevs) and any("prop:db" in e.event_id for e in pevs)

    # 2. Android Soong Blueprint (.bp)
    bp = 'package {\n  default_applicable_licenses: ["MIT"],\n}\ncc_library {\n  name: "libcore",\n  srcs: ["a.cpp"],\n}\n'
    bevs = extract_skeleton(bp, "Android.bp")
    _assert_disjoint_invariants(bevs, len(bp.splitlines()))
    assert bevs[0].kind == "imports" and any("cc_library:libcore" in e.event_id for e in bevs)

    # 3. Gentoo Ebuild / Arch PKGBUILD (.ebuild / PKGBUILD)
    eb = '# Copyright\nEAPI=8\ninherit cmake\nsrc_configure() {\n  cmake_src_configure\n}\n'
    eevs = extract_skeleton(eb, "demo-1.0.ebuild")
    _assert_disjoint_invariants(eevs, len(eb.splitlines()))
    assert eevs[0].kind == "imports" and any("phase:src_configure" in e.event_id for e in eevs)
    pkgevs = extract_skeleton("pkgname=demo\nbuild() {\n  make\n}\n", "PKGBUILD")
    _assert_disjoint_invariants(pkgevs, 4)
    assert any("phase:build" in e.event_id for e in pkgevs)

    # 4. Wavefront 3D (.obj/.mtl)
    obj = "mtllib cube.mtl\no Cube\nv 0 0 0\nv 1 0 0\nusemtl Red\nf 1 2 3\n"
    oevs = extract_skeleton(obj, "cube.obj")
    _assert_disjoint_invariants(oevs, len(obj.splitlines()))
    assert oevs[0].kind == "imports" and any("o:Cube" in e.event_id for e in oevs)

    # 5. NASM Assembly (.nasm) — including leading banner + macro-wrapped labels (AMD openSIL)
    nasm = '; Copyright\n\n%include "defs.inc"\nsection .text\n%macro ADD2 2\n  add %1, %2\n%endmacro\nASM_TAG(fast_fn):\n  ret\n'
    nevs = extract_skeleton(nasm, "fast.nasm")
    _assert_disjoint_invariants(nevs, len(nasm.splitlines()))
    assert any("nasm_header" in e.event_id for e in nevs) and any("macro:ADD2" in e.event_id for e in nevs) and any("lbl:ASM_TAG(fast_fn)" in e.event_id for e in nevs)


def test_tier71_gitrules_vba_scene3d_rfc_psd1_extractors() -> None:
    # 1. Git / Docker Rules (.gitignore/.gitattributes/.dockerignore)
    gi = "# Build\nbuild/\ndist/\n\n# IDE\n.vscode/\n"
    gevs = extract_skeleton(gi, ".gitignore")
    _assert_disjoint_invariants(gevs, len(gi.splitlines()))
    assert gevs[0].kind == "imports" and len(gevs) == 2

    # 2. VBA / VB6 (.vba/.frm/.ctl)
    vba = "VERSION 5.00\nBegin VB.Form MainForm\n  Caption = \"Hi\"\nEnd\nOption Explicit\nPublic Function Add(a As Long) As Long\n  Add = a + 1\nEnd Function\n"
    vevs = extract_skeleton(vba, "Main.frm")
    _assert_disjoint_invariants(vevs, len(vba.splitlines()))
    assert any("form:MainForm" in e.event_id for e in vevs) and any("function:Add" in e.event_id for e in vevs)

    # 3. COLLADA / VRML / X3D (.dae/.wrl/.x3d)
    dae = '<?xml version="1.0"?>\n<COLLADA>\n  <library_geometries>\n    <geometry id="Box"/>\n  </library_geometries>\n</COLLADA>\n'
    devs = extract_skeleton(dae, "box.dae")
    _assert_disjoint_invariants(devs, len(dae.splitlines()))
    assert devs[0].kind == "imports" and any("geometry:Box" in e.event_id for e in devs)

    # 4. RFC iCalendar / vCard / LDIF (.ics/.vcf/.ldif)
    ics = "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:Sync\nEND:VEVENT\nEND:VCALENDAR\n"
    ievs = extract_skeleton(ics, "cal.ics")
    _assert_disjoint_invariants(ievs, len(ics.splitlines()))
    assert ievs[0].kind == "imports" and any("VEVENT:Sync" in e.event_id for e in ievs)

    # 5. PowerShell Data Manifest (.psd1) + commented template stub attachment + Zig comment-only fallback
    psd1 = "# Manifest\n@{\n\n# Commented template key\n# CompatiblePSEditions = @()\n\n# Root\nRootModule = 'Demo.psm1'\nModuleVersion = '1.0'\n}\n"
    pevs = extract_skeleton(psd1, "Demo.psd1")
    _assert_disjoint_invariants(pevs, len(psd1.splitlines()))
    assert pevs[0].kind == "imports" and any("key:RootModule" in e.event_id and e.start_line <= 4 for e in pevs)
    zevs = extract_skeleton("//! Module doc\n\n// pub fn disabled() {}\n", "Extensions.zig")
    assert len(zevs) == 1 and zevs[0].kind == "doc"


def test_tier72_xlf_latte_ply_m3u_cnf_extractors() -> None:
    # 1. XLIFF 1.2 / TMX (.xlf/.tmx)
    xlf = '<?xml version="1.0"?>\n<xliff version="1.2">\n  <file original="a.html">\n    <trans-unit id="hi"><source>Hi</source></trans-unit>\n  </file>\n</xliff>\n'
    xevs = extract_skeleton(xlf, "en.xlf")
    _assert_disjoint_invariants(xevs, len(xlf.splitlines()))
    assert xevs[0].kind == "imports" and any("trans-unit:hi" in e.event_id for e in xevs)

    # 2. Nette Latte / RHTML (.latte/.rhtml)
    latte = "{layout '@layout.latte'}\n{block content}\n  <h1>Hi</h1>\n{/block}\n{define item}\n  <p>{$x}</p>\n{/define}\n"
    levs = extract_skeleton(latte, "home.latte")
    _assert_disjoint_invariants(levs, len(latte.splitlines()))
    assert levs[0].kind == "imports" and any("block:content" in e.event_id for e in levs)

    # 3. PLY / STL 3D Mesh (.ply/.stl)
    ply = "ply\nformat ascii 1.0\nelement vertex 2\nend_header\n0 0 0\n1 1 1\n"
    pevs = extract_skeleton(ply, "mesh.ply")
    _assert_disjoint_invariants(pevs, len(ply.splitlines()))
    assert pevs[0].kind == "imports" and any("ply_mesh" in e.event_id for e in pevs)

    # 4. HLS / M3U / PLS (.m3u/.m3u8/.pls)
    m3u = "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-STREAM-INF:BANDWIDTH=800000\nlow.m3u8\n"
    mevs = extract_skeleton(m3u, "master.m3u8")
    _assert_disjoint_invariants(mevs, len(m3u.splitlines()))
    assert mevs[0].kind == "imports" and any("variant_1" in e.event_id for e in mevs)

    # 5. DIMACS SAT & OpenSSL/MySQL (.cnf)
    sat = "c Demo\np cnf 3 2\n1 -2 0\n2 3 0\n"
    sevs = extract_skeleton(sat, "sat.cnf")
    _assert_disjoint_invariants(sevs, len(sat.splitlines()))
    assert sevs[0].kind == "imports" and any("cnf_clauses" in e.event_id for e in sevs)
    ssl = "# OpenSSL\n[req]\ndistinguished_name = dn\n[dn]\nCN = demo\n"
    cevs = extract_skeleton(ssl, "openssl.cnf")
    _assert_disjoint_invariants(cevs, len(ssl.splitlines()))
    assert any("cnf:dn" in e.event_id for e in cevs)


def test_tier73_xsd_mib_cedar_wix_nomad_extractors() -> None:
    # 1. W3C XSD / DTD (.xsd/.dtd/.rng)
    xsd = '<?xml version="1.0"?>\n<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">\n  <xs:complexType name="Item"/>\n</xs:schema>\n'
    xevs = extract_skeleton(xsd, "item.xsd")
    _assert_disjoint_invariants(xevs, len(xsd.splitlines()))
    assert xevs[0].kind == "imports" and any("complexType:Item" in e.event_id for e in xevs)

    # 2. SNMP MIB (.mib)
    mib = "-- Demo\nDEMO-MIB DEFINITIONS ::= BEGIN\nIMPORTS\n  OBJECT-TYPE FROM SNMPv2-SMI;\ndemoVal OBJECT-TYPE\n  SYNTAX INTEGER\nEND\n"
    mevs = extract_skeleton(mib, "DEMO-MIB.mib")
    _assert_disjoint_invariants(mevs, len(mib.splitlines()))
    assert any("mib:DEMO-MIB" in e.event_id for e in mevs) and any("object-type:demoVal" in e.event_id for e in mevs)

    # 3. AWS Cedar (.cedar)
    cedar = '@id("r1")\npermit(principal, action, resource);\nforbid(principal, action, resource);\n'
    cevs = extract_skeleton(cedar, "policy.cedar")
    _assert_disjoint_invariants(cevs, len(cedar.splitlines()))
    assert any("permit:r1" in e.event_id for e in cevs) and any("forbid_rule" in e.event_id for e in cevs)

    # 4. WiX Installer XML (.wxs/.wxi)
    wix = '<?xml version="1.0"?>\n<Wix>\n  <Package Name="App">\n    <Feature Id="Main"/>\n  </Package>\n</Wix>\n'
    wevs = extract_skeleton(wix, "app.wxs")
    _assert_disjoint_invariants(wevs, len(wix.splitlines()))
    assert wevs[0].kind == "imports" and any("Feature:Main" in e.event_id for e in wevs)

    # 5. HashiCorp Nomad (.nomad)
    nomad = 'job "api" {\n  group "web" {\n    task "srv" {\n      driver = "docker"\n    }\n  }\n}\n'
    nevs = extract_skeleton(nomad, "api.nomad")
    _assert_disjoint_invariants(nevs, len(nomad.splitlines()))
    assert any("job:api" in e.event_id for e in nevs) and any("task:srv" in e.event_id for e in nevs)


def test_tier74_fx_wsdl_gdb_ohm_raml_extractors() -> None:
    # 1. DirectX / Cg Effect Shaders (.fx/.cg)
    fx = '#include "common.fxh"\ncbuffer G { float4x4 mvp; };\nfloat4 PS(float2 uv : TEXCOORD) : SV_Target {\n  return float4(uv, 0, 1);\n}\ntechnique11 Basic { pass P0 {} }\n'
    fevs = extract_skeleton(fx, "basic.fx")
    _assert_disjoint_invariants(fevs, len(fx.splitlines()))
    assert fevs[0].kind == "imports" and any("fn:PS" in e.event_id for e in fevs) and any("technique11:Basic" in e.event_id for e in fevs)

    # 2. WSDL / WADL (.wsdl/.wadl)
    wsdl = '<?xml version="1.0"?>\n<definitions name="S">\n  <portType name="P"/>\n  <service name="Svc"/>\n</definitions>\n'
    wevs = extract_skeleton(wsdl, "s.wsdl")
    _assert_disjoint_invariants(wevs, len(wsdl.splitlines()))
    assert wevs[0].kind == "imports" and any("portType:P" in e.event_id for e in wevs)

    # 3. GDB / LLDB (.gdb/.lldb)
    gdb = "set pagination off\ndefine regs\n  info registers\nend\n"
    gevs = extract_skeleton(gdb, "dbg.gdb")
    _assert_disjoint_invariants(gevs, len(gdb.splitlines()))
    assert gevs[0].kind == "imports" and any("define:regs" in e.event_id for e in gevs)

    # 4. Ohm PEG Grammar (.ohm)
    ohm = "Arith {\n  Exp = Add\n  Add = Add \"+\" Mul\n}\n"
    oevs = extract_skeleton(ohm, "arith.ohm")
    _assert_disjoint_invariants(oevs, len(ohm.splitlines()))
    assert any("grammar:Arith" in e.event_id for e in oevs) and any("rule:Exp" in e.event_id for e in oevs)

    # 5. RAML / API Blueprint (.raml/.apib)
    raml = "#%RAML 1.0\ntitle: Demo\ntypes:\n  User: object\n/users:\n  get:\n    description: List\n"
    revs = extract_skeleton(raml, "api.raml")
    _assert_disjoint_invariants(revs, len(raml.splitlines()))
    assert revs[0].kind == "imports" and any("/users" in e.event_id for e in revs)


def test_tier75_pom_antlr_wiki_linter_vh_extractors() -> None:
    # 1. Maven POM / Ivy / Ant (.pom/.ivy/.ant)
    pom = '<?xml version="1.0"?>\n<project>\n  <properties/>\n  <dependencies/>\n</project>\n'
    pevs = extract_skeleton(pom, "app.pom")
    _assert_disjoint_invariants(pevs, len(pom.splitlines()))
    assert pevs[0].kind == "imports" and any("dependencies" in e.event_id for e in pevs)

    # 2. ANTLR2/3 & Lemon (.g/.g3/.lemon)
    g = "grammar Calc;\noptions { language=Java; }\nexpr : INT ;\n"
    gevs = extract_skeleton(g, "Calc.g")
    _assert_disjoint_invariants(gevs, len(g.splitlines()))
    assert gevs[0].kind == "imports" and any("rule:expr" in e.event_id for e in gevs)

    # 3. MediaWiki / Textile (.mediawiki/.wiki/.textile)
    mw = "Lead\n== Section ==\nBody\n=== Sub ===\nMore\n"
    mevs = extract_skeleton(mw, "doc.mediawiki")
    _assert_disjoint_invariants(mevs, len(mw.splitlines()))
    assert any("h2:Section" in e.event_id for e in mevs) and any("h3:Sub" in e.event_id for e in mevs)

    # 4. Linter RC (.clang-format/.pylintrc)
    cf = "---\nLanguage: Cpp\nBasedOnStyle: LLVM\n---\nLanguage: Proto\nColumnLimit: 100\n"
    cevs = extract_skeleton(cf, ".clang-format")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert len(cevs) >= 2

    # 5. Verilog Header / ModelSim (.vh/.do)
    vh = "`define WIDTH 32\nlocalparam DEPTH = 16;\nfunction integer clog2(input integer v);\nendfunction\n"
    vevs = extract_skeleton(vh, "defs.vh")
    _assert_disjoint_invariants(vevs, len(vh.splitlines()))
    assert vevs[0].kind == "imports" and any("vh:clog2" in e.event_id for e in vevs)


def test_tier76_dsc_rubydevops_sbt_cnc_npmrc_extractors() -> None:
    # 1. Debian Source Control (.dsc)
    dsc = "Format: 3.0 (quilt)\nSource: demo\nBuild-Depends: debhelper\nFiles:\n abc 12 demo.tar.xz\n"
    devs = extract_skeleton(dsc, "demo.dsc")
    _assert_disjoint_invariants(devs, len(dsc.splitlines()))
    assert devs[0].kind == "imports" and any("dsc:Files" in e.event_id for e in devs)

    # 2. Ruby/DevOps Bare-Filename DSLs (Gemfile/Vagrantfile/Rakefile/Procfile)
    gem = 'source "https://rubygems.org"\ngem "rails"\ngroup :test do\n  gem "rspec"\nend\n'
    gevs = extract_skeleton(gem, "Gemfile")
    _assert_disjoint_invariants(gevs, len(gem.splitlines()))
    assert gevs[0].kind == "imports" and any("group:test" in e.event_id for e in gevs)

    # 3. Scala sbt (.sbt)
    sbt = 'ThisBuild / scalaVersion := "3.3.1"\nlazy val root = (project in file("."))\nlibraryDependencies += "a" %% "b" % "1"\n'
    sevs = extract_skeleton(sbt, "build.sbt")
    _assert_disjoint_invariants(sevs, len(sbt.splitlines()))
    assert sevs[0].kind == "imports" and any("val:root" in e.event_id for e in sevs)

    # 4. CNC G-Code (.nc/.tap)
    nc = "%\nO1000 (DEMO)\nT01 M06\nG01 X10 Y20 F100\nM30\n%\n"
    nevs = extract_skeleton(nc, "part.nc")
    _assert_disjoint_invariants(nevs, len(nc.splitlines()))
    assert nevs[0].kind == "imports" and any("tool:T01_M06" in e.event_id for e in nevs)

    # 5. NPM / Yarn / Git Mailmap (.npmrc/.yarnrc/.mailmap)
    npm = "# Registry\nregistry=https://registry.npmjs.org/\n\n# Auth\nalways-auth=true\n"
    mevs = extract_skeleton(npm, ".npmrc")
    _assert_disjoint_invariants(mevs, len(npm.splitlines()))
    assert mevs[0].kind == "imports" and len(mevs) == 2


def test_tier77_ipc_modulemap_javacc_gyp_edn_extractors() -> None:
    # 1. Mojo / FIDL / AIDL (.mojom/.fidl/.aidl)
    mojom = 'module media.mojom;\nimport "url.mojom";\nstruct Frame { uint32 id; };\ninterface Decoder {\n  Decode(Frame f) => (bool ok);\n};\n'
    ievs = extract_skeleton(mojom, "decoder.mojom")
    _assert_disjoint_invariants(ievs, len(mojom.splitlines()))
    assert ievs[0].kind == "imports" and any("interface:Decoder" in e.event_id for e in ievs)

    # 2. Clang Module Maps & Swift API Notes (.modulemap/.apinotes)
    mm = 'framework module Demo {\n  umbrella header "Demo.h"\n  export *\n}\n'
    mevs = extract_skeleton(mm, "module.modulemap")
    _assert_disjoint_invariants(mevs, len(mm.splitlines()))
    assert any("module:Demo" in e.event_id for e in mevs)

    # 3. JavaCC / JFlex / CUP (.jj/.jjt/.jflex/.cup)
    jj = "options { STATIC = false; }\nPARSER_BEGIN(Expr)\npublic class Expr {}\nPARSER_END(Expr)\nTOKEN : { <NUM: ([\"0\"-\"9\"])+> }\nvoid Start() : {}\n{\n  <NUM>\n}\n"
    jevs = extract_skeleton(jj, "expr.jj")
    _assert_disjoint_invariants(jevs, len(jj.splitlines()))
    assert jevs[0].kind == "imports" and any("prod:Start" in e.event_id for e in jevs)

    # 4. Chromium GYP / Qt QBS (.gyp/.gypi/.qbs)
    gyp = "{\n  'variables': { 'foo': 1 },\n  'targets': [\n    {\n      'target_name': 'demo',\n      'type': 'static_library',\n    },\n  ],\n}\n"
    gevs = extract_skeleton(gyp, "binding.gyp")
    _assert_disjoint_invariants(gevs, len(gyp.splitlines()))
    assert any("target:demo" in e.event_id for e in gevs)

    # 5. Clojure EDN / HOCON / NEON (.edn/.hocon/.neon)
    edn = '{:paths ["src"]\n :deps {org.clojure/clojure {:mvn/version "1.12.0"}}\n :aliases {:test {:extra-paths ["test"]}}}\n'
    eevs = extract_skeleton(edn, "deps.edn")
    _assert_disjoint_invariants(eevs, len(edn.splitlines()))
    assert eevs[0].kind == "imports" and any("edn::aliases" in e.event_id for e in eevs)

    # Wave 83 regressions: OCaml comment-only fallback (castor_ml) & C++ function-try-blocks (spirit_cpp)
    ml_doc = "(* commented-out OCaml module *)\n(* let x = 1 *)\n"
    mlevs = extract_skeleton(ml_doc, "join_opt.ml")
    _assert_disjoint_invariants(mlevs, len(ml_doc.splitlines()))
    assert len(mlevs) == 1 and mlevs[0].kind == "doc"

    cpp_try = (
        "void f(int x)\ntry\n{\n    return;\n}\ncatch (...)\n{\n    return;\n}\n"
        "void g(int y)\n{\n    return;\n}\n"
    )
    cevs = extract_skeleton(cpp_try, "cfg.cpp")
    _assert_disjoint_invariants(cevs, len(cpp_try.splitlines()))
    assert [e.kind for e in cevs] == ["func", "func"]
    assert cevs[0].start_line == 1 and cevs[0].end_line == 9
    assert cevs[1].start_line == 10 and cevs[1].end_line == 13


def test_tier78_mak_entitlements_wast_midl_devrc_extractors() -> None:
    # 1. GNU / NMake Makefiles (.mak)
    mak = "include rules.mak\nCC = gcc\nall: build\n\t$(CC) main.c\n"
    mevs = extract_skeleton(mak, "app.mak")
    _assert_disjoint_invariants(mevs, len(mak.splitlines()))
    assert mevs[0].kind == "imports" and any("tgt:all" in e.event_id for e in mevs)

    # 2. Apple Entitlements XML (.entitlements/.xcent)
    ent = '<?xml version="1.0"?>\n<plist version="1.0">\n<dict>\n  <key>com.apple.security.app-sandbox</key>\n  <true/>\n</dict>\n</plist>\n'
    eevs = extract_skeleton(ent, "app.entitlements")
    _assert_disjoint_invariants(eevs, len(ent.splitlines()))
    assert any("app-sandbox" in e.event_id for e in eevs)

    # 3. WebAssembly Spec Tests (.wast)
    wast = '(module\n  (func (export "add") (param i32 i32) (result i32) (i32.add (local.get 0) (local.get 1)))\n)\n(assert_return (invoke "add" (i32.const 1) (i32.const 2)) (i32.const 3))\n'
    wevs = extract_skeleton(wast, "add.wast")
    _assert_disjoint_invariants(wevs, len(wast.splitlines()))
    assert len(wevs) >= 2

    # 4. Windows MIDL / ODL (.midl/.odl)
    odl = 'import "oaidl.idl";\n[uuid(1234)]\nlibrary DemoLib {\n  interface IFoo { HRESULT Ping(); };\n};\n'
    oevs = extract_skeleton(odl, "demo.odl")
    _assert_disjoint_invariants(oevs, len(odl.splitlines()))
    assert oevs[0].kind == "imports" and any("library:DemoLib" in e.event_id for e in oevs)

    # 5. Tooling RC (.eslintrc/.prettierrc/.babelrc/.coveragerc)
    cov = "[run]\nbranch = True\n[report]\nshow_missing = True\n"
    cevs = extract_skeleton(cov, ".coveragerc")
    _assert_disjoint_invariants(cevs, len(cov.splitlines()))
    assert len(cevs) == 2


def test_tier79_sch_pcf_spef_glyphs_r2_extractors() -> None:
    # 1. Eagle / KiCad Legacy (.sch/.brd)
    sch = "EESchema Schematic File Version 4\n$Descr A4 11693 8268\n$EndDescr\n$Comp\nL Device:R R1\n$EndComp\n"
    sevs = extract_skeleton(sch, "board.sch")
    _assert_disjoint_invariants(sevs, len(sch.splitlines()))
    assert sevs[0].kind == "imports" and len(sevs) >= 2

    # 2. FPGA PCF / Vivado WCFG (.pcf/.wcfg)
    pcf = "# Clock\nset_io clk 35\nset_frequency clk 48\n"
    pevs = extract_skeleton(pcf, "io.pcf")
    _assert_disjoint_invariants(pevs, len(pcf.splitlines()))
    assert len(pevs) >= 1

    # 3. IEEE 1481 SPEF (.spef)
    spef = '*SPEF "IEEE 1481-1998"\n*DESIGN "aes"\n*NAME_MAP\n*1 clk\n*D_NET *1 0.5\n*CONN\n*END\n'
    fevs = extract_skeleton(spef, "aes.spef")
    _assert_disjoint_invariants(fevs, len(spef.splitlines()))
    assert fevs[0].kind == "imports" and any("net:" in e.event_id or "D_NET" in e.signature for e in fevs)

    # 4. Glyphs Font (.glyphs)
    gl = '{\n.appVersion = "1234";\nunitsPerEm = 1000;\nglyphs = (\n{\nglyphname = A;\n}\n);\n}\n'
    gevs = extract_skeleton(gl, "demo.glyphs")
    _assert_disjoint_invariants(gevs, len(gl.splitlines()))
    assert len(gevs) >= 2

    # 5. Radare2 Scripts (.r2)
    r2 = "# Audit\naaa\ns main\npdf\n"
    revs = extract_skeleton(r2, "audit.r2")
    _assert_disjoint_invariants(revs, len(r2.splitlines()))
    assert len(revs) >= 1


def test_tier80_cabal_lilypond_rbs_nft_heex_extractors() -> None:
    # 1. Haskell Cabal (.cabal)
    cab = "cabal-version: 3.0\nname: demo\nlibrary\n  exposed-modules: Demo\nexecutable demo\n  main-is: Main.hs\n"
    cevs = extract_skeleton(cab, "demo.cabal")
    _assert_disjoint_invariants(cevs, len(cab.splitlines()))
    assert cevs[0].kind == "imports" and any("stanza:library" in e.event_id for e in cevs)

    # 2. GNU LilyPond (.ly/.ily)
    ly = '\\version "2.24.0"\nmelody = \\relative c { c4 d e f }\n\\score {\n  \\new Staff { \\melody }\n}\n'
    levs = extract_skeleton(ly, "piece.ly")
    _assert_disjoint_invariants(levs, len(ly.splitlines()))
    assert levs[0].kind == "imports" and any("ly:score" in e.event_id for e in levs)

    # 3. Ruby RBS / Sorbet RBI (.rbs/.rbi)
    rbs = "# typed: strict\nmodule Demo\n  class Foo\n    def bar: (Integer) -> String\n  end\nend\n"
    revs = extract_skeleton(rbs, "demo.rbs")
    _assert_disjoint_invariants(revs, len(rbs.splitlines()))
    assert revs[0].kind == "imports" and any("class:Foo" in e.event_id for e in revs)

    # 4. Linux nftables / BSD PF (.nft/.pf)
    nft = "flush ruleset\ntable inet filter {\n  chain input {\n    type filter hook input priority 0;\n  }\n}\n"
    nevs = extract_skeleton(nft, "rules.nft")
    _assert_disjoint_invariants(nevs, len(nft.splitlines()))
    assert nevs[0].kind == "imports" and any("chain:input" in e.event_id for e in nevs)

    # 5. Elixir HEEx / EEx (.heex/.eex/.leex)
    heex = "<.header>\n  Hi\n</.header>\n<%= for x <- @xs do %>\n  <.row item={x} />\n<% end %>\n"
    hevs = extract_skeleton(heex, "index.html.heex")
    _assert_disjoint_invariants(hevs, len(heex.splitlines()))
    assert any("heex:header" in e.event_id for e in hevs) and any("eex:for" in e.event_id for e in hevs)


def test_tier81_typespec_godot_rtlil_winrc_menhir_extractors() -> None:
    # 1. TypeSpec / Cadl (.tsp/.cadl)
    tsp = 'import "@typespec/http";\nnamespace Demo;\nmodel Widget { id: string; }\nop list(): Widget[];\n'
    tevs = extract_skeleton(tsp, "main.tsp")
    _assert_disjoint_invariants(tevs, len(tsp.splitlines()))
    assert tevs[0].kind == "imports" and any("model:Widget" in e.event_id for e in tevs)

    # 2. Godot Scene & Resource (.tscn/.tres)
    tscn = '[gd_scene format=3]\n[ext_resource type="Script" path="res://p.gd" id="1"]\n[node name="Root" type="Node2D"]\n[connection signal="ready" from="." to="." method="_go"]\n'
    gevs = extract_skeleton(tscn, "main.tscn")
    _assert_disjoint_invariants(gevs, len(tscn.splitlines()))
    assert gevs[0].kind == "imports" and any("node:Root" in e.event_id for e in gevs)

    # 3. Yosys RTLIL / BLIF / BENCH (.rtlil/.blif/.bench)
    rtlil = "autoidx 1\nmodule \\alu\n  cell $add $1\n  end\n  process $p1\n  end\nend\n"
    revs = extract_skeleton(rtlil, "alu.rtlil")
    _assert_disjoint_invariants(revs, len(rtlil.splitlines()))
    assert revs[0].kind == "imports" and any("module:alu" in e.event_id for e in revs)

    # 4. Windows Resource Script / Manifest (.rc/.manifest)
    rc = '#include "resource.h"\nIDD_ABOUT DIALOGEX 0, 0, 170, 62\nBEGIN\n  DEFPUSHBUTTON "OK", IDOK, 10, 10, 50, 14\nEND\n'
    wevs = extract_skeleton(rc, "app.rc")
    _assert_disjoint_invariants(wevs, len(rc.splitlines()))
    assert wevs[0].kind == "imports" and any("dialogex:IDD_ABOUT" in e.event_id for e in wevs)

    # 5. OCamllex / Menhir / Flex / Bison (.mll/.mly/.flex/.bison)
    mly = "%token <int> INT\n%start <int> prog\n%%\nprog:\n  | INT { $1 }\n"
    mevs = extract_skeleton(mly, "parser.mly")
    _assert_disjoint_invariants(mevs, len(mly.splitlines()))
    assert mevs[0].kind == "imports" and any("prod:prog" in e.event_id for e in mevs)


def test_tier82_asdf_gpr_gff_pgn_quarto_extractors() -> None:
    # 1. Common Lisp ASDF (.asd)
    asd = '(defsystem "demo"\n  :depends-on ("alexandria")\n  :components ((:file "main")))\n'
    aevs = extract_skeleton(asd, "demo.asd")
    _assert_disjoint_invariants(aevs, len(asd.splitlines()))
    assert any("defsystem:demo" in e.event_id for e in aevs)

    # 2. Ada GNAT Project (.gpr)
    gpr = 'with "xmlada";\nproject Demo is\n  package Compiler is\n  end Compiler;\nend Demo;\n'
    gevs = extract_skeleton(gpr, "demo.gpr")
    _assert_disjoint_invariants(gevs, len(gpr.splitlines()))
    assert gevs[0].kind == "imports" and any("project:Demo" in e.event_id for e in gevs)

    # 3. Bioinformatics GFF/GTF (.gff/.gff3/.gtf)
    gff = "##gff-version 3\nchr1\tref\tgene\t1\t900\t.\t+\t.\tID=g1\nchr1\tref\texon\t1\t200\t.\t+\t.\tParent=g1\n"
    fevs = extract_skeleton(gff, "a.gff3")
    _assert_disjoint_invariants(fevs, len(gff.splitlines()))
    assert fevs[0].kind == "imports" and any("gene:chr1" in e.event_id for e in fevs)

    # 4. Chess PGN / Go SGF (.pgn/.sgf)
    pgn = '[Event "Match"]\n[White "A"]\n1. e4 e5 *\n\n[Event "Game2"]\n1. d4 d5 *\n'
    pevs = extract_skeleton(pgn, "g.pgn")
    _assert_disjoint_invariants(pevs, len(pgn.splitlines()))
    assert len(pevs) == 2

    # 5. Quarto / R Markdown (.qmd/.rmd)
    qmd = "---\ntitle: Demo\n---\n# Intro\nText\n```{r setup}\nx <- 1\n```\n"
    qevs = extract_skeleton(qmd, "doc.qmd")
    _assert_disjoint_invariants(qevs, len(qmd.splitlines()))
    assert qevs[0].kind == "imports" and any("chunk:setup" in e.event_id for e in qevs)

    # Wave 88 regression: C++ suffix qualifier macro before function-try-block (`ANIRA_NOEXCEPT try { ... } catch (...) {}`)
    cpp_mtry = "int f() MY_NOEXCEPT try {\n  return 1;\n} catch (...) { return 0; }\nint g() { return 2; }\n"
    mevs = extract_skeleton(cpp_mtry, "capi.cpp")
    _assert_disjoint_invariants(mevs, len(cpp_mtry.splitlines()))
    assert [e.kind for e in mevs] == ["func", "func"]


def test_tier83_udev_rc_pdb_veryl_surql_401langs_extractors() -> None:
    # 1. Linux udev & Polkit rules (.rules, #397)
    udev = '# USB\nSUBSYSTEM=="usb", MODE="0666"\n\nLABEL="end"\n'
    uevs = extract_skeleton(udev, "99-usb.rules")
    _assert_disjoint_invariants(uevs, len(udev.splitlines()))
    assert any("rule:SUBSYSTEM" in e.event_id for e in uevs) and any("label:end" in e.event_id for e in uevs)

    # 2. Vim / Shell / Git Init RC (.vimrc/.bashrc/.zshrc/.gitconfig, #398)
    rc = "[user]\n  name = Demo\n[core]\n  editor = vim\n"
    revs = extract_skeleton(rc, ".gitconfig")
    _assert_disjoint_invariants(revs, len(rc.splitlines()))
    assert len(revs) == 2

    # 3. Protein & Crystal Structures (.pdb/.cif, #399)
    pdb = "HEADER    TEST\nTITLE     DEMO\nATOM      1  N   ALA A   1\nATOM      2  CA  ALA A   1\n"
    pevs = extract_skeleton(pdb, "1abc.pdb")
    _assert_disjoint_invariants(pevs, len(pdb.splitlines()))
    assert pevs[0].kind == "imports" and any("pdb:ATOM" in e.event_id for e in pevs)

    # 4. Veryl & Spade HDLs (.veryl/.spade, LANGUAGE #400!)
    veryl = "import foo::*;\nmodule Counter (\n  clk: input clock,\n) {\n  function step() -> logic {}\n}\n"
    vevs = extract_skeleton(veryl, "cnt.veryl")
    _assert_disjoint_invariants(vevs, len(veryl.splitlines()))
    assert vevs[0].kind == "imports" and any("module:Counter" in e.event_id for e in vevs)

    # 5. KCL / SurrealQL / EdgeQL (.kcl/.surql/.esdl/.edgeql, LANGUAGE #401!)
    surql = "USE NS test;\nDEFINE TABLE user SCHEMAFULL;\nDEFINE FIELD name ON user TYPE string;\n"
    sevs = extract_skeleton(surql, "schema.surql")
    _assert_disjoint_invariants(sevs, len(surql.splitlines()))
    assert sevs[0].kind == "imports" and any("define_table:user" in e.event_id for e in sevs)


def test_tier84_aiken_hare_c3_delphi_r7rs_elvish_extractors() -> None:
    # 1. Aiken Smart Contracts (.ak, #402)
    ak = "use aiken/hash\nvalidator spend {\n  fn run() { True }\n}\n"
    aevs = extract_skeleton(ak, "v.ak")
    _assert_disjoint_invariants(aevs, len(ak.splitlines()))
    assert aevs[0].kind == "imports" and any("validator:spend" in e.event_id for e in aevs)

    # 2. Hare & C3 Systems Languages (.ha/.c3/.c3i, #403)
    c3 = 'module demo;\nimport std::io;\nstruct Foo { int x; }\nfn void main() {\n  io::printn("hi");\n}\n'
    cevs = extract_skeleton(c3, "main.c3")
    _assert_disjoint_invariants(cevs, len(c3.splitlines()))
    assert cevs[0].kind == "imports" and any("fn:main" in e.event_id for e in cevs)

    # 3. Delphi / Lazarus Forms & Projects (.dpr/.lpr/.dfm/.lfm, #404)
    dfm = "object MainForm: TForm\n  Caption = 'Hi'\n  object BtnOk: TButton\n  end\nend\n"
    devs = extract_skeleton(dfm, "main.dfm")
    _assert_disjoint_invariants(devs, len(dfm.splitlines()))
    assert any("obj:MainForm" in e.event_id for e in devs)

    # 4. Scheme R7RS & SML Basis (.sld/.mlb, #405)
    sld = "(define-library (demo util)\n  (export add)\n  (import (scheme base))\n  (begin\n    (define (add a b) (+ a b))))\n"
    sevs = extract_skeleton(sld, "util.sld")
    _assert_disjoint_invariants(sevs, len(sld.splitlines()))
    assert any("define:add" in e.event_id for e in sevs)

    # 5. Xonsh / Elvish / XCStrings (.xsh/.elv/.xcstrings, #406)
    elv = "use str\nfn greet {|x|\n  echo $x\n}\n"
    eevs = extract_skeleton(elv, "lib.elv")
    _assert_disjoint_invariants(eevs, len(elv.splitlines()))
    assert eevs[0].kind == "imports" and any("fn:greet" in e.event_id for e in eevs)

    # Wave 90 regression: stacked bare ALL-CAPS warning-push macros before `namespace` (elena_lang_cpp)
    cpp_warn = "DISABLE_WARNING_PUSH\nDISABLE_WARNING_ADDRESS\nnamespace demo {\n  struct Node { int x; };\n}\nDISABLE_WARNING_POP\n"
    wevs = extract_skeleton(cpp_warn, "lists.h")
    _assert_disjoint_invariants(wevs, len(cpp_warn.splitlines()))
    assert any(e.kind == "class" and "Node" in e.event_id for e in wevs)


def test_tier85_bond_msil_aspectj_polar_mcfunc_extractors() -> None:
    # 1. Bond / Bebop (.bond/.bebop, #407)
    b = "namespace demo\nstruct Foo { 0: string bar; }\n"
    bevs = extract_skeleton(b, "s.bond")
    _assert_disjoint_invariants(bevs, len(b.splitlines()))
    assert bevs[0].kind == "imports" and any("struct:Foo" in e.event_id for e in bevs)

    # 2. .NET CIL / MSIL (.il, #408)
    il = ".assembly extern mscorlib {}\n.class public Demo {\n  .method public static void Main() cil managed {}\n}\n"
    ievs = extract_skeleton(il, "a.il")
    _assert_disjoint_invariants(ievs, len(il.splitlines()))
    assert ievs[0].kind == "imports" and any("method:Main" in e.event_id for e in ievs)

    # 3. AspectJ / Xtend (.aj/.xtend, #409)
    aj = "package p;\naspect Log {\n  pointcut callFoo() : call(* Foo.*(..));\n  before() : callFoo() {}\n}\n"
    aevs = extract_skeleton(aj, "Log.aj")
    _assert_disjoint_invariants(aevs, len(aj.splitlines()))
    assert aevs[0].kind == "imports" and any("aspect:Log" in e.event_id for e in aevs)

    # 4. CEL / Oso Polar (.cel/.polar, #410)
    pol = 'actor User {}\nresource Repo {\n  permissions = ["read"];\n}\nallow(a, act, r) if has_permission(a, act, r);\n'
    pevs = extract_skeleton(pol, "auth.polar")
    _assert_disjoint_invariants(pevs, len(pol.splitlines()))
    assert any("actor:User" in e.event_id for e in pevs) and any("rule:allow" in e.event_id for e in pevs)

    # 5. Minecraft / Yarn / Twine (.mcfunction/.yarn/.twee, #411)
    yarn = "title: Start\n---\nNPC: Hello!\n===\ntitle: End\n---\nBye\n===\n"
    yevs = extract_skeleton(yarn, "dlg.yarn")
    _assert_disjoint_invariants(yevs, len(yarn.splitlines()))
    assert len(yevs) == 2


def test_tier86_lfe_roc_lhs_nimble_vapi_extractors() -> None:
    # 1. LFE / Unison (.lfe/.u, #412)
    lfe = "(defmodule calc (export (add 2)))\n(defun add (a b)\n  (+ a b))\n"
    levs = extract_skeleton(lfe, "calc.lfe")
    _assert_disjoint_invariants(levs, len(lfe.splitlines()))
    assert any("defmodule:calc" in e.event_id for e in levs) and any("defun:add" in e.event_id for e in levs)

    # 2. Roc / Mint (.roc/.mint, #413)
    roc = 'app [main]\n    { pf: platform "basic-cli" }\nColor : [Red, Blue]\nmain = 42\n'
    revs = extract_skeleton(roc, "App.roc")
    _assert_disjoint_invariants(revs, len(roc.splitlines()))
    assert any("roc:Color" in e.event_id for e in revs) and any("roc:main" in e.event_id for e in revs)

    # 3. Literate Haskell / HSC2HS / C2HS (.lhs/.hsc/.chs, #414)
    lhs = "Prose.\n\n> module Demo where\n> data Tree = Leaf\n> f :: Int -> Int\n> f x = x + 1\n"
    hevs = extract_skeleton(lhs, "Demo.lhs")
    _assert_disjoint_invariants(hevs, len(lhs.splitlines()))
    assert any("data:Tree" in e.event_id for e in hevs) and any("fn:f" in e.event_id for e in hevs)

    # 4. D Interface / Nimble (.di/.nimble, #415)
    nim = 'version = "1.0.0"\nrequires "nim >= 2.0.0"\ntask test, "Run tests":\n  exec "nim c -r t.nim"\n'
    nevs = extract_skeleton(nim, "pkg.nimble")
    _assert_disjoint_invariants(nevs, len(nim.splitlines()))
    assert any("task:test" in e.event_id for e in nevs)

    # 5. Flex MXML / Vala VAPI (.mxml/.vapi, #416)
    vapi = '[CCode (cheader_filename = "gtk.h")]\nnamespace Gtk {\n  public class Widget : Object {}\n}\n'
    vevs = extract_skeleton(vapi, "gtk.vapi")
    _assert_disjoint_invariants(vevs, len(vapi.splitlines()))
    assert any("namespace:Gtk" in e.event_id for e in vevs) and any("class:Widget" in e.event_id for e in vevs)


def test_wave92_ts_numeric_asi_zig_comptime_fortran_program_heals() -> None:
    # 1. TS numeric-union ASI (`type ActivePlayer = 0 | 1 | 2` without semicolon) must not swallow class below
    ts_src = "type ActivePlayer = 0 | 1 | 2\n\nexport class Container {\n  id: string\n}\n"
    tevs = extract_skeleton(ts_src, "container.ts")
    _assert_disjoint_invariants(tevs, len(ts_src.splitlines()))
    assert any("ActivePlayer" in e.event_id and e.end_line == 1 for e in tevs)
    assert any(e.kind == "class" and "Container" in e.event_id for e in tevs)

    # 2. Zig top-level `comptime { ... }` block
    zig_src = 'const std = @import("std");\ncomptime {\n  @export(foo, .{ .name = "foo" });\n}\n'
    zevs = extract_skeleton(zig_src, "main.zig")
    _assert_disjoint_invariants(zevs, len(zig_src.splitlines()))
    assert any("comptime" in e.event_id and e.end_line == 4 for e in zevs)

    # 3. Fortran implicit main program & imperative `program` body after `use`
    f_imp = "\n".join(["! optical pot"] + [f"  x{i} = {i}.0" for i in range(1, 15)] + ["  end"]) + "\n"
    fevs = extract_skeleton(f_imp, "maslov.f90")
    _assert_disjoint_invariants(fevs, len(f_imp.splitlines()))
    assert len(fevs) >= 1 and fevs[-1].end_line == len(f_imp.splitlines())

    f_prog = "program elk\nuse modmain\n" + "\n".join([f"  call step({i})" for i in range(1, 16)]) + "\nend program elk\n"
    pevs = extract_skeleton(f_prog, "elk.f90")
    _assert_disjoint_invariants(pevs, len(f_prog.splitlines()))
    assert any("body_p1" in e.event_id for e in pevs) and pevs[-1].end_line == len(f_prog.splitlines())


def test_tier87_cpp20_hack_ligo_nelua_malloy_and_lhs_prose_fix() -> None:
    # 0. .lhs prose line starting with `data is ...` must NOT emit a `data:is` event
    lhs_prose = "data is used to perform the update.\n\n> module Demo where\n> data State = S0\n"
    lp_evs = extract_skeleton(lhs_prose, "Filter.lhs")
    _assert_disjoint_invariants(lp_evs, len(lhs_prose.splitlines()))
    assert not any("data:is" in e.event_id for e in lp_evs)
    assert any("data:State" in e.event_id for e in lp_evs)

    # 1. C++20 Modules (.ixx/.cppm, #417)
    mod = "export module math;\nimport <cmath>;\nexport struct Vec2 { double x; };\nexport double norm(Vec2 v) { return v.x; }\n"
    mevs = extract_skeleton(mod, "math.ixx")
    _assert_disjoint_invariants(mevs, len(mod.splitlines()))
    assert any("struct:Vec2" in e.event_id for e in mevs) and any("fn:norm" in e.event_id for e in mevs)

    # 2. Hack / HHI (.hack/.hhi, #418)
    hk = '<?hh\nnamespace App;\nclass Greeter {\n  public function hi(): string { return "ok"; }\n}\n'
    hevs = extract_skeleton(hk, "app.hack")
    _assert_disjoint_invariants(hevs, len(hk.splitlines()))
    assert any("class:Greeter" in e.event_id for e in hevs) and any("fn:hi" in e.event_id for e in hevs)

    # 3. Tezos LIGO / Algorand TEAL (.mligo/.jsligo/.tz/.teal, #419)
    teal = "#pragma version 8\nmain:\n  int 1\n  return\napprove:\n  int 1\n  return\n"
    tevs = extract_skeleton(teal, "escrow.teal")
    _assert_disjoint_invariants(tevs, len(teal.splitlines()))
    assert any("lbl:main" in e.event_id for e in tevs) and any("lbl:approve" in e.event_id for e in tevs)

    # 4. Nelua / Terra / Carp (.nelua/.terra/.carp, #420)
    nel = 'require "math"\nlocal Vec = @record{ x: number }\nfunction Vec:len(): number\n  return self.x\nend\n'
    nevs = extract_skeleton(nel, "vec.nelua")
    _assert_disjoint_invariants(nevs, len(nel.splitlines()))
    assert any("Vec:len" in e.event_id for e in nevs)

    # 5. Malloy / HiveQL / PLSQL (.malloy/.hql/.plsql, #421)
    mal = 'source: flights is duckdb.table("f.parquet") extend {\n  measure: c is count()\n}\nrun: flights -> { aggregate: c }\n'
    mlevs = extract_skeleton(mal, "f.malloy")
    _assert_disjoint_invariants(mlevs, len(mal.splitlines()))
    assert any("source:flights" in e.event_id for e in mlevs) and any("run:flights" in e.event_id for e in mlevs)


def test_wave93_cs_pp_split_brace_and_ts_namespace_template_heals() -> None:
    # 1. C# #if/#else split property header must not swallow following members
    cs = (
        "namespace Sys {\n"
        "  public class T {\n"
        "#if CORE\n"
        "    public bool IsEnum {\n"
        "#else\n"
        "    public virtual bool IsEnum {\n"
        "#endif\n"
        "      get { return false; }\n"
        "    }\n"
        "    public bool IsSpecial { get { return true; } }\n"
        "  }\n"
        "}\n"
    )
    cevs = extract_skeleton(cs, "Type.cs")
    _assert_disjoint_invariants(cevs, len(cs.splitlines()))
    assert any("IsSpecial" in e.event_id for e in cevs)

    # 2. TS `export namespace Foo { ... }` and multiline template `const css = `...``
    ts = "export namespace Parameter {\n  export type E = string;\n}\nconst css = `\nbody { color: red; }\n`;\n"
    tevs = extract_skeleton(ts, "param.ts")
    _assert_disjoint_invariants(tevs, len(ts.splitlines()))
    assert any("Parameter" in e.event_id for e in tevs) and any("css" in e.event_id for e in tevs)


def test_tier88_pyi_hip_why_gams_edif_extractors() -> None:
    # 1. Python stubs / ESM TS (.pyi/.mts/.cts, #422)
    pyi = "from typing import Protocol\nclass Reader(Protocol):\n    def read(self, n: int) -> bytes: ...\n"
    pevs = extract_skeleton(pyi, "io.pyi")
    _assert_disjoint_invariants(pevs, len(pyi.splitlines()))
    assert any("Reader" in e.event_id for e in pevs)

    # 2. AMD HIP / SYCL GPU (.hip/.sycl, #423)
    hip = "#include <hip/hip_runtime.h>\n__global__ void saxpy(int n, float a, float* x) {\n  if (n > 0) x[0] = a;\n}\n"
    hevs = extract_skeleton(hip, "saxpy.hip")
    _assert_disjoint_invariants(hevs, len(hip.splitlines()))
    assert any("saxpy" in e.event_id for e in hevs)

    # 3. Why3 / Boogie / SMT (.why/.boogie/.smt, #424)
    why = "theory Perm\n  use int.Int\n  predicate sorted (a: int)\n  lemma ok: true\nend\n"
    wevs = extract_skeleton(why, "perm.why")
    _assert_disjoint_invariants(wevs, len(why.splitlines()))
    assert any("theory:Perm" in e.event_id for e in wevs) and any("lemma:ok" in e.event_id for e in wevs)

    # 4. GAMS / AMPL / ZIMPL (.gms/.ampl/.zpl, #425)
    gms = "Sets\n  i /a, b/;\nVariables\n  z;\nEquations\n  obj;\nModel tsp /all/;\nSolve tsp using lp minimizing z;\n"
    gevs = extract_skeleton(gms, "tsp.gms")
    _assert_disjoint_invariants(gevs, len(gms.splitlines()))
    assert any("model_tsp" in e.event_id for e in gevs)

    # 5. FIRRTL / EDIF / AIGER (.firrtl/.edif/.aag, #426)
    edif = "(edif top\n  (library work\n    (cell inv\n      (view netlist)\n    )\n  )\n)\n"
    eevs = extract_skeleton(edif, "top.edif")
    _assert_disjoint_invariants(eevs, len(edif.splitlines()))
    assert any("edif:cell_inv" in e.event_id for e in eevs)


def test_tier89_sage_curry_step_fasta_uplugin_extractors() -> None:
    # 1. GAP / Sage / Maxima (.gap/.sage/.wxm/.mac, #427)
    sage = "from sage.all import GF\ndef poly_mod(p):\n    return p\n"
    sevs = extract_skeleton(sage, "alg.sage")
    _assert_disjoint_invariants(sevs, len(sage.splitlines()))
    assert any("def:poly_mod" in e.event_id for e in sevs)

    # 2. Curry / Mercury / Clingo (.curry/.mercury/.clingo, #428)
    clingo = "#const k = 3.\ncolor(X, C) :- node(X), col(C).\n#show color/2.\n"
    cevs = extract_skeleton(clingo, "solve.clingo")
    _assert_disjoint_invariants(cevs, len(clingo.splitlines()))
    assert any("rule:color" in e.event_id for e in cevs)

    # 3. STEP / IGES / DXF (.step/.iges/.igs/.dxf, #429)
    step = 'ISO-10303-21;\nHEADER;\nFILE_SCHEMA(("AP214"));\nENDSEC;\nDATA;\n#1=PRODUCT("Gear","Gear","",(#2));\nENDSEC;\n'
    st_evs = extract_skeleton(step, "gear.step")
    _assert_disjoint_invariants(st_evs, len(step.splitlines()))
    assert any("ent:PRODUCT_1" in e.event_id for e in st_evs)

    # 4. FASTA / BED / XYZ / MOL (.fasta/.bed/.xyz/.mol, #430)
    fa = ">chr1_geneA\nACGTACGT\n>chr2_geneB\nTTGGCCAA\n"
    fevs = extract_skeleton(fa, "seq.fasta")
    _assert_disjoint_invariants(fevs, len(fa.splitlines()))
    assert len(fevs) == 2

    # 5. PostCSS / ECR / Unreal (.pcss/.postcss/.ecr/.uproject/.uplugin, #431)
    up = '{\n  "FileVersion": 3,\n  "FriendlyName": "Voxel",\n  "Modules": []\n}\n'
    uevs = extract_skeleton(up, "Voxel.uplugin")
    _assert_disjoint_invariants(uevs, len(up.splitlines()))
    assert any("ue:FriendlyName" in e.event_id for e in uevs)


def test_tier90_musicxml_pact_gltf_jags_xproc_extractors() -> None:
    # 1. ABC / MEI / MusicXML (.abc/.mei/.musicxml, #432)
    abc = "X:1\nT:Reel\nK:Edor\n|:D2|EBBA|\n"
    aevs = extract_skeleton(abc, "reel.abc")
    _assert_disjoint_invariants(aevs, len(abc.splitlines()))
    assert any("abc:T_Reel" in e.event_id for e in aevs)

    # 2. Pact / Ride / Fe / Scilla / Tolk (.pact/.ride/.fe/.scilla/.tolk, #433)
    pact = '(namespace "free")\n(module coin GOV\n  (defun transfer (a b) true)\n)\n'
    pevs = extract_skeleton(pact, "coin.pact")
    _assert_disjoint_invariants(pevs, len(pact.splitlines()))
    assert any("module:coin" in e.event_id for e in pevs) and any("defun:transfer" in e.event_id for e in pevs)

    # 3. glTF / OFF / KiCadPro (.gltf/.off/.kicad_pro, #434)
    gl = '{\n  "asset": {"version": "2.0"},\n  "scenes": []\n}\n'
    gevs = extract_skeleton(gl, "s.gltf")
    _assert_disjoint_invariants(gevs, len(gl.splitlines()))
    assert any("gltf:asset" in e.event_id for e in gevs)

    # 4. JAGS / BUGS / Mata / Codon / Coconut (.jags/.bugs/.mata/.codon/.coco, #435)
    coco = "from math import sqrt\ndef norm(x, y) = sqrt(x**2 + y**2)\ndata Vec(x, y)\n"
    cevs = extract_skeleton(coco, "vec.coco")
    _assert_disjoint_invariants(cevs, len(coco.splitlines()))
    assert any("def:norm" in e.event_id for e in cevs) and any("class:Vec" in e.event_id for e in cevs)

    # 5. N-Quads / TriG / XProc / Ion (.nq/.trig/.xproc/.xpl/.ion, #436)
    xpl = '<p:declare-step name="main">\n  <p:input port="src"/>\n  <p:output port="out"/>\n</p:declare-step>\n'
    xevs = extract_skeleton(xpl, "pipe.xpl")
    _assert_disjoint_invariants(xevs, len(xpl.splitlines()))
    assert any("declare-step_main" in e.event_id for e in xevs)


def test_tier91_geo_sexp_man_systemd_jai_extractors() -> None:
    # 1. KML/GPX/GeoJSON/TopoJSON (#437)
    gpx = '<gpx version="1.1">\n  <metadata><name>Trail</name></metadata>\n  <trk><name>Run1</name></trk>\n</gpx>\n'
    gevs = extract_skeleton(gpx, "trail.gpx")
    _assert_disjoint_invariants(gevs, len(gpx.splitlines()))
    assert any("geo:trk" in e.event_id for e in gevs)

    # 2. re2c/Sexp/Skylark (#438)
    sexp = "(library\n  (name core))\n(executable\n  (name main))\n"
    sevs = extract_skeleton(sexp, "dune.sexp")
    _assert_disjoint_invariants(sevs, len(sexp.splitlines()))
    assert any("sexp:library" in e.event_id for e in sevs)

    # 3. UNIX Troff/Manpage (#439)
    man = ".TH LS 1\n.SH NAME\nls - list\n.SH SYNOPSIS\nls [OPT]\n"
    mevs = extract_skeleton(man, "ls.1")
    _assert_disjoint_invariants(mevs, len(man.splitlines()))
    assert any("man:SH_NAME" in e.event_id for e in mevs)

    # 4. Systemd/Debugger (#440)
    unit = "[Unit]\nDescription=Data\n[Mount]\nWhat=/dev/sda1\n[Install]\nWantedBy=multi-user.target\n"
    uevs = extract_skeleton(unit, "data.mount")
    _assert_disjoint_invariants(uevs, len(unit.splitlines()))
    assert any("unit:Mount" in e.event_id for e in uevs)

    # 5. MUMPS/PLI/Jai/Felix/Eff (#441)
    jai = '#import "Basic";\nVec2 :: struct { x: float; }\nmain :: () { print("hi"); }\n'
    jevs = extract_skeleton(jai, "vec.jai")
    _assert_disjoint_invariants(jevs, len(jai.splitlines()))
    assert any("jai:Vec2" in e.event_id for e in jevs) and any("jai:main" in e.event_id for e in jevs)


def test_wave97_fortran_blank_chunk_and_c_macro_pp_heals() -> None:
    # 1. Fortran leading implicit main followed by blank lines before subroutine must never emit empty-sig chunk
    ftn = "\n".join([f"  x = {i}.0" for i in range(1, 141)] + ["", "", "subroutine foo()", "  return", "end subroutine foo"]) + "\n"
    fevs = extract_skeleton(ftn, "rtimesx.f90")
    _assert_disjoint_invariants(fevs, len(ftn.splitlines()))
    assert all(e.signature.strip() for e in fevs) and any("foo" in e.event_id for e in fevs)

    # 2. C `#if ... fn(a,\n#else ... fn(a,\n#endif b) { ... }` split param list must parse as func
    c_pp = (
        "#if MHD_VER >= 1\n"
        "static enum MHD_Result answer_conn(void *cls,\n"
        "#else\n"
        "static int answer_conn(void *cls,\n"
        "#endif\n"
        "                       const char *url) {\n"
        "  return 0;\n"
        "}\n"
    )
    cevs = extract_skeleton(c_pp, "net.c")
    _assert_disjoint_invariants(cevs, len(c_pp.splitlines()))
    assert any(e.kind == "func" and "answer_conn" in e.event_id for e in cevs)

    # 3. C multi-arg macro-wrapped function name `int WDECL(__vf, printf_l)(int x) { ... }`
    c_mac = "int WDECL(__vf, printf_l)(int x) {\n  return x;\n}\n"
    mevs = extract_skeleton(c_mac, "vfwprintf.h")
    _assert_disjoint_invariants(mevs, len(c_mac.splitlines()))
    assert any(e.kind == "func" and "printf_l" in e.event_id for e in mevs)


def test_tier92_rnc_sentinel_slurm_spice_bvh_extractors() -> None:
    # 1. RELAX NG Compact (.rnc, #442)
    rnc = 'default namespace = "http://ex.org"\nstart = doc\ndoc = element doc { text }\n'
    revs = extract_skeleton(rnc, "doc.rnc")
    _assert_disjoint_invariants(revs, len(rnc.splitlines()))
    assert any("rnc:start" in e.event_id for e in revs)

    # 2. Sentinel / HCL2 / Packer (.sentinel/.hcl2/.pkr, #443)
    sen = 'import "tfplan/v2" as tfplan\nparam max_cost default 100\ncheck_cost = func(x) {\n  return x < 100\n}\nmain = rule { check_cost(10) }\n'
    sevs = extract_skeleton(sen, "cost.sentinel")
    _assert_disjoint_invariants(sevs, len(sen.splitlines()))
    assert any("import:tfplan" in e.event_id for e in sevs)
    assert any("func:check_cost" in e.event_id and e.kind == "func" for e in sevs)
    assert any("rule:main" in e.event_id and e.kind == "func" for e in sevs)

    # 3. HPC Slurm/PBS/Condor (.slurm/.sbatch/.pbs/.condor, #444)
    sl = "#!/bin/bash\n#SBATCH --nodes=4\nmodule load mpi\nsrun ./app\n"
    h_evs = extract_skeleton(sl, "run.slurm")
    _assert_disjoint_invariants(h_evs, len(sl.splitlines()))
    assert any("hpc:directives" in e.event_id for e in h_evs)

    # 4. SPICE/Spectre (.spi/.scs/.ngspice, #445)
    sp = '.include "models.spi"\n.subckt inv in out vdd gnd\nM1 out in vdd vdd pmos\n.ends\n'
    spevs = extract_skeleton(sp, "inv.spi")
    _assert_disjoint_invariants(spevs, len(sp.splitlines()))
    assert any("spice:subckt_inv" in e.event_id for e in spevs)

    # 5. BVH / VRML (.bvh/.vrml, #446)
    bvh = "HIERARCHY\nROOT Hips\n{\n  JOINT Spine {}\n}\nMOTION\nFrames: 2\n"
    bevs = extract_skeleton(bvh, "walk.bvh")
    _assert_disjoint_invariants(bevs, len(bvh.splitlines()))
    assert any("bvh:ROOT_Hips" in e.event_id for e in bevs) and any("bvh:MOTION" in e.event_id for e in bevs)


def test_tier93_sam_jsonl_xspf_wix_spss_extractors() -> None:
    # 1. SAM / FASTQ (.sam/.fastq/.fq, #447)
    sam = "@HD\tVN:1.6\n@SQ\tSN:chr1\tLN:1000\nread1\t0\tchr1\t10\t60\t4M\t*\t0\t0\tACGT\tIIII\n"
    sevs = extract_skeleton(sam, "aln.sam")
    _assert_disjoint_invariants(sevs, len(sam.splitlines()))
    assert any("sam:HD" in e.event_id for e in sevs) and any("sam:alignments" in e.event_id for e in sevs)

    # 2. JSONL / NDJSON / TFState (.jsonl/.ndjson/.tfstate, #448)
    jl = '{"id": 1, "prompt": "hi"}\n{"id": 2, "prompt": "bye"}\n'
    jevs = extract_skeleton(jl, "train.jsonl")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    assert len(jevs) >= 1

    # 3. SSA / XSPF / iCal (.ssa/.xspf/.ical, #449)
    xspf = '<playlist version="1">\n  <trackList>\n    <track><location>a.mp3</location></track>\n  </trackList>\n</playlist>\n'
    xevs = extract_skeleton(xspf, "mix.xspf")
    _assert_disjoint_invariants(xevs, len(xspf.splitlines()))
    assert len(xevs) >= 1

    # 4. WiX / VCProj (.wixproj/.vcproj, #450!)
    wix = '<Project>\n  <PropertyGroup><OutputName>App</OutputName></PropertyGroup>\n  <ItemGroup><Compile Include="Product.wxs"/></ItemGroup>\n</Project>\n'
    wevs = extract_skeleton(wix, "installer.wixproj")
    _assert_disjoint_invariants(wevs, len(wix.splitlines()))
    assert len(wevs) >= 1

    # 5. SPSS / dc / Joy (.sps/.dc/.joy, #451!)
    sps = "GET FILE='data.sav'.\nCOMPUTE y = x * 2.\nFREQUENCIES VARIABLES=y.\n"
    spevs = extract_skeleton(sps, "analysis.sps")
    _assert_disjoint_invariants(spevs, len(sps.splitlines()))
    assert len(spevs) >= 1


def test_tier94_snakemake_opam_asy_gromacs_csl_extractors() -> None:
    # 1. Snakemake / WDL / CWL (.smk/.snakemake/.wdl/.cwl, #452)
    smk = 'import os\nrule all:\n    input: "out.bam"\nrule align:\n    shell: "bwa mem"\n'
    sevs = extract_skeleton(smk, "Snakefile.smk")
    _assert_disjoint_invariants(sevs, len(smk.splitlines()))
    assert any("smk:all" in e.event_id for e in sevs) and any("smk:align" in e.event_id for e in sevs)

    # 2. OPAM / LuaRocks (.opam/.rockspec, #453)
    op = 'opam-version: "2.0"\ndepends: [\n  "ocaml"\n]\nbuild: [\n  ["dune" "build"]\n]\n'
    oevs = extract_skeleton(op, "demo.opam")
    _assert_disjoint_invariants(oevs, len(op.splitlines()))
    assert any("opam:depends" in e.event_id and e.kind == "imports" for e in oevs)

    # 3. Asymptote / MetaPost (.asy/.mp, #454)
    asy = "import graph;\nstruct Node { pair p; }\nvoid drawNode(Node n) {\n  draw(n.p);\n}\n"
    aevs = extract_skeleton(asy, "fig.asy")
    _assert_disjoint_invariants(aevs, len(asy.splitlines()))
    assert any("asy:Node" in e.event_id and e.kind == "class" for e in aevs) and any("asy:drawNode" in e.event_id for e in aevs)

    # 4. GROMACS / NEXUS / Newick (.mdp/.itp/.gro/.nex/.nwk, #455)
    itp = '#include "ff.itp"\n[ moleculetype ]\nMOL 3\n[ atoms ]\n1 C 1 MOL C1 1\n'
    ievs = extract_skeleton(itp, "mol.itp")
    _assert_disjoint_invariants(ievs, len(itp.splitlines()))
    assert any("itp:moleculetype" in e.event_id for e in ievs) and any("itp:atoms" in e.event_id for e in ievs)

    # 5. CSL / Glade / GEDCOM / OPML (.csl/.glade/.ged/.opml, #456)
    csl = '<style>\n  <macro name="author"><names/></macro>\n  <citation><layout/></citation>\n</style>\n'
    cevs = extract_skeleton(csl, "apa.csl")
    _assert_disjoint_invariants(cevs, len(csl.splitlines()))
    assert any("csl:macro:author" in e.event_id and e.kind == "func" for e in cevs)

    # 6. Wave 100 real-OSS regressions:
    # (a) Pure-declaration Fortran MODULE + imperative program body before `contains`
    f_mod = "MODULE vars\n  use mpi\n  implicit none\n" + "".join(f"  real*8 :: v{k} = {k}.0\n" for k in range(15)) + "END MODULE vars\n"
    fmevs = extract_skeleton(f_mod, "vars.f90")
    _assert_disjoint_invariants(fmevs, len(f_mod.splitlines()))
    assert any(e.kind == "const" and "vars.body_p1" in e.event_id for e in fmevs)
    f_prog = "program main\n  use foo\n" + "".join(f"  x = x + {k}\n" for k in range(15)) + "contains\n  subroutine helper()\n    return\n  end subroutine\nend program main\n"
    fpevs = extract_skeleton(f_prog, "main.f90")
    _assert_disjoint_invariants(fpevs, len(f_prog.splitlines()))
    assert any(e.kind == "block" and "main.body_p1" in e.event_id for e in fpevs) and any("main.helper" in e.event_id for e in fpevs)
    # (b) Rust macro invocations inside `impl` blocks (`tokay_rs` `tokay_method!`)
    rs_mac = 'impl List {\n    pub fn len(&self) -> usize { 0 }\n    tokay_method!("push", {\n        Ok(1)\n    });\n}\n'
    revs = extract_skeleton(rs_mac, "list.rs")
    _assert_disjoint_invariants(revs, len(rs_mac.splitlines()))
    assert any("List.tokay_method!" in e.event_id and e.kind == "block" for e in revs)


def test_tier95_bst_expect_fxh_texinfo_dpk_extractors() -> None:
    # 1. BibTeX Style / RIS (.bst/.ris/.enw, #457)
    bst = "ENTRY { author title }\nINTEGERS { a }\nFUNCTION {fmt} { author }\nITERATE {fmt}\n"
    bevs = extract_skeleton(bst, "plain.bst")
    _assert_disjoint_invariants(bevs, len(bst.splitlines()))
    assert any("bst:fmt" in e.event_id and e.kind == "func" for e in bevs)

    # 2. Expect / WSF / HTA (.exp/.wsf/.hta, #458)
    exp = 'source lib.tcl\nproc login {u p} {\n  spawn ssh $u\n  expect "pass:"\n}\n'
    eevs = extract_skeleton(exp, "test.exp")
    _assert_disjoint_invariants(eevs, len(exp.splitlines()))
    assert any("exp:login" in e.event_id and e.kind == "func" for e in eevs)

    # 3. HLSL Include / NVIDIA MDL (.fxh/.mdl, #459)
    fxh = '#include "defs.fxh"\nstruct Light { float3 pos; };\nfloat4 shade(Light l) {\n  return float4(l.pos, 1.0);\n}\n'
    fevs = extract_skeleton(fxh, "common.fxh")
    _assert_disjoint_invariants(fevs, len(fxh.splitlines()))
    assert any("shd:Light" in e.event_id for e in fevs) and any("shd:shade" in e.event_id for e in fevs)

    # 4. Texinfo / RDoc / Creole (.texinfo/.rdoc/.creole/.bbcode, #460)
    txi = "@node Top\n@chapter Intro\n@defun foo x\nReturns x.\n@end defun\n"
    tevs = extract_skeleton(txi, "manual.texinfo")
    _assert_disjoint_invariants(tevs, len(txi.splitlines()))
    assert any("texi:defun" in e.event_id and e.kind == "func" for e in tevs)

    # 5. Delphi DPK/FMX / 4GL / HLASM (.dpk/.fmx/.4gl/.hlasm/.clle, #461)
    dpk = 'package Core;\nrequires\n  rtl;\ncontains\n  UnitA in "UnitA.pas";\nend.\n'
    devs = extract_skeleton(dpk, "Core.dpk")
    _assert_disjoint_invariants(devs, len(dpk.splitlines()))
    assert any("delphi:package" in e.event_id for e in devs) and any("delphi:requires" in e.event_id for e in devs)

    # 6. Wave 101 real-OSS regression: Fortran `double complex function` & `real*8 function` (`alps_f90`, `nhds_f90`)
    f_dc = "module plasma\ncontains\n  double complex function det(x)\n    det = (1.0d0, 0.0d0)\n  end function det\n  real*8 function norm(x)\n    norm = x\n  end function norm\nend module plasma\n"
    dcevs = extract_skeleton(f_dc, "plasma.f90")
    _assert_disjoint_invariants(dcevs, len(f_dc.splitlines()))
    assert any("plasma.det" in e.event_id and e.kind == "method" for e in dcevs)
    assert any("plasma.norm" in e.event_id and e.kind == "method" for e in dcevs)


def test_tier96_wig_rss_ibis_wkt_chordpro_extractors() -> None:
    # 1. Wiggle / BedGraph / MAF / PHYLIP (.wig/.bedgraph/.maf/.phy, #462)
    wig = "track type=wiggle_0\nfixedStep chrom=chr1 start=1 step=10\n12.5\n14.0\n"
    wevs = extract_skeleton(wig, "cov.wig")
    _assert_disjoint_invariants(wevs, len(wig.splitlines()))
    assert any("wig:fixedStep" in e.event_id for e in wevs)

    # 2. RSS / Atom (.rss/.atom, #463)
    rss = "<rss><channel><item><title>Hello</title></item></channel></rss>\n"
    revs = extract_skeleton(rss, "feed.rss")
    _assert_disjoint_invariants(revs, len(rss.splitlines()))
    assert len(revs) >= 1

    # 3. EDA PDC/IBIS/CPF/Specctra (.pdc/.ibs/.cpf/.dsn/.ses, #464)
    ibs = "[IBIS Ver] 5.0\n[Component] CPU\n[Model] IO_BUF\n"
    ievs = extract_skeleton(ibs, "chip.ibs")
    _assert_disjoint_invariants(ievs, len(ibs.splitlines()))
    assert any("ibis:Component" in e.event_id for e in ievs)

    # 4. Geospatial WKT/PRJ/QGS/OSM (.wkt/.prj/.qgs/.osm, #465)
    prj = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]]]\n'
    pevs = extract_skeleton(prj, "wgs84.prj")
    _assert_disjoint_invariants(pevs, len(prj.splitlines()))
    assert any("wkt:GEOGCS" in e.event_id for e in pevs)

    # 5. ChordPro & Chess/Shogi (.cho/.chopro/.crd/.fen/.kif, #466)
    cho = "{title: Amazing Grace}\n{start_of_verse}\n[G]Amazing grace\n{end_of_verse}\n"
    cevs = extract_skeleton(cho, "song.cho")
    _assert_disjoint_invariants(cevs, len(cho.splitlines()))
    assert any("cho:title" in e.event_id for e in cevs) and any("cho:start_of_verse" in e.event_id for e in cevs)

    # 6. Wave 102 real-OSS regressions:
    # (a) TS tagged template literals (`nebula_ts` styled.div`...`) & non-exported inline-start backticks (`graphics_smooth_ts`)
    ts_tpl = "export const Pop = styled.div`\n  color: red;\n`;\nconst vert = `#version 100\nvoid main() {}\n`;\n"
    tevs = extract_skeleton(ts_tpl, "styles.ts")
    _assert_disjoint_invariants(tevs, len(ts_tpl.splitlines()))
    assert any(e.event_id.endswith("::Pop") and e.end_line == 3 for e in tevs)
    assert any(e.event_id.endswith("::vert") and e.start_line == 4 and e.end_line == 6 for e in tevs)
    # (b) Fortran large parameter table between `interface` and `contains` (`simple_dftd3_f90`)
    f_tbl = "module tab\n  interface foo\n    module procedure bar\n  end interface\n" + "".join(f"  real :: c{k} = {k}.0\n" for k in range(45)) + "contains\n  subroutine bar()\n  end subroutine\nend module tab\n"
    ftevs = extract_skeleton(f_tbl, "tab.f90")
    _assert_disjoint_invariants(ftevs, len(f_tbl.splitlines()))
    assert any("tab.body_p1" in e.event_id and e.kind == "const" for e in ftevs) and any("tab.bar" in e.event_id for e in ftevs)


def test_tier97_urdf_slint_pest_csound_ipdl_extractors() -> None:
    # 1. ROS URDF/Xacro/MJCF (.urdf/.xacro/.mjcf/.launch/.world, #467)
    urdf = '<robot name="arm">\n  <link name="base"/>\n  <joint name="j1" type="revolute"/>\n</robot>\n'
    uevs = extract_skeleton(urdf, "arm.urdf")
    _assert_disjoint_invariants(uevs, len(urdf.splitlines()))
    assert any("rob:robot:arm" in e.event_id for e in uevs)

    # 2. Slint GUI (.slint, #468)
    sl = 'import { Button } from "std-widgets.slint";\nexport component App inherits Window {\n  callback clicked();\n}\n'
    sevs = extract_skeleton(sl, "ui.slint")
    _assert_disjoint_invariants(sevs, len(sl.splitlines()))
    assert any("slint:App" in e.event_id and e.kind == "class" for e in sevs)

    # 3. Pest / Lark PEG (.pest/.lark, #469)
    pest = 'num = @{ ASCII_DIGIT+ }\nexpr = { num ~ ("+" ~ num)* }\n'
    pevs = extract_skeleton(pest, "calc.pest")
    _assert_disjoint_invariants(pevs, len(pest.splitlines()))
    assert any("pest:num" in e.event_id for e in pevs) and any("pest:expr" in e.event_id for e in pevs)

    # 4. Csound / ChucK / SFZ (.csd/.orc/.sco/.ck/.sfz, #470)
    csd = "<CsInstruments>\ninstr 1\n  out oscili(0.5, 440)\nendin\n</CsInstruments>\n"
    cevs = extract_skeleton(csd, "synth.csd")
    _assert_disjoint_invariants(cevs, len(csd.splitlines()))
    assert any("csd:instr:1" in e.event_id and e.kind == "func" for e in cevs)

    # 5. Mozilla IPDL / XDR (.ipdl/.xdr, #471)
    ipdl = "include protocol PBrowser;\nasync protocol PContent {\n  async LoadURL(nsCString url);\n};\n"
    ievs = extract_skeleton(ipdl, "PContent.ipdl")
    _assert_disjoint_invariants(ievs, len(ipdl.splitlines()))
    assert any("ipc:PContent" in e.event_id for e in ievs) and any("ipc:LoadURL" in e.event_id for e in ievs)

    # 6. Wave 103 real-OSS regression: Go multiline raw-string `const` (`graphik_go/gql/template.go`)
    go_raw = "package gql\n\nconst tmpl = `<!DOCTYPE html>\n<html>\n</html>\n`\n"
    gevs = extract_skeleton(go_raw, "template.go")
    _assert_disjoint_invariants(gevs, len(go_raw.splitlines()))
    assert any(e.event_id.endswith("::tmpl") and e.start_line == 3 and e.end_line == 6 for e in gevs)


def test_tier98_func_carbon_al_plc_tikz_extractors() -> None:
    # 1. TON FunC & ZoKrates (.fc/.func/.zok, #472)
    fc = '#include "stdlib.fc";\nconst op::transfer = 1;\n() recv_internal(int msg_value, cell in_msg) impure {\n  return ();\n}\n'
    fevs = extract_skeleton(fc, "wallet.fc")
    _assert_disjoint_invariants(fevs, len(fc.splitlines()))
    assert any("fc:recv_internal" in e.event_id and e.kind == "func" for e in fevs)

    # 2. Austral / Vale / Carbon (.aum/.aui/.vale/.carbon, #473)
    vale = "import stdlib.*;\nstruct Vec { x int; }\nexported func main() {\n  println(1);\n}\n"
    vevs = extract_skeleton(vale, "main.vale")
    _assert_disjoint_invariants(vevs, len(vale.splitlines()))
    assert any("sys:Vec" in e.event_id for e in vevs) and any("sys:main" in e.event_id for e in vevs)

    # 3. Dynamics 365 AL & Salesforce Apex (.al/.apex/.trigger, #474)
    al = 'codeunit 50100 "Sales Helper"\n{\n    procedure PostOrder()\n    begin\n    end;\n}\n'
    aevs = extract_skeleton(al, "Sales.al")
    _assert_disjoint_invariants(aevs, len(al.splitlines()))
    assert any("erp:codeunit:Sales_Helper" in e.event_id for e in aevs) and any("erp:PostOrder" in e.event_id for e in aevs)

    # 4. Scilab & IEC-61131 PLC (.sci/.sce/.scl/.awl/.pou, #475)
    scl = 'FUNCTION_BLOCK "PID_Ctrl"\nBEGIN\n  #Out := #Kp * #Err;\nEND_FUNCTION_BLOCK\n'
    sevs = extract_skeleton(scl, "pid.scl")
    _assert_disjoint_invariants(sevs, len(scl.splitlines()))
    assert any("plc:PID_Ctrl" in e.event_id for e in sevs)

    # 5. TikZ / PGF / Pikchr / Marko / Riot (.tikz/.pgf/.pikchr/.marko/.riot, #476)
    tk = "\\begin{tikzpicture}\n  \\draw (0,0) -- (1,1);\n\\end{tikzpicture}\n"
    tevs = extract_skeleton(tk, "fig.tikz")
    _assert_disjoint_invariants(tevs, len(tk.splitlines()))
    assert any("tikz:tikzpicture" in e.event_id for e in tevs)


def test_tier99_qchem_gerber_stockholm_gotmpl_ttml_extractors() -> None:
    # 1. Quantum Chem & mmCIF (.gjf/.nw/.cml/.mmcif/.inp, #477)
    gjf = "%nprocshared=8\n# B3LYP/6-31G(d) opt\n\nWater\n0 1\nO 0 0 0\n"
    gevs = extract_skeleton(gjf, "water.gjf")
    _assert_disjoint_invariants(gevs, len(gjf.splitlines()))
    assert any("qc:nprocshared" in e.event_id for e in gevs)

    # 2. PCB Gerber / Eagle / Excellon (.gtl/.gbl/.gts/.gbs/.lbr/.xln, #478)
    lbr = '<eagle><drawing><library><packages><package name="R0603"/></packages></library></drawing></eagle>\n'
    levs = extract_skeleton(lbr, "parts.lbr")
    _assert_disjoint_invariants(levs, len(lbr.splitlines()))
    assert len(levs) >= 1

    # 3. Bioinformatics Stockholm / Clustal (.sto/.stockholm/.aln/.clustal/.narrowpeak, #479)
    sto = "# STOCKHOLM 1.0\n#=GF ID Demo\nseq1 ACGT\n//\n"
    sevs = extract_skeleton(sto, "fam.sto")
    _assert_disjoint_invariants(sevs, len(sto.splitlines()))
    assert any("msa:GF" in e.event_id for e in sevs)

    # 4. Go-Template / Smarty / Sass (.gotmpl/.smarty/.blade/.sass/.stylus, #480)
    gt = '{{ define "header" }}<h1>Hi</h1>{{ end }}\n{{ template "footer" . }}\n'
    tevs = extract_skeleton(gt, "page.gotmpl")
    _assert_disjoint_invariants(tevs, len(gt.splitlines()))
    assert any("tmpl:header" in e.event_id and e.kind == "func" for e in tevs)

    # 5. TTML / LRC / vCard / EML (.ttml/.dfxp/.lrc/.vcard/.eml, #481)
    tt = "<tt><head><styling/></head><body><div><p>Hello</p></div></body></tt>\n"
    mevs = extract_skeleton(tt, "cap.ttml")
    _assert_disjoint_invariants(mevs, len(tt.splitlines()))
    assert len(mevs) >= 1


def test_tier100_unity_vkrt_pkgconfig_hsboot_json5_extractors() -> None:
    # 1. Unity/Godot Scene & USS (.unity/.prefab/.godot/.uss, #482)
    uni = "--- !u!1 &100\nGameObject:\n  m_Name: Player\n--- !u!4 &101\nTransform:\n  m_LocalPosition: {x: 0}\n"
    uevs = extract_skeleton(uni, "scene.unity")
    _assert_disjoint_invariants(uevs, len(uni.splitlines()))
    assert any("unity:GameObject" in e.event_id for e in uevs)

    # 2. Vulkan RayTrace/Tess Shaders (.rgen/.rmiss/.rchit/.rahit/.tesc/.tese/.geom, #483)
    vk = "#version 460\n#extension GL_EXT_ray_tracing : require\nlayout(binding = 0) uniform accelerationStructureEXT tlas;\nvoid main() {\n  traceRayEXT(tlas, 0, 0xff, 0, 0, 0, vec3(0), 0.0, vec3(0,0,1), 100.0, 0);\n}\n"
    vevs = extract_skeleton(vk, "raygen.rgen")
    _assert_disjoint_invariants(vevs, len(vk.splitlines()))
    assert any("vk:main" in e.event_id for e in vevs)

    # 3. pkg-config / StringsDict / AppxManifest (.pc/.stringsdict/.appxmanifest/.dlg, #484)
    pc = "prefix=/usr\nName: zlib\nDescription: zlib compression library\nVersion: 1.3\nLibs: -lz\n"
    pevs = extract_skeleton(pc, "zlib.pc")
    _assert_disjoint_invariants(pevs, len(pc.splitlines()))
    assert len(pevs) >= 1

    # 4. GHC hs-boot / LLVM MIR (.hs-boot/.mir/.chisel/.spinal, #485)
    hsb = "module Foo where\nimport Data.Int\ndata Bar\nclass Baz a\n"
    hevs = extract_skeleton(hsb, "Foo.hs-boot")
    _assert_disjoint_invariants(hevs, len(hsb.splitlines()))
    assert any("hsb:Bar" in e.event_id for e in hevs)

    # 5. JSON5 / JSONC / HJSON / JSON-LD (.json5/.jsonc/.hjson/.jsonld, #486)
    j5 = '{\n  "@context": "https://schema.org",\n  name: "Prism",\n  languages: 486,\n}\n'
    jevs = extract_skeleton(j5, "ctx.json5")
    _assert_disjoint_invariants(jevs, len(j5.splitlines()))
    assert any("json:@context" in e.event_id for e in jevs)

    # Wave 106 real-OSS regressions: Julia module-qualified leading macros & Zig inline return-type struct
    jl_src = (
        "Base.@propagate_inbounds _get_or_view(x, idxs...) = getindex(x, idxs...)\n"
        "Base.@kwdef struct RCFilter{T}\n"
        "    rc::T\n"
        "end\n"
    )
    jlevs = extract_skeleton(jl_src, "fast.jl")
    _assert_disjoint_invariants(jlevs, len(jl_src.splitlines()))
    assert any("_get_or_view" in e.event_id and e.kind == "func" for e in jlevs)
    assert any("RCFilter" in e.event_id and e.kind == "class" for e in jlevs)

    zig_src = (
        "pub const Store = struct {\n"
        "    pub fn readManifest(id: u64) !struct { u64, []u8 } {\n"
        "        return .{ id, &[_]u8{} };\n"
        "    }\n"
        "    pub fn write(self: *Store) !void {\n"
        "        _ = self;\n"
        "    }\n"
        "};\n"
    )
    zevs = extract_skeleton(zig_src, "store.zig")
    _assert_disjoint_invariants(zevs, len(zig_src.splitlines()))
    assert any("Store.readManifest" in e.event_id and e.end_line == 4 for e in zevs)
    assert any("Store.write" in e.event_id and e.end_line == 7 for e in zevs)


def test_tier101_debian_firmware_bio_pd_graphqls_extractors() -> None:
    # 1. Debian Control/Changes (.control/.changes, #487)
    ctrl = "Source: prism\nSection: devel\n\nPackage: prism-cli\nArchitecture: any\nDepends: libc6\n"
    cevs = extract_skeleton(ctrl, "debian.control")
    _assert_disjoint_invariants(cevs, len(ctrl.splitlines()))
    assert len(cevs) >= 2

    # 2. Firmware Intel-HEX/SREC/Map (.ihex/.s19/.map, #488)
    lmap = "Memory Configuration\nFLASH 0x08000000 0x40000\nLinker script and memory map\n.text 0x08000000 0x1200\n"
    mevs = extract_skeleton(lmap, "fw.map")
    _assert_disjoint_invariants(mevs, len(lmap.splitlines()))
    assert len(mevs) >= 2

    # 3. Bio FASTA/MOL2/SMILES (.fa/.faa/.fna/.mol2/.smi/.smiles, #489)
    mol2 = "@<TRIPOS>MOLECULE\nbenzene\n@<TRIPOS>ATOM\n1 C1 0 0 0 C.ar\n@<TRIPOS>BOND\n1 1 2 ar\n"
    bevs = extract_skeleton(mol2, "mol.mol2")
    _assert_disjoint_invariants(bevs, len(mol2.splitlines()))
    assert len(bevs) >= 2

    # 4. PureData/MaxMSP/RenderMan (.pd/.maxpat/.rib, #490)
    pd = "#N canvas 0 0 450 300 10;\n#X obj 10 10 osc~ 440;\n#X obj 10 40 dac~;\n#X connect 0 0 1 0;\n"
    pevs = extract_skeleton(pd, "synth.pd")
    _assert_disjoint_invariants(pevs, len(pd.splitlines()))
    assert len(pevs) >= 1

    # 5. GraphQLS/MDX/Mermaid/WSD (.graphqls/.mdx/.mermaid/.wsd, #491)
    gqls = "type Query {\n  ping: String!\n}\ntype Mutation {\n  set(v: Int!): Boolean!\n}\n"
    gevs = extract_skeleton(gqls, "schema.graphqls")
    _assert_disjoint_invariants(gevs, len(gqls.splitlines()))
    assert len(gevs) >= 2


def test_tier102_luau_blp_nextflow_valve_flux_extractors() -> None:
    # 1. Luau/YueScript/Teal (.luau/.yue/.tl, #492)
    luau = "local Http = require(script.Http)\nexport type Vec3 = { x: number }\nlocal function dot(a: Vec3): number\n  return a.x\nend\n"
    levs = extract_skeleton(luau, "math.luau")
    _assert_disjoint_invariants(levs, len(luau.splitlines()))
    assert any("fn:dot" in e.event_id for e in levs)

    # 2. GTK4 Blueprint/FXML/QtUI (.blp/.fxml/.jrxml/.ui/.qrc, #493)
    blp = "using Gtk 4.0;\ntemplate $MainWindow : Gtk.Window {\n  Gtk.Label { label: 'Hi'; }\n}\n"
    bevs = extract_skeleton(blp, "win.blp")
    _assert_disjoint_invariants(bevs, len(blp.splitlines()))
    assert any("blp:template" in e.event_id for e in bevs)

    # 3. Nextflow/ROS-IDL (.nf/.msg/.srv/.action/.srdf, #494)
    nf = "include { QC } from './qc'\nprocess RUN {\n  script: 'echo ok'\n}\nworkflow {\n  RUN()\n}\n"
    nevs = extract_skeleton(nf, "main.nf")
    _assert_disjoint_invariants(nevs, len(nf.splitlines()))
    assert any("nf:process:RUN" in e.event_id for e in nevs)

    # 4. Source/Valve KeyValues (.vdf/.vmt/.vmf/.qc/.smd, #495)
    vdf = '"GameInfo"\n{\n  game "HL2"\n}\n'
    vevs = extract_skeleton(vdf, "game.vdf")
    _assert_disjoint_invariants(vevs, len(vdf.splitlines()))
    assert any("vdf:GameInfo" in e.event_id for e in vevs)

    # 5. PromQL/LogQL/KQL/Flux/SOQL (.promql/.logql/.kql/.flux/.soql/.sosl, #496)
    flux = 'package alerts\nimport "math"\nhighCpu = (tables=<-) => tables |> mean()\n'
    fevs = extract_skeleton(flux, "alerts.flux")
    _assert_disjoint_invariants(fevs, len(flux.splitlines()))
    assert any("flux:highCpu" in e.event_id for e in fevs)

    # Wave 108 real-OSS regression: ScalaTest FunSuite & WordSpec DSL blocks inside class body
    sc_src = (
        'class ClusterSpec extends AnyFunSuite {\n'
        '  test("wildcard select") {\n'
        '    assert(true)\n'
        '  }\n'
        '  "Cache" must {\n'
        '    "evict stale entries" in {\n'
        '      assert(1 == 1)\n'
        '    }\n'
        '  }\n'
        '}\n'
    )
    scevs = extract_skeleton(sc_src, "ClusterSpec.scala")
    _assert_disjoint_invariants(scevs, len(sc_src.splitlines()))
    assert any("ClusterSpec.test" in e.event_id for e in scevs)
    assert any("ClusterSpec.must.in" in e.event_id for e in scevs)


def test_tier103_historic_501_languages_extractors() -> None:
    # 1. Rebol/DreamMaker/Genie/Golo (.reb/.rebol/.dm/.dme/.gs/.golo, #497)
    dm = '#include "defs.dm"\n/mob/living\n  var/hp = 100\n/mob/living/proc/hit(x)\n  hp -= x\n'
    devs = extract_skeleton(dm, "mob.dm")
    _assert_disjoint_invariants(devs, len(dm.splitlines()))
    assert any("dm:/mob/living/proc/hit" in e.event_id for e in devs)

    # 2. ADMX/ADML/systemd-networkd (.admx/.adml/.network/.netdev/.link/.slice/.path, #498)
    netd = "[Match]\nName=eth0\n[Network]\nDHCP=yes\n"
    nevs = extract_skeleton(netd, "eth0.network")
    _assert_disjoint_invariants(nevs, len(netd.splitlines()))
    assert any("netd:Network" in e.event_id for e in nevs)

    # 3. Bio GenBank/EMBL/MSF/PIR (.gb/.gbk/.embl/.msf/.pir, #499)
    gb = "LOCUS SCU49845 5028 bp DNA\nDEFINITION Yeast gene\nFEATURES Location\nORIGIN\n1 acgt\n//\n"
    gevs = extract_skeleton(gb, "seq.gb")
    _assert_disjoint_invariants(gevs, len(gb.splitlines()))
    assert any("gb:LOCUS" in e.event_id for e in gevs)

    # 4. BIND DNS Zone/RPZ/Squid (#500 UNIVERSAL LANGUAGE!) (.zone/.rpz/.squid/.htpasswd)
    zone = "$ORIGIN example.com.\n$TTL 3600\n@ IN SOA ns1.example.com. root.example.com. (1 2 3 4 5)\nwww IN A 192.0.2.1\n"
    zevs = extract_skeleton(zone, "example.zone")
    _assert_disjoint_invariants(zevs, len(zone.splitlines()))
    assert any("dns:SOA" in e.event_id for e in zevs)

    # 5. Fountain/FDX/SMIL/Nyquist/Tidal (#501!) (.fountain/.fdx/.smil/.sbv/.ny/.tidal)
    ny = ";nyquist plug-in\n(defun gain (s g)\n  (mult s g))\n"
    yevs = extract_skeleton(ny, "gain.ny")
    _assert_disjoint_invariants(yevs, len(ny.splitlines()))
    assert any("ny:gain" in e.event_id for e in yevs)

    # Wave 109 real-OSS regressions: Julia @reexport import & pure-call Base.precompile script fallback
    jl_imp = "@reexport import RecipesBase: plot, plot!\n@reexport using LinearAlgebra\n"
    jiev = extract_skeleton(jl_imp, "reexports.jl")
    _assert_disjoint_invariants(jiev, len(jl_imp.splitlines()))
    assert any(e.kind == "imports" for e in jiev)

    jl_pre = "Base.precompile(Tuple{typeof(sin), Float64})\nBase.precompile(Tuple{typeof(cos), Float64})\n"
    jpev = extract_skeleton(jl_pre, "precompile.jl")
    _assert_disjoint_invariants(jpev, len(jl_pre.splitlines()))
    assert len(jpev) >= 1


def test_tier104_cangjie_phtml_ddl_fpga_cad_extractors() -> None:
    # 1. Cangjie/Modula-2/Ada/Self (.cj/.mod/.ada/.self, #502)
    cj = "package demo\nimport std.io\npublic class Pt { var x: Int64 }\nfunc norm(p: Pt): Int64 { return p.x }\n"
    cevs = extract_skeleton(cj, "pt.cj")
    _assert_disjoint_invariants(cevs, len(cj.splitlines()))
    assert any("cj:norm" in e.event_id for e in cevs)

    # 2. PHTML/JSPX/VBHTML/Eta (.phtml/.jspx/.vbhtml/.eta, #503)
    ph = '<?php namespace App;\n<section id="main"><form action="/go"/></section>\n'
    pevs = extract_skeleton(ph, "view.phtml")
    _assert_disjoint_invariants(pevs, len(ph.splitlines()))
    assert len(pevs) >= 1

    # 3. Oracle/NoSQL DDL/PLSQL/N1QL (.ddl/.dml/.pks/.pkb/.trg/.vw/.prc/.fnc/.n1ql/.cyp, #504)
    ddl = "CREATE TABLE accts (id INT PRIMARY KEY);\nCREATE VIEW v_accts AS SELECT * FROM accts;\n"
    devs = extract_skeleton(ddl, "schema.ddl")
    _assert_disjoint_invariants(devs, len(ddl.splitlines()))
    assert any("sql:table:accts" in e.event_id for e in devs)

    # 4. FPGA Memory COE/MIF/MEM/SREC/SAIF (.coe/.mif/.mem/.srec/.saif/.qpf/.ccf, #505)
    coe = "memory_initialization_radix=16;\nmemory_initialization_vector=\n00, 01, 02;\n"
    fevs = extract_skeleton(coe, "rom.coe")
    _assert_disjoint_invariants(fevs, len(coe.splitlines()))
    assert len(fevs) >= 2

    # 5. CAD/Plotter 3MF/AMF/HPGL/CSG (.3mf/.amf/.hpgl/.plt/.csg/.openscad/.brep, #506)
    csg = "group() {\n  difference() {\n    cube([10, 10, 10]);\n  }\n}\n"
    gevs = extract_skeleton(csg, "part.csg")
    _assert_disjoint_invariants(gevs, len(csg.splitlines()))
    assert any("csg:difference" in e.event_id for e in gevs)


def test_tier105_visualforce_mill_faust_man2_twine_extractors() -> None:
    # PHTML event-ID sanitization regression (Wave 110 W1 bug fix)
    phtml = '<div id="attribute-<?php echo $block->escapeHtml($id); ?>">\n  <p>ok</p>\n</div>\n'
    pht_evs = extract_skeleton(phtml, "attr.phtml")
    _assert_disjoint_invariants(pht_evs, len(phtml.splitlines()))
    assert all("<?php" not in e.event_id and '"' not in e.event_id for e in pht_evs)

    # 1. Salesforce Visualforce/Aura (.page/.component/.cmp/.evt/.intf/.app, #507)
    vf = '<apex:page controller="AcctCtrl">\n  <apex:form>\n    <apex:actionFunction name="saveAll"/>\n  </apex:form>\n</apex:page>\n'
    vevs = extract_skeleton(vf, "acct.page")
    _assert_disjoint_invariants(vevs, len(vf.splitlines()))
    assert any("sf:actionFunction:saveAll" in e.event_id for e in vevs)

    # 2. Shells/Buildfiles (.ash/.dash/.oil/.ysh/.earthfile/.buck/.mill, #508)
    mill = 'package build\nimport mill._\nobject app extends ScalaModule {\n  def scalaVersion = "3.4.0"\n}\n'
    mevs = extract_skeleton(mill, "build.mill")
    _assert_disjoint_invariants(mevs, len(mill.splitlines()))
    assert any("mill:scalaVersion" in e.event_id for e in mevs)

    # 3. Music/DSP (.mxl/.tab/.ptb/.tg/.strudel/.faust, #509)
    fst = 'import("stdfaust.lib");\ndeclare name "Sine";\nprocess = os.osc(440);\n'
    fevs = extract_skeleton(fst, "sine.faust")
    _assert_disjoint_invariants(fevs, len(fst.splitlines()))
    assert any("faust:process" in e.event_id for e in fevs)

    # 4. Email MBOX/MIME & Groff Manpages (.mbox/.mime/.mdoc/.me/.ms/.2/.7/.8, #510)
    man = ".Dd December 14, 2026\n.Dt OPEN 2\n.Sh NAME\n.Nm open\n"
    nevs = extract_skeleton(man, "open.2")
    _assert_disjoint_invariants(nevs, len(man.splitlines()))
    assert any("man:Sh:NAME" in e.event_id for e in nevs)

    # 5. Game/Mod Assets (.mcmeta/.tw/.ks/.celtx/.nfo/.ase, #511)
    tw = ":: Start\nYou stand at the gate.\n:: Hall\nTorchlight flickers.\n"
    tevs = extract_skeleton(tw, "story.tw")
    _assert_disjoint_invariants(tevs, len(tw.splitlines()))
    assert any("tw:Hall" in e.event_id for e in tevs)


def test_tier106_hpc_hidl_hlslinc_lsp_jenkins_extractors() -> None:
    # 1. HPC/DFT (.vasp/.poscar/.incar/.kpoints/.orca/.gamess/.qchem/.prm, #512)
    orca = "%pal nprocs 8 end\n* xyz 0 1\nO 0 0 0\n*\n"
    oevs = extract_skeleton(orca, "run.orca")
    _assert_disjoint_invariants(oevs, len(orca.splitlines()))
    assert any("hpc:pal" in e.event_id for e in oevs)

    # 2. Systems/Policy (.hidl/.xpcom/.casbin/.oscal/.polkit/.rev/.la, #513)
    cas = "[request_definition]\nr = sub, obj, act\n[matchers]\nm = r.sub == p.sub\n"
    cevs = extract_skeleton(cas, "rbac.casbin")
    _assert_disjoint_invariants(cevs, len(cas.splitlines()))
    assert any("sec:matchers" in e.event_id for e in cevs)

    # 3. Game Assets (.shadergraph/.hlslinc/.mat/.anim/.asset/.meta, #514)
    hlsl = '#include "common.hlslinc"\nstruct Surf { float3 a; };\nfloat3 brdf(Surf s) { return s.a; }\n'
    hevs = extract_skeleton(hlsl, "pbr.hlslinc")
    _assert_disjoint_invariants(hevs, len(hlsl.splitlines()))
    assert any("hlsl:brdf" in e.event_id for e in hevs)

    # 4. Classic Langs (.forth/.lsp/.gst/.objc/.eiffel, #515)
    lsp = "(defun add (a b) (+ a b))\n(defstruct vec x y)\n"
    levs = extract_skeleton(lsp, "core.lsp")
    _assert_disjoint_invariants(levs, len(lsp.splitlines()))
    assert any("lsp:add" in e.event_id for e in levs)

    # 5. Packaging/Build (.apkbuild/.pkgbuild/.pkgproj/.containerfile/.jenkinsfile/.justfile/.vagrantfile/.packer, #516)
    jk = "pipeline {\n  stage('Build') {\n    steps { sh 'make' }\n  }\n}\n"
    jevs = extract_skeleton(jk, "ci.jenkinsfile")
    _assert_disjoint_invariants(jevs, len(jk.splitlines()))
    assert any("pkg:Build" in e.event_id for e in jevs)


def test_tier107_asm_ops_cam_phylo_raku_extractors() -> None:
    # 1. Assembly Dialects & Includes (.masm/.gas/.yasm/.arm/.riscv/.inc, #517)
    asm = ".globl main\nmain:\n  addi a0, zero, 0\n  ret\n"
    aevs = extract_skeleton(asm, "boot.riscv")
    _assert_disjoint_invariants(aevs, len(asm.splitlines()))
    assert any("asm:main" in e.event_id for e in aevs)

    # 2. Ops/Query/Desktop (.spl/.yq/.directory/.menu/.net/.ent, #518)
    xdg = "[Desktop Entry]\nName=Dev Tools\nType=Directory\n"
    xevs = extract_skeleton(xdg, "dev.directory")
    _assert_disjoint_invariants(xevs, len(xdg.splitlines()))
    assert any("ops:Desktop Entry" in e.event_id for e in xevs)

    # 3. PCB/CAM Gerber/BOM (.bom/.cpl/.pos/.ncd/.gerber/.gto/.gbo/.gko/.gm1, #519)
    cam = "G04 Top Silkscreen*\n%ADD10C,0.0100*%\n%LNTOP*%\nX100Y200D01*\n"
    cevs = extract_skeleton(cam, "board.gto")
    _assert_disjoint_invariants(cevs, len(cam.splitlines()))
    assert any("cam:" in e.event_id for e in cevs)

    # 4. Phylogenetics / MEDLINE / EndNote (.newick/.nexus/.tre/.tree/.broadpeak/.sth/.genbank/.nbib/.medline/.endnote, #520)
    nex = "#NEXUS\nBEGIN TREES;\n  tree t1 = (A:0.1,B:0.2);\nEND;\n"
    nevs = extract_skeleton(nex, "phylo.nexus")
    _assert_disjoint_invariants(nevs, len(nex.splitlines()))
    assert any("bio:TREES" in e.event_id for e in nevs)

    # 5. Classic Scripting Raku/Rack/Tk/F#-Script/FlatZinc (.p6/.pm6/.ru/.tk/.itcl/.expect/.ltx/.fsx/.lidr/.fzn, #521)
    fsx = "open System\nlet square x = x * x\ntype Vec = { X: float }\n"
    fevs = extract_skeleton(fsx, "build.fsx")
    _assert_disjoint_invariants(fevs, len(fsx.splitlines()))
    assert any("scr:square" in e.event_id for e in fevs)


def test_python_unicode_line_sep_and_scala3_indent_regressions() -> None:
    # Wave 113 real-OSS heal 1: Python string containing U+2028/U+2029 must keep AST line numbers aligned
    py_src = 'A = r"[\\x00\u2028\u2029]"\nB = 42\ndef f(x):\n    return x + B\n'
    pevs = extract_skeleton(py_src, "ctrl.py")
    _assert_disjoint_invariants(pevs, 4)
    assert all(e.signature.strip() for e in pevs)
    assert any(e.event_id.endswith("::B") and e.start_line == 2 and "B = 42" in e.signature for e in pevs)

    # Wave 113 real-OSS heal 2: Scala 3 braceless indented def body + ScalaCheck `in forAll {`
    sc_src = (
        "object LilaOut {\n"
        "  def read(s: String): Option[Int] =\n"
        "    val parts = s.split(\" \")\n"
        "    parts(0) match\n"
        "      case \"a\" =>\n"
        "        Some(1)\n"
        "      case _ => None\n"
        "}\n"
        "class Suite {\n"
        "  \"prop\" should \"hold\" in forAll { (x: Int) =>\n"
        "    assert(x == x)\n"
        "  }\n"
        "}\n"
    )
    sevs = extract_skeleton(sc_src, "LilaOut.scala")
    _assert_disjoint_invariants(sevs, len(sc_src.splitlines()))
    read_ev = [e for e in sevs if e.event_id.endswith("LilaOut.read")][0]
    assert read_ev.start_line == 2 and read_ev.end_line == 7
    assert any("Suite.in" in e.event_id for e in sevs)


def test_tier108_dts_kconfig_gmsh_veriloga_vtc_extractors() -> None:
    # 1. Linux Device Tree (.dts/.dtsi/.dtso/.its, #522)
    dts = '/dts-v1/;\n#include "soc.dtsi"\n&uart0 {\n  status = "okay";\n};\n'
    devs = extract_skeleton(dts, "board.dts")
    _assert_disjoint_invariants(devs, len(dts.splitlines()))
    assert any("dts:uart0" in e.event_id for e in devs)

    # 2. Linux Kconfig / Yocto bbappend (.kconfig/.defconfig/.bbappend/.scc, #523)
    bb = 'FILESEXTRAPATHS:prepend := "${THISDIR}/files:"\nSRC_URI += "file://fix.patch"\n'
    bevs = extract_skeleton(bb, "linux.bbappend")
    _assert_disjoint_invariants(bevs, len(bb.splitlines()))
    assert any("bb:FILESEXTRAPATHS" in e.event_id for e in bevs)

    # 3. VTK / XDMF / Gmsh (.vtk/.vtu/.vtp/.vti/.vtr/.vts/.pvd/.xdmf/.xmf/.geo/.msh, #524)
    geo = 'Point(1) = {0, 0, 0, 1.0};\nLine(1) = {1, 2};\nPhysical Surface("wall") = {1};\n'
    gevs = extract_skeleton(geo, "wing.geo")
    _assert_disjoint_invariants(gevs, len(geo.splitlines()))
    assert any("mesh:" in e.event_id for e in gevs)

    # 4. Verilog-A / AMS (.va/.vams/.ckt, #525)
    va = '`include "disciplines.vams"\nmodule res(p, n);\n  analog V(p, n) <+ I(p, n) * 1000;\nendmodule\n'
    vevs = extract_skeleton(va, "res.va")
    _assert_disjoint_invariants(vevs, len(va.splitlines()))
    assert any("va:module:res" in e.event_id for e in vevs)

    # 5. SELinux CIL / Varnish VTC (.cil/.if/.policy/.pkla/.vtc/.ferm, #526)
    vtc = 'varnishtest "Cache hit"\nserver s1 { rxreq; txresp }\nclient c1 { txreq; rxresp }\n'
    sevs = extract_skeleton(vtc, "hit.vtc")
    _assert_disjoint_invariants(sevs, len(vtc.splitlines()))
    assert any("sec:s1" in e.event_id for e in sevs)


def test_julia_multiline_export_and_ts_decorator_regressions() -> None:
    # Wave 114 real-OSS heal 1: Julia multi-line comma-continued export list (ThinkDSP.jl)
    jl_src = "module M\nusing DSP\nexport Foo,\n    Bar,\n    Baz\nf(x) = x + 1\nend\n"
    jevs = extract_skeleton(jl_src, "M.jl")
    _assert_disjoint_invariants(jevs, len(jl_src.splitlines()))
    imp_ev = [e for e in jevs if e.kind == "imports"][0]
    assert imp_ev.start_line == 2 and imp_ev.end_line == 5

    # Wave 114 real-OSS heal 2: TypeScript multi-line @Component({...}) decorator before export class (digi_cloak_ts)
    ts_src = (
        "import { Component } from '@angular/core';\n"
        "/** Icon widget */\n"
        "@Component({\n"
        "  selector: 'app-icon',\n"
        "  template: `<svg><path d=\"M0 0\"/></svg>`,\n"
        "})\n"
        "export class Icon {\n"
        "  readonly size = 16;\n"
        "}\n"
    )
    tevs = extract_skeleton(ts_src, "icon.ts")
    _assert_disjoint_invariants(tevs, len(ts_src.splitlines()))
    cls_ev = [e for e in tevs if e.event_id.endswith("::Icon")][0]
    assert cls_ev.start_line == 2 and cls_ev.end_line == 9


def test_tier109_gfa_pig_vkmesh_sct_mf_extractors() -> None:
    # 1. Bio GFA / PAF / XVG (.gfa/.gfa2/.paf/.gvcf/.bedpe/.xvg/.ndx, #527)
    gfa = "H\tVN:Z:1.0\nS\t1\tACGT\nL\t1\t+\t2\t+\t0M\n"
    gevs = extract_skeleton(gfa, "graph.gfa")
    _assert_disjoint_invariants(gevs, len(gfa.splitlines()))
    assert any("gfa:S:1" in e.event_id for e in gevs)

    # 2. Query / Semantic Pig / AQL / SHACL (.pig/.aql/.gremlin/.shacl/.shex/.nt/.rdfs, #528)
    pig = "REGISTER piggybank.jar;\nraw = LOAD 'events' USING PigStorage();\nfiltered = FILTER raw BY x > 0;\n"
    pevs = extract_skeleton(pig, "etl.pig")
    _assert_disjoint_invariants(pevs, len(pig.splitlines()))
    assert any("pig:filtered" in e.event_id for e in pevs)

    # 3. Vulkan Mesh / Task Shaders (.mesh/.task/.rint/.rcall, #529)
    vk = "#version 460\n#extension GL_EXT_mesh_shader : require\nstruct Payload { uint id; };\nvoid main() {}\n"
    vevs = extract_skeleton(vk, "cull.mesh")
    _assert_disjoint_invariants(vevs, len(vk.splitlines()))
    assert any("vk:main" in e.event_id for e in vevs)

    # 4. Embedded Scatter / IAR / HEX (.sct/.icf/.lkr/.s28/.s37/.ihx/.hex, #530)
    sct = "LR_IROM1 0x08000000 0x00020000 {\n  ER_IROM1 0x08000000 {\n    *.o (RESET, +First)\n  }\n}\n"
    sevs = extract_skeleton(sct, "stm32.sct")
    _assert_disjoint_invariants(sevs, len(sct.splitlines()))
    assert any("ld:LR_IROM1" in e.event_id for e in sevs)

    # 5. MuseScore / Metafont (.mscx/.epd/.ki2/.mf/.mom, #531)
    mf = "mode_def ljfour = enddef;\nbeginchar(\"A\", 10pt#, 10pt#, 0);\n  draw (0,0)--(w,h);\nendchar;\n"
    mevs = extract_skeleton(mf, "cmr.mf")
    _assert_disjoint_invariants(mevs, len(mf.splitlines()))
    assert any("mf:ljfour" in e.event_id for e in mevs)


def test_rust_included_indented_fragment_regression() -> None:
    # Wave 115 real-OSS heal: Rust include!() fragment with indented top-level methods (lineiform_rs/tangle/src/oper.rs)
    rs_src = (
        "const W: u8 = 8;\n\n"
        + "    pub fn f1(&mut self, x: u32) -> u32 {\n"
        + "        let a = x + 1;\n" * 10
        + "        a\n"
        + "    }\n\n"
        + "    pub fn f2(&mut self, y: u32) -> u32 {\n"
        + "        let b = y + 2;\n" * 10
        + "        b\n"
        + "    }\n"
    )
    revs = extract_skeleton(rs_src, "oper.rs")
    _assert_disjoint_invariants(revs, len(rs_src.splitlines()))
    ids = [e.event_id for e in revs]
    assert any(i.endswith("::W") for i in ids)
    assert any(i.endswith("::f1") for i in ids)
    assert any(i.endswith("::f2") for i in ids)


def test_tier110_zeek_las_zscript_graphml_pvs_and_pig_heal() -> None:
    # Wave 115 W1 QA heal: lowercase Pig Latin (register, load, STORE, %default) in binarypig_pig
    pig = "%default INPUT 'in.seq'\nregister 'pig.jar';\ndata = load '$INPUT';\nSTORE data INTO '$OUT';\n"
    pigs = extract_skeleton(pig, "scan.pig")
    _assert_disjoint_invariants(pigs, len(pig.splitlines()))
    assert any("pig:data" in e.event_id for e in pigs) and any("q:store:data" in e.event_id for e in pigs)

    # 1. Zeek/Bro NSM & Routing (.zeek/.bro/.bird/.frr/.ipf/.unbound/.acl, #532)
    zk = "@load base/protocols/http\nmodule HTTPDetect;\nevent http_request(c: connection) {\n  print c$id;\n}\n"
    zevs = extract_skeleton(zk, "detect.zeek")
    _assert_disjoint_invariants(zevs, len(zk.splitlines()))
    assert any("net:http_request" in e.event_id for e in zevs)

    # 2. Geo/Orbital/Astronomy (.tle/.sp3/.vot/.ssc/.stc/.las, #533)
    las = "~Version Information\n VERS. 2.0\n~Curve Information\n DEPT.M : Depth\n~Ascii\n 100.0 12.3\n"
    levs = extract_skeleton(las, "well.las")
    _assert_disjoint_invariants(levs, len(las.splitlines()))
    assert any("astro:Version" in e.event_id for e in levs)

    # 3. Game Modding & Scripting (.sqf/.pwn/.zsc/.acs/.decorate/.lsl/.wml, #534)
    zsc = "class PlasmaBolt : Actor {\n  void Tick() {\n    Super.Tick();\n  }\n}\n"
    gevs = extract_skeleton(zsc, "actor.zsc")
    _assert_disjoint_invariants(gevs, len(zsc.splitlines()))
    assert any("game:PlasmaBolt" in e.event_id for e in gevs)

    # 4. Graph Exchange (.graphml/.gexf/.pajek/.tgf/.ncol/.sif, #535)
    gml = "<graphml>\n  <key id=\"w\" for=\"edge\"/>\n  <graph id=\"G\">\n    <node id=\"n0\"/>\n  </graph>\n</graphml>\n"
    mevs = extract_skeleton(gml, "net.graphml")
    _assert_disjoint_invariants(mevs, len(gml.splitlines()))
    assert any("graph:graph" in e.event_id for e in mevs)

    # 5. Formal Proof Assistants PVS/ACL2/Mizar/Twelf & HAL (.pvs/.acl2/.mizar/.miz/.lf/.twelf/.hal, #536)
    pvs = "arith : THEORY\nBEGIN\n  comm : LEMMA FORALL (x,y: nat): x + y = y + x\nEND arith\n"
    fevs = extract_skeleton(pvs, "arith.pvs")
    _assert_disjoint_invariants(fevs, len(pvs.splitlines()))
    assert any("proof:comm" in e.event_id for e in fevs)


def test_tier111_grc_rpp_mapcss_z80_docbook_extractors() -> None:
    # 1. GNU Radio / RF / NEC (.grc/.s1p/.s2p/.s4p/.snp/.nec/.ez/.sub, #537)
    grc = "options:\n  id: fm_rx\nblocks:\n- name: analog_wfm_rcv\nconnections:\n- [src, 0, sink, 0]\n"
    gevs = extract_skeleton(grc, "rx.grc")
    _assert_disjoint_invariants(gevs, len(grc.splitlines()))
    assert any("rf:analog_wfm_rcv" in e.event_id for e in gevs)

    # 2. DAW / REAPER / Ardour (.rpp/.ardour/.mmp/.kbm/.pat, #538)
    rpp = "<REAPER_PROJECT 0.1\n  <TRACK\n    NAME \"Drums\"\n    <ITEM\n      LENGTH 4.0\n    >\n  >\n>\n"
    revs = extract_skeleton(rpp, "mix.rpp")
    _assert_disjoint_invariants(revs, len(rpp.splitlines()))
    assert any("daw:REAPER_PROJECT" in e.event_id for e in revs)

    # 3. GIS MapCSS / NMEA / IGC (.mapcss/.osc/.nmea/.igc/.proj, #539)
    mcss = "meta {\n  title: \"Roads\";\n}\nway[highway=primary] {\n  color: orange;\n}\n"
    mevs = extract_skeleton(mcss, "roads.mapcss")
    _assert_disjoint_invariants(mevs, len(mcss.splitlines()))
    assert any("gis:meta" in e.event_id for e in mevs)

    # 4. Retro CPU Asm Z80/6502/68K/FASM (.z80/.6502/.68k/.s65/.a65/.ca65/.rgbds/.dasm/.fasm/.qb, #540)
    z80 = ".org $8000\nreset:\n  di\n  ld sp, $ffff\n  ret\n"
    zevs = extract_skeleton(z80, "irq.z80")
    _assert_disjoint_invariants(zevs, len(z80.splitlines()))
    assert any("asm:reset" in e.event_id for e in zevs)

    # 5. Scientific XML DocBook / TEI / JATS (.docbook/.dbk/.tei/.jats/.nxml/.fb2, #541)
    jats = "<article>\n  <front><title>Test</title></front>\n  <body>\n    <sec><title>Intro</title></sec>\n  </body>\n</article>\n"
    jevs = extract_skeleton(jats, "paper.jats")
    _assert_disjoint_invariants(jevs, len(jats.splitlines()))
    assert any("pub:article" in e.event_id for e in jevs)


def test_java_jpms_module_info_regression() -> None:
    # Wave 117 real-OSS heal: Java 9+ JPMS module-info.java (`open module ... { ... }`, data_java)
    src = (
        "/** Jakarta Data module descriptor. */\n"
        "open module jakarta.data {\n"
        "    requires static jakarta.annotation;\n"
        "    exports jakarta.data;\n"
        "}\n"
    )
    evs = extract_skeleton(src, "module-info.java")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.event_id.endswith("::jakarta.data") and e.start_line == 1 and e.end_line == 5 for e in evs)


def test_tier112_mdtop_glif_jam_gotmpl_objj_extractors() -> None:
    # 1. MD / LAMMPS / GROMACS (.top/.lmp/.lammps/.pw/.zmat/.car/.mdf/.amber/.charmm/.namd, #542)
    top = "#include \"amber99.ff/forcefield.itp\"\n[ system ]\nWater Box\n[ molecules ]\nSOL 1000\n"
    tevs = extract_skeleton(top, "water.top")
    _assert_disjoint_invariants(tevs, len(top.splitlines()))
    assert any("md:molecules" in e.event_id for e in tevs)

    # 2. Font Design GLIF / UFO / AFM / VPL (.glif/.ufo/.afm/.vpl, #543)
    glif = "<glyph name=\"A\" format=\"2\">\n  <advance width=\"600\"/>\n  <outline>\n    <contour><point x=\"0\" y=\"0\"/></contour>\n  </outline>\n</glyph>\n"
    gevs = extract_skeleton(glif, "A_.glif")
    _assert_disjoint_invariants(gevs, len(glif.splitlines()))
    assert any("font:glyph" in e.event_id for e in gevs)

    # 3. FPGA Waveform / Boost.Jam / SlackBuild (.gtkw/.flist/.bluespec/.jam/.slackbuild, #544)
    jam = "import testing ;\nrule build-app ( name )\n{\n  exe $(name) : main.cpp ;\n}\n"
    jevs = extract_skeleton(jam, "Jamfile.jam")
    _assert_disjoint_invariants(jevs, len(jam.splitlines()))
    assert any("bld:build-app" in e.event_id for e in jevs)

    # 4. Go text/template / SugarSS / Avro (.tmpl/.sss/.avro, #545)
    tmpl = "{{- define \"app.name\" -}}\n{{ .Chart.Name }}\n{{- end -}}\n"
    mevs = extract_skeleton(tmpl, "deploy.tmpl")
    _assert_disjoint_invariants(mevs, len(tmpl.splitlines()))
    assert any("tpl:app.name" in e.event_id for e in mevs)

    # 5. Objective-J / B / Esoteric (.j/.b/.bf, #546)
    objj = "@import <Foundation/CPObject.j>\n@implementation App : CPObject\n- (void)init {\n  return self;\n}\n@end\n"
    oevs = extract_skeleton(objj, "App.j")
    _assert_disjoint_invariants(oevs, len(objj.splitlines()))
    assert any("objj:App" in e.event_id for e in oevs)


def test_tier113_obo_pbrt_ibis_vpn_apparmor_extractors() -> None:
    # 1. Systems Biology SBML / CellML / OBO (.sbml/.cellml/.sedml/.obo/.gaf/.mzml/.cdxml, #547)
    obo = "[Term]\nid: GO:0000001\nname: mito\n\n[Term]\nid: GO:0000002\nname: genome\n"
    oevs = extract_skeleton(obo, "go.obo")
    _assert_disjoint_invariants(oevs, len(obo.splitlines()))
    assert any("sbio:Term" in e.event_id for e in oevs)

    # 2. PBRT / Radiance / USD (.pbrt/.rad/.mi/.usd, #548)
    pbrt = "Camera \"perspective\" \"float fov\" [40]\nWorldBegin\n  Shape \"trianglemesh\"\nWorldEnd\n"
    pevs = extract_skeleton(pbrt, "cornell.pbrt")
    _assert_disjoint_invariants(pevs, len(pbrt.splitlines()))
    assert any("ray:Camera" in e.event_id for e in pevs)

    # 3. Signal-Integrity IBIS / Ragel / Cartfile (.ibis/.spf/.ragel/.cartfile, #549)
    ibis = "[IBIS Ver] 5.1\n[Component] FPGA_IO\n[Model] CMOS_OUT\n"
    ievs = extract_skeleton(ibis, "buf.ibis")
    _assert_disjoint_invariants(ievs, len(ibis.splitlines()))
    assert any("hw:Component" in e.event_id for e in ievs)

    # 4. VPN / WireGuard / NetOps (.ovpn/.wg/.ipsec/.hosts/.resolv/.fstab, #550)
    wg = "[Interface]\nListenPort = 51820\n[Peer]\nAllowedIPs = 10.0.0.2/32\n"
    wevs = extract_skeleton(wg, "wg0.wg")
    _assert_disjoint_invariants(wevs, len(wg.splitlines()))
    assert any("vpn:Peer" in e.event_id for e in wevs)

    # 5. Linux Security AppArmor / Rsyslog / Audit (.apparmor/.aa/.sudoers/.crontab/.logrotate/.rsyslog/.audit, #551)
    aa = "#include <tunables/global>\nprofile nginx /usr/sbin/nginx {\n  /etc/nginx/** r,\n}\n"
    aevs = extract_skeleton(aa, "nginx.apparmor")
    _assert_disjoint_invariants(aevs, len(aa.splitlines()))
    assert any("sec:nginx" in e.event_id for e in aevs)


def test_scala_curried_multiline_class_param_list_regression() -> None:
    # Wave 119 real-OSS heal: Scala class/def with second curried `(implicit ...)` param list on next line (hydra_scala)
    src = (
        "class TopicEndpoint[F[_]](a: Int)\n"
        "                         (implicit ec: ExecutionContext)\n"
        "  extends RouteSupport {\n"
        "  def handle(): Unit = {\n"
        "    println(a)\n"
        "  }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "TopicEndpoint.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.event_id.endswith("::TopicEndpoint.handle") for e in evs)


def test_tier114_prism_clif_arff_clips_djot_extractors() -> None:
    # 1. PRISM / Maude / UPPAAL / Promela (.prism/.maude/.uppaal/.xta/.promela/.nusmv/.casl/.zed, #552)
    prism_src = "dtmc\nmodule die\n  s : [0..7] init 0;\n  [] s=0 -> 0.5:(s'=1) + 0.5:(s'=2);\nendmodule\n"
    pevs = extract_skeleton(prism_src, "die.prism")
    _assert_disjoint_invariants(pevs, len(prism_src.splitlines()))
    assert any("mc:die" in e.event_id for e in pevs)

    # 2. Cranelift CLIF / QBE / Swift SIL / GIMPLE (.clif/.qbe/.sil/.hir/.tir/.bir/.gimple/.rtl, #553)
    clif_src = "test compile\nfunction %add(i64, i64) -> i64 {\nblock0(v0: i64, v1: i64):\n  v2 = iadd v0, v1\n  return v2\n}\n"
    cevs = extract_skeleton(clif_src, "add.clif")
    _assert_disjoint_invariants(cevs, len(clif_src.splitlines()))
    assert any("ir:add" in e.event_id for e in cevs)

    # 3. ML & 3D Point-Cloud / Raster ASCII (.arff/.pcd/.pts/.grd/.hdr/.ewkt/.libsvm, #554)
    arff_src = "@relation iris\n@attribute sepal numeric\n@attribute class {a,b}\n@data\n5.1,a\n4.9,b\n"
    aevs = extract_skeleton(arff_src, "iris.arff")
    _assert_disjoint_invariants(aevs, len(arff_src.splitlines()))
    assert any("dat:iris" in e.event_id for e in aevs)

    # 4. CLIPS / Jess / Icon / SNOBOL / Simula / Algol (.clp/.jess/.icn/.icon/.sno/.snobol/.sim/.simula/.alg/.pl1, #555)
    clp_src = "(deftemplate sensor (slot id))\n(defrule high-temp\n  (sensor (id ?x))\n  =>\n  (printout t ?x crlf))\n"
    klevs = extract_skeleton(clp_src, "rules.clp")
    _assert_disjoint_invariants(klevs, len(clp_src.splitlines()))
    assert any("cl:high-temp" in e.event_id for e in klevs)

    # 5. Djot / Markdoc / TiddlyWiki / Humdrum (.dj/.djot/.markdoc/.tid/.t2t/.krn/.mml, #556)
    dj_src = "# Overview\nSome Djot text.\n\n## Details\nMore details here.\n"
    devs = extract_skeleton(dj_src, "guide.djot")
    _assert_disjoint_invariants(devs, len(dj_src.splitlines()))
    assert any("doc:Overview" in e.event_id for e in devs)


def test_julia_macro_block_and_zig_nested_container_regressions() -> None:
    # Wave 120 real-OSS heal 1: Julia top-level @setup_workload begin ... end (quantumsavory_jl)
    jl_src = (
        "using PrecompileTools: @setup_workload\n\n"
        "@setup_workload begin\n"
        "    precompile(Tuple{typeof(sum), Vector{Float64}})\n"
        "end\n"
    )
    jevs = extract_skeleton(jl_src, "precompile.jl")
    _assert_disjoint_invariants(jevs, len(jl_src.splitlines()))
    assert any("@setup_workload" in e.event_id and e.kind == "block" for e in jevs)

    # Wave 120 real-OSS heal 2: Zig nested struct/enum containers inside outer struct (sklad_zig)
    zig_src = (
        "pub const IO = struct {\n"
        "    fd: i32,\n"
        "    pub const State = enum(u8) {\n"
        "        idle,\n"
        "        closed,\n"
        "    };\n"
        "    pub const Context = struct {\n"
        "        id: u32,\n"
        "        pub fn close(self: *Context) void {\n"
        "            _ = self;\n"
        "        }\n"
        "    };\n"
        "    pub fn listen(self: *IO) void {\n"
        "        _ = self;\n"
        "    }\n"
        "};\n"
    )
    zevs = extract_skeleton(zig_src, "io.zig")
    _assert_disjoint_invariants(zevs, len(zig_src.splitlines()))
    ids = {e.event_id for e in zevs}
    assert "io.zig::IO.State" in ids
    assert "io.zig::IO.Context" in ids
    assert "io.zig::IO.Context.close" in ids
    assert "io.zig::IO.listen" in ids


def test_tier115_beancount_baml_robot_sieve_skript_extractors() -> None:
    # 1. Plain-Text Accounting & Healthcare/EDI (.beancount/.ledger/.hl7/.xbrl, #557)
    bc = 'option "title" "Books"\n2026-01-01 open Assets:Checking USD\n2026-01-02 * "Coffee"\n  Expenses:Food 5.00 USD\n  Assets:Checking\n'
    bevs = extract_skeleton(bc, "main.beancount")
    _assert_disjoint_invariants(bevs, len(bc.splitlines()))
    assert any("acct:option" in e.event_id for e in bevs)

    # 2. AI Prompt & ProtoText DSLs (.baml/.prompty/.pbtxt, #558)
    baml = 'class Resume {\n  name string\n}\nfunction ExtractResume(text: string) -> Resume {\n  client GPT4\n}\n'
    aevs = extract_skeleton(baml, "resume.baml")
    _assert_disjoint_invariants(aevs, len(baml.splitlines()))
    assert any("ai:ExtractResume" in e.event_id for e in aevs)

    # 3. API / BDD / Load Test DSLs (.hurl/.bru/.robot/.gherkin, #559)
    rob = "*** Settings ***\nLibrary  Collections\n\n*** Test Cases ***\nSmoke Check\n    Should Be Equal  1  1\n"
    revs = extract_skeleton(rob, "suite.robot")
    _assert_disjoint_invariants(revs, len(rob.splitlines()))
    assert any("tst:Settings" in e.event_id for e in revs)

    # 4. Server / Mail / DNS Configs (.caddyfile/.sieve/.dovecot/.dhcpd, #560)
    sv = 'require ["fileinto"];\nif header :contains "Subject" "alert" {\n  fileinto "Alerts";\n}\n'
    sevs = extract_skeleton(sv, "filter.sieve")
    _assert_disjoint_invariants(sevs, len(sv.splitlines()))
    assert any("srv:require" in e.event_id for e in sevs)

    # 5. Skript / SNBT / Xmgrace / CNC (.sk/.snbt/.agr/.cnc, #561)
    sk = 'options:\n  prefix: [Srv]\non join:\n  send "{@prefix} hi" to player\ncommand /ping:\n  trigger:\n    send "pong"\n'
    skevs = extract_skeleton(sk, "core.sk")
    _assert_disjoint_invariants(skevs, len(sk.splitlines()))
    assert any("sk:on join" in e.event_id for e in skevs)


def test_tier116_bazelrc_mps_bpmn_cdl_bend_extractors() -> None:
    # 1. Build & Workspace Configs (.bazelrc/.dune/.work, #562)
    bzl = "import %workspace%/common.bazelrc\nbuild:ci --jobs=8\ntest:ci --test_output=errors\n"
    bevs = extract_skeleton(bzl, "ci.bazelrc")
    _assert_disjoint_invariants(bevs, len(bzl.splitlines()))
    assert any("ws:import" in e.event_id for e in bevs)

    # 2. EDA Netlists & SAT/LP (.spice/.mps/.wcnf, #563)
    mps = "NAME          TESTPROB\nROWS\n N  COST\nCOLUMNS\n    XONE COST 1\nRHS\n    RHS1 LIM1 5\nENDATA\n"
    mevs = extract_skeleton(mps, "lp.mps")
    _assert_disjoint_invariants(mevs, len(mps.splitlines()))
    assert any("eda:ROWS" in e.event_id for e in mevs)

    # 3. BPMN / DMN / UML / Ecore (.bpmn/.ecore/.xmi, #564)
    bpmn = '<definitions id="d1">\n  <process id="p1">\n    <startEvent id="s1"/>\n  </process>\n</definitions>\n'
    xevs = extract_skeleton(bpmn, "flow.bpmn")
    _assert_disjoint_invariants(xevs, len(bpmn.splitlines()))
    assert any("mod:process" in e.event_id for e in xevs)

    # 4. NetCDF CDL & GNSS Geodesy (.cdl/.rinex/.sinex, #565)
    cdl = "netcdf ocean {\ndimensions:\n  lat = 180;\nvariables:\n  float temp(lat);\ndata:\n  temp = 1.0;\n}\n"
    cevs = extract_skeleton(cdl, "ocean.cdl")
    _assert_disjoint_invariants(cevs, len(cdl.splitlines()))
    assert any("geo:ocean" in e.event_id for e in cevs)

    # 5. Modern Research/Parallel Langs (.bend/.hvm/.koka/.🔥, #566)
    bend = "type Tree:\n  Node { ~l, ~r }\n  Leaf { val }\ndef sum(t):\n  fold t:\n    case Tree/Node: return t.l + t.r\n    case Tree/Leaf: return t.val\n"
    revs = extract_skeleton(bend, "sum.bend")
    _assert_disjoint_invariants(revs, len(bend.splitlines()))
    assert any("ml:sum" in e.event_id for e in revs)


def test_tier117_sby_jcamp_eclass_osu_modula3_extractors() -> None:
    # 1. SymbiYosys / Gowin CST / Synplify FDC / Viper / Dafny (.sby/.cst/.fdc/.viper/.dafny, #567)
    sby = "[tasks]\nbmc\n[options]\nmode bmc\n[engines]\nsmtbmc z3\n[script]\nread -formal top.sv\n"
    sevs = extract_skeleton(sby, "top.sby")
    _assert_disjoint_invariants(sevs, len(sby.splitlines()))
    assert any("sby:engines" in e.event_id for e in sevs)

    # 2. JCAMP-DX / PDBQT / Molden / Gaussian FCHK (.jdx/.pdbqt/.molden/.fchk, #568)
    jdx = "##TITLE=Ethanol\n##JCAMP-DX=4.24\n##XYDATA=(X++(Y..Y))\n450 100 99\n##END=\n"
    jevs = extract_skeleton(jdx, "ir.jdx")
    _assert_disjoint_invariants(jevs, len(jdx.splitlines()))
    assert any("chem:TITLE" in e.event_id for e in jevs)

    # 3. Gentoo Eclass & Systemd Aux (.eclass/.automount/.nspawn/.tmpfiles, #569)
    ec = "# @ECLASS: meson.eclass\nmeson_src_configure() {\n  echo ok\n}\nEXPORT_FUNCTIONS src_configure\n"
    eevs = extract_skeleton(ec, "meson.eclass")
    _assert_disjoint_invariants(eevs, len(ec.splitlines()))
    assert any("ec:meson_src_configure" in e.event_id for e in eevs)

    # 4. Rhythm Beatmaps & Microtonal (.osu/.sm/.bms/.chart/.tun, #570)
    osu = "osu file format v14\n[General]\nAudioFilename: a.mp3\n[HitObjects]\n256,192,1000,1,0\n"
    oevs = extract_skeleton(osu, "map.osu")
    _assert_disjoint_invariants(oevs, len(osu.splitlines()))
    assert any("rhy:HitObjects" in e.event_id for e in oevs)

    # 5. Modula-3 / Seed7 / Literate Agda / TXR / Shen (.m3/.i3/.sd7/.lagda/.txr, #571)
    m3 = "MODULE Main;\nIMPORT IO;\nPROCEDURE Run() =\nBEGIN\n  IO.Put(\"ok\");\nEND Run;\nEND Main.\n"
    mevs = extract_skeleton(m3, "Main.m3")
    _assert_disjoint_invariants(mevs, len(m3.splitlines()))
    assert any("pl:Run" in e.event_id for e in mevs)


def test_fortran2008_submodule_and_module_procedure_regression() -> None:
    # Wave 123 real-OSS heal: Fortran 2008 SUBMODULE (parent) name + MODULE PROCEDURE ... END PROCEDURE (morfeus_source_f90)
    fsrc = (
        "SUBMODULE (tools_mesh) rd_exodus_impl\n"
        "  implicit none\n"
        "contains\n"
        "  module procedure rd_exodus_mesh\n"
        "    integer :: n\n"
        "    n = 42\n"
        "  end procedure rd_exodus_mesh\n"
        "END SUBMODULE rd_exodus_impl\n"
    )
    fevs = extract_skeleton(fsrc, "rd_exodus.f90")
    _assert_disjoint_invariants(fevs, len(fsrc.splitlines()))
    ids = {e.event_id for e in fevs}
    assert "rd_exodus.f90::rd_exodus_impl" in ids
    assert "rd_exodus.f90::rd_exodus_impl.rd_exodus_mesh" in ids


def test_tier118_yara_hmmer_cartocss_mtlx_inform7_and_eclass_id_heal() -> None:
    # W123 W1 QA heal: Gentoo eclass long function names must not truncate at 28 chars
    ec = "_distutils-r1_check_all_phase_mismatch() {\n  echo ok\n}\n"
    eevs = extract_skeleton(ec, "distutils-r1.eclass")
    _assert_disjoint_invariants(eevs, len(ec.splitlines()))
    assert any("ec:_distutils-r1_check_all_phase_mismatch" in e.event_id for e in eevs)

    # 1. YARA / Snort / Suricata / OVAL / XCCDF (.yar/.yara/.snort/.oval, #572)
    yar = 'import "pe"\nrule SuspiciousDropper {\n  meta:\n    author = "prism"\n  condition:\n    true\n}\n'
    yevs = extract_skeleton(yar, "mal.yar")
    _assert_disjoint_invariants(yevs, len(yar.splitlines()))
    assert any("yar:SuspiciousDropper" in e.event_id for e in yevs)

    # 2. HMMER / MEME / JASPAR / UCSC Chain (.hmm/.meme/.jaspar/.chain, #573)
    hmm = "HMMER3/f [3.3.2]\nNAME  Globin\nLENG  141\nHMM          A        C\n  1   2.3   1.1\n//\n"
    hevs = extract_skeleton(hmm, "globin.hmm")
    _assert_disjoint_invariants(hevs, len(hmm.splitlines()))
    assert any("bio:HMM" in e.event_id for e in hevs)

    # 3. CartoCSS / GDAL VRT / Nastran / LS-DYNA (.mss/.vrt/.nas/.dyn, #574)
    mss = "#roads {\n  line-width: 2;\n}\n.highway {\n  line-color: #f00;\n}\n"
    mevs = extract_skeleton(mss, "roads.mss")
    _assert_disjoint_invariants(mevs, len(mss.splitlines()))
    assert any("gis:roads" in e.event_id for e in mevs)

    # 4. MaterialX / RenderMan SL / Valve FGD / MoCap (.mtlx/.sl/.fgd/.asf, #575)
    mtlx = '<materialx version="1.38">\n  <standard_surface name="SR_gold"/>\n  <surfacematerial name="M_gold"/>\n</materialx>\n'
    xevs = extract_skeleton(mtlx, "gold.mtlx")
    _assert_disjoint_invariants(xevs, len(mtlx.splitlines()))
    assert any("vfx:surfacematerial" in e.event_id for e in xevs)

    # 5. Inform 7 / TADS / KiriKiri TJS & IBM i DDS (.i7x/.ni/.tjs/.dds, #576)
    i7 = "Book 1 - Entrance\nChapter 1 - Hall\nTo greet the player:\n  say \"Welcome.\";\n"
    ievs = extract_skeleton(i7, "story.i7x")
    _assert_disjoint_invariants(ievs, len(i7.splitlines()))
    assert any("if:To greet the player" in e.event_id for e in ievs)


def test_tier119_a2l_ttx_ttcn3_mtx_source2_extractors() -> None:
    # 1. Automotive/Fieldbus AUTOSAR/A2L/CANopen/EtherCAT (.arxml/.a2l/.eds/.esi, #577)
    a2l = "/begin PROJECT EngineECU\n  /begin MODULE Main\n    /begin MEASUREMENT RPM\n      ULONG\n    /end MEASUREMENT\n  /end MODULE\n/end PROJECT\n"
    aevs = extract_skeleton(a2l, "ecu.a2l")
    _assert_disjoint_invariants(aevs, len(a2l.splitlines()))
    assert any("bus:EngineECU" in e.event_id for e in aevs)

    # 2. FontTools TTX / DesignSpace / PPD / CMap (.ttx/.designspace/.ppd/.cmap, #578)
    ttx = '<ttFont sfntVersion="\\x00\\x01">\n  <GlyphOrder>\n    <GlyphID id="0" name=".notdef"/>\n  </GlyphOrder>\n  <head>\n    <unitsPerEm value="1000"/>\n  </head>\n</ttFont>\n'
    tevs = extract_skeleton(ttx, "font.ttx")
    _assert_disjoint_invariants(tevs, len(ttx.splitlines()))
    assert any("fnt:head" in e.event_id for e in tevs)

    # 3. Telecom TTCN-3 / YIN / SDL / MSC / SIPp (.ttcn/.ttcn3/.yin/.sdl/.sipp, #579)
    ttcn = "module SIP_Tests {\n  import from SIP_Types all;\n  testcase tc_invite() runs on CT {\n    setverdict(pass);\n  }\n}\n"
    cevs = extract_skeleton(ttcn, "sip.ttcn3")
    _assert_disjoint_invariants(cevs, len(ttcn.splitlines()))
    assert any("tel:tc_invite" in e.event_id for e in cevs)

    # 4. Astronomy ECSV / SPICE / MatrixMarket (.ecsv/.ds9/.tls/.mtx/.phyloxml, #580)
    mtx = "%%MatrixMarket matrix coordinate real general\n3 3 2\n1 1 1.0\n2 3 4.5\n"
    mevs = extract_skeleton(mtx, "mat.mtx")
    _assert_disjoint_invariants(mevs, len(mtx.splitlines()))
    assert any("sci:MatrixMarket" in e.event_id for e in mevs)

    # 5. Source 2 / GSC / HTCondor DAG / DVC (.vmat/.gsc/.submit/.dag/.dvc, #581)
    dag = "JOB A a.sub\nJOB B b.sub\nPARENT A CHILD B\nRETRY B 2\n"
    devs = extract_skeleton(dag, "run.dag")
    _assert_disjoint_invariants(devs, len(dag.splitlines()))
    assert any("s2:PARENT" in e.event_id for e in devs)


def test_ts_export_equals_and_declare_global_regressions() -> None:
    # Wave 125 real-OSS heal 1: TypeScript `export = function validator(...) { ... }` (asl_validator_ts)
    ts1 = (
        "const DefaultOptions = { check: true };\n"
        "export = function validator(def: any): { ok: boolean } {\n"
        "  return { ok: Boolean(def) };\n"
        "}\n"
    )
    evs1 = extract_skeleton(ts1, "validator.ts")
    _assert_disjoint_invariants(evs1, len(ts1.splitlines()))
    assert any(e.event_id.endswith("::validator") and e.kind == "func" for e in evs1)

    # Wave 125 real-OSS heal 2: TypeScript ambient `declare global { ... }` & `declare module "x" { ... }` (baahu_ts)
    ts2 = (
        "import { b } from './el';\n"
        "declare global {\n"
        "  module JSX {\n"
        "    interface IntrinsicElements { a: any; }\n"
        "  }\n"
        "}\n"
        "declare module 'virtual:mod' {\n"
        "  export const v: number;\n"
        "}\n"
    )
    evs2 = extract_skeleton(ts2, "index.ts")
    _assert_disjoint_invariants(evs2, len(ts2.splitlines()))
    ids2 = {e.event_id for e in evs2}
    assert "index.ts::declare_global" in ids2
    assert "index.ts::declare_virtual_mod" in ids2


def test_tier120_ipxe_nearley_mgf_blackbird_eos_extractors() -> None:
    # 1. Bootloaders & Provisioning (.ipxe/.bu/.rsc/.junos/.sysctl, #582)
    ipxe = "#!ipxe\n:start\nmenu Boot Menu\nitem linux Boot Linux\n:linux\nkernel vmlinuz\nboot\n"
    ievs = extract_skeleton(ipxe, "boot.ipxe")
    _assert_disjoint_invariants(ievs, len(ipxe.splitlines()))
    assert any("boot:linux" in e.event_id for e in ievs)

    # 2. Parser Generators & TTIR (.ne/.nearley/.treetop/.happy/.ttir, #583)
    ne = '@builtin "whitespace.ne"\nmain -> expr {% id %}\nexpr -> number "+" number\n'
    nevs = extract_skeleton(ne, "calc.ne")
    _assert_disjoint_invariants(nevs, len(ne.splitlines()))
    assert any("grm:expr" in e.event_id for e in nevs)

    # 3. Mass-Spec MGF / AMBER / GenBank / PLINK (.mgf/.prmtop/.gbff/.ped, #584)
    mgf = "BEGIN IONS\nTITLE=Scan 1\nPEPMASS=500.2\n100.1 50\nEND IONS\n"
    mevs = extract_skeleton(mgf, "spec.mgf")
    _assert_disjoint_invariants(mevs, len(mgf.splitlines()))
    assert any("bio:BEGIN IONS" in e.event_id for e in mevs)

    # 4. Quantum Photonics / Nuclear / Tecplot (.blackbird/.jaqal/.serpent/.tec, #585)
    blk = "name gbs\nversion 1.0\ntarget gaussian (shots=100)\nSgate(0.5) | 0\nMeasureFock() | 0\n"
    bevs = extract_skeleton(blk, "circ.blackbird")
    _assert_disjoint_invariants(bevs, len(blk.splitlines()))
    assert any("qph:gaussian" in e.event_id for e in bevs)

    # 5. Switch Configs & Network ACLs (.eos/.nxos/.hba/.bind/.shorewall, #586)
    eos = "vlan 100\n  name MGMT\ninterface Ethernet1\n  switchport access vlan 100\nrouter bgp 65001\n  neighbor 10.0.0.1 remote-as 65002\n"
    eevs = extract_skeleton(eos, "sw.eos")
    _assert_disjoint_invariants(eevs, len(eos.splitlines()))
    assert any("acl:Ethernet1" in e.event_id for e in eevs)


def test_tier121_zscript_rdl_plc_modflow_bpftrace_extractors() -> None:
    # 1. Game-Modding ZScript / Papyrus / UnrealScript (.zs/.psc/.uc/.deh, #587)
    psc = "ScriptName PlayerQuest extends Quest\nEvent OnInit()\n  Debug.Trace(\"hi\")\nEndEvent\nFunction CalcDamage(int x)\n  return x * 2\nEndFunction\n"
    pevs = extract_skeleton(psc, "quest.psc")
    _assert_disjoint_invariants(pevs, len(psc.splitlines()))
    assert any("gmod:PlayerQuest" in e.event_id for e in pevs)
    assert any("gmod:CalcDamage" in e.event_id for e in pevs)

    # 2. Hardware Registers & VLSI (.rdl/.sysrdl/.ipxact/.mag/.ils, #588)
    rdl = "addrmap spi_ctrl {\n  reg status {\n    field busy {} busy[0:0];\n  } STATUS @ 0x0;\n};\n"
    revs = extract_skeleton(rdl, "spi.rdl")
    _assert_disjoint_invariants(revs, len(rdl.splitlines()))
    assert any("rdl:spi_ctrl" in e.event_id for e in revs)

    # 3. Industrial PLC & SCADA (.l5x/.l5k/.fbt/.gvl/.dut, #589)
    l5x = '<RSLogix5000Content>\n  <Controller Name="Line1">\n    <Routine Name="PumpSafety">\n    </Routine>\n  </Controller>\n</RSLogix5000Content>\n'
    levs = extract_skeleton(l5x, "plant.l5x")
    _assert_disjoint_invariants(levs, len(l5x.splitlines()))
    assert any("plc:Line1" in e.event_id for e in levs)

    # 4. Hydrology & Bio-Grid (.nam/.dis/.swmm/.ga/.sge, #590)
    nam = "BEGIN OPTIONS\n  LIST model.lst\nEND OPTIONS\nBEGIN PACKAGES\n  DIS6 grid.dis\nEND PACKAGES\n"
    nevs = extract_skeleton(nam, "mfsim.nam")
    _assert_disjoint_invariants(nevs, len(nam.splitlines()))
    assert any("hydro:PACKAGES" in e.event_id for e in nevs)

    # 5. Kernel Trace & Auth Policy (.bpftrace/.schema/.pam/.krb5/.nftables, #591)
    bt = 'BEGIN { printf("start\\n"); }\nkprobe:vfs_read {\n  @reads[comm] = count();\n}\n'
    bevs = extract_skeleton(bt, "io.bpftrace")
    _assert_disjoint_invariants(bevs, len(bt.splitlines()))
    assert any("sec:kprobe:vfs_read" in e.event_id for e in bevs)


def test_ts_arrow_member_assignment_and_async_void_iife() -> None:
    worker = (
        "import JSZip from 'jszip';\n\n"
        "self.onmessage = async (e) => {\n"
        "  const data = await fetch(e.data.url);\n"
        "  self.postMessage({ ok: Boolean(data) });\n"
        "};\n"
    )
    wevs = extract_skeleton(worker, "ast.worker.ts")
    _assert_disjoint_invariants(wevs, len(worker.splitlines()))
    assert any(e.event_id == "ast.worker.ts::self.onmessage" and e.kind == "async_func" and e.end_line == 6 for e in wevs)

    iife = (
        "import { t } from '.';\n\n"
        "void (async () => {\n"
        "  const res = await Promise.resolve(t);\n"
        "  console.log(res);\n"
        "})();\n"
    )
    ievs = extract_skeleton(iife, "example.ts")
    _assert_disjoint_invariants(ievs, len(iife.splitlines()))
    assert any(e.event_id == "example.ts::iife_L3" and e.end_line == 6 for e in ievs)


def test_tier122_smali_gdml_sdoc_ifc_chai_extractors() -> None:
    # 1. Bytecode & IR (.smali/.jasmin/.msil/.chirrtl/.gir/.witx, #592)
    sm = ".class public LApp;\n.super Ljava/lang/Object;\n.method public static main([Ljava/lang/String;)V\n  return-void\n.end method\n"
    sevs = extract_skeleton(sm, "App.smali")
    _assert_disjoint_invariants(sevs, len(sm.splitlines()))
    assert any("irbc:main" in e.event_id for e in sevs)

    # 2. Aerospace / Physics / FEA (.gdml/.xtce/.apdl/.oem, #593)
    gdml = '<gdml>\n  <solids>\n    <box name="World" x="10"/>\n  </solids>\n  <structure>\n    <volume name="Det"/>\n  </structure>\n</gdml>\n'
    gevs = extract_skeleton(gdml, "det.gdml")
    _assert_disjoint_invariants(gevs, len(gdml.splitlines()))
    assert any("aero:structure" in e.event_id for e in gevs)

    # 3. Technical Publishing XML / StrictDoc (.dita/.sdoc/.mets/.fodt, #594)
    sdoc = "[DOCUMENT]\nTITLE: Core Spec\n\n[REQUIREMENT]\nUID: REQ-1\nSTATEMENT: Must hold.\n"
    pevs = extract_skeleton(sdoc, "spec.sdoc")
    _assert_disjoint_invariants(pevs, len(sdoc.splitlines()))
    assert any("pub:REQUIREMENT" in e.event_id for e in pevs)

    # 4. OpenBIM IFC / TetGen Poly / EAGLE (.ifc/.poly/.eagle/.bzlmod, #595)
    ifc = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n#10=IFCPROJECT('a');\n#20=IFCWALL('w');\nENDSEC;\n"
    ievs = extract_skeleton(ifc, "bldg.ifc")
    _assert_disjoint_invariants(ievs, len(ifc.splitlines()))
    assert any("bim:IFCPROJECT_10" in e.event_id for e in ievs)

    # 5. Embedded / 4GL / Query (.chai/.ahk2/.lpc/.eql/.sqlrpgle, #596)
    ch = "class Vec2 {\n  var x;\n}\ndef dot(a, b) {\n  return a.x * b.x;\n}\n"
    cevs = extract_skeleton(ch, "math.chai")
    _assert_disjoint_invariants(cevs, len(ch.splitlines()))
    assert any("emb:dot" in e.event_id for e in cevs)


def test_ts_fluent_route_blocks_and_call_comparison_lt_no_swallow() -> None:
    src = (
        "import router from '../router';\n\n"
        "router\n"
        "  .route('/cluster/:name')\n"
        "  /* comment between chained calls */\n"
        "  .get(async (req, res) => {\n"
        "    for (let i = 0; i < 10; i++) {\n"
        "      res.write(String(i));\n"
        "    }\n"
        "    res.end();\n"
        "  });\n\n"
        "initMap.set(\n"
        "  0,\n"
        "  (n: number) => {\n"
        "    for (let u = 0; u < n; u++) {\n"
        "      console.log(u);\n"
        "    }\n"
        "  },\n"
        ");\n\n"
        "export default router;\n"
    )
    evs = extract_skeleton(src, "routes.ts")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id: e for e in evs}
    assert "routes.ts::router_cluster_name" in by_id
    assert by_id["routes.ts::router_cluster_name"].end_line == 11
    assert "routes.ts::initMap.set_L13" in by_id
    assert by_id["routes.ts::initMap.set_L13"].end_line == 20
    assert "routes.ts::default" in by_id


def test_tier123_pkgvm_chordpro_banking_geodesy_freebasic_extractors() -> None:
    # 1. Linux Packaging & VM Descriptors (.srcinfo/.ovf/.vbox/.vmx/.kickstart, #597)
    si = "pkgbase = prism\n\tpkgver = 17.0\npkgname = prism-cli\n\tarch = any\n"
    sevs = extract_skeleton(si, "pkg.srcinfo")
    _assert_disjoint_invariants(sevs, len(si.splitlines()))
    assert any("pkgvm:pkgname_prism-cli" in e.event_id for e in sevs)

    # 2. Music Notation / ChordPro / Synth Patches (.chordpro/.vital/.vcv/.lv2, #598)
    cp = "{title: Aurora}\n{start_of_verse}\n[C]Shine\n{end_of_verse}\n{start_of_chorus}\n[Am]Glow\n"
    cevs = extract_skeleton(cp, "song.chordpro")
    _assert_disjoint_invariants(cevs, len(cp.splitlines()))
    assert any("mus:Aurora" in e.event_id for e in cevs)
    assert any("mus:start_of_chorus" in e.event_id for e in cevs)

    # 3. Financial EDI / FIX / ISO-20022 / GnuCash (.edifact/.fix/.mt940/.gnucash, #599)
    mt = ":20:REF123\n:25:ACCT99\n:60F:C240101USD100,00\n:61:240102D50,00\n:62F:C240102USD50,00\n"
    mevs = extract_skeleton(mt, "stmt.mt940")
    _assert_disjoint_invariants(mevs, len(mt.splitlines()))
    assert any("fin:60F" in e.event_id for e in mevs)

    # 4. GNSS Geodesy & Nautical (.atx/.tro/.clk/.erp/.bias/.kap, #600)
    atx = "START OF ANTENNA\nTYPE / SERIAL NO\n  TRM59800\nEND OF ANTENNA\n"
    aevs = extract_skeleton(atx, "igs.atx")
    _assert_disjoint_invariants(aevs, len(atx.splitlines()))
    assert any("geo:END_OF_ANTENNA" in e.event_id for e in aevs)

    # 5. FreeBASIC .bi / GAWK / XGMML / GDF (.bi/.gawk/.xgmml/.gdf, #601)
    bi = "type Vec2\n  x as double\nend type\ndeclare function dot(a as Vec2) as double\n"
    bevs = extract_skeleton(bi, "math.bi")
    _assert_disjoint_invariants(bevs, len(bi.splitlines()))
    assert any("misc:dot" in e.event_id for e in bevs)


def test_julia_short_fn_multiline_namedtuple_paren_end() -> None:
    src = (
        "export name_map\n\n"
        "name_map(::Type{AirProperties}) = (;\n"
        "    :gas_constant_dry => :R_d,\n"
        "    :molar_mass_dry => :M_d,\n"
        ")\n\n"
        "name_map(::Type{WaterProperties}) = (;\n"
        "    :density_liquid => :rho_w,\n"
        ")\n"
    )
    evs = extract_skeleton(src, "name_maps.jl")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    funcs = [e for e in evs if e.kind == "func"]
    assert len(funcs) == 2
    assert funcs[0].start_line == 3 and funcs[0].end_line == 6
    assert funcs[1].start_line == 8 and funcs[1].end_line == 10


def test_tier124_proteomics_hoa_archasm_rccfg_schematron_extractors() -> None:
    # 1. Proteomics & Systems Biology XML (.idxml/.featurexml/.pepxml/.mzxml/.biopax, #602)
    xml = '<IdXML>\n  <ProteinIdentification id="P1"/>\n  <PeptideIdentification id="Pep1"/>\n</IdXML>\n'
    xevs = extract_skeleton(xml, "res.idxml")
    _assert_disjoint_invariants(xevs, len(xml.splitlines()))
    assert any("prot:Pep1" in e.event_id for e in xevs)

    # 2. Formal Automata & ATPG Logic (.hoa/.ltl/.ba/.fof/.aut/.stil, #603)
    hoa = "HOA: v1\nStates: 2\nStart: 0\n--BODY--\nState: 0\n[0] 1\n--END--\n"
    hevs = extract_skeleton(hoa, "aut.hoa")
    _assert_disjoint_invariants(hevs, len(hoa.splitlines()))
    assert any("auto:State" in e.event_id for e in hevs)

    # 3. Arch-Specific Assembly (.m68k/.mips/.avr/.ppc/.tasm, #604)
    asm = "  .section .text\nstart:\n  move.l d0,d1\nloop:\n  bra loop\n"
    aevs = extract_skeleton(asm, "boot.m68k")
    _assert_disjoint_invariants(aevs, len(asm.splitlines()))
    assert any("asm:loop" in e.event_id for e in aevs)

    # 4. Unix Shell / X11 / Editor RC Configs (.nanorc/.muttrc/.screenrc/.inputrc, #605)
    rc = 'syntax "rust" "\\.rs$"\ncolor green "fn"\ncolor yellow "struct"\n'
    revs = extract_skeleton(rc, "rust.nanorc")
    _assert_disjoint_invariants(revs, len(rc.splitlines()))
    assert any("rc:yellow" in e.event_id for e in revs)

    # 5. Schematron / MathML / Garmin TCX / Gmsh (.schematron/.mathml/.tcx/.gmsh, #606)
    sch = '<sch:schema id="s1">\n  <sch:pattern id="p1">\n    <sch:rule context="item"/>\n  </sch:pattern>\n</sch:schema>\n'
    sevs = extract_skeleton(sch, "rules.schematron")
    _assert_disjoint_invariants(sevs, len(sch.splitlines()))
    assert any("schm:item" in e.event_id for e in sevs)


def test_py_to_cpp_tagger_skips_numba_warp_cython_jit_decorators() -> None:
    from prism.py_to_cpp_tagger import TAG_ALREADY_NATIVE, TAG_PRIME_FOR_CPP, tag_python_file_for_cpp

    src = (
        "import numba\n\n"
        "@numba.jit(nopython=True)\n"
        "def compiled_dtw(a, b, n, m):\n"
        "    total = 0.0\n"
        "    for i in range(n):\n"
        "        for j in range(m):\n"
        "            d = a[i] - b[j]\n"
        "            total += d * d + a[i] * 0.5\n"
        "            if total > 100.0:\n"
        "                total -= 0.25 * d\n"
        "    return total\n\n"
        "def pure_py_kernel(a, b, n, m):\n"
        "    total = 0.0\n"
        "    scale = 0.5\n"
        "    for i in range(n):\n"
        "        row_sum = 0.0\n"
        "        for j in range(m):\n"
        "            d = a[i] - b[j]\n"
        "            row_sum += d * d + a[i] * scale\n"
        "            if row_sum > 100.0:\n"
        "                row_sum -= 0.25 * d\n"
        "            if d < 0.0:\n"
        "                row_sum += (d * d) * 0.1\n"
        "        total += row_sum\n"
        "    return total\n"
    )
    res = tag_python_file_for_cpp(src, "dtw.py")
    by_name = {f["name"]: f for f in res}
    assert by_name["compiled_dtw"]["tag"] == TAG_ALREADY_NATIVE
    assert "numba.jit" in by_name["compiled_dtw"]["reason"]
    assert by_name["pure_py_kernel"]["tag"] == TAG_PRIME_FOR_CPP


def test_tier125_templ_souffle_xcode_rviz_qchem_extractors() -> None:
    # 1. Web Templates: Go templ / Mako / Nunjucks / etlua (.templ/.mako/.nunjucks, #607)
    tpl = "package ui\n\ntempl Card(title string) {\n  <h1>{ title }</h1>\n}\n"
    tevs = extract_skeleton(tpl, "page.templ")
    _assert_disjoint_invariants(tevs, len(tpl.splitlines()))
    assert any("tpl:Card" in e.event_id for e in tevs)

    # 2. Logic & Query DSLs: Souffle / JSONata / FEEL / CHR (.souffle/.datalog/.jsonata/.feel, #608)
    dl = ".decl edge(x:number, y:number)\n.decl reach(x:number, y:number)\nreach(x, y) :- edge(x, y).\n"
    devs = extract_skeleton(dl, "flow.souffle")
    _assert_disjoint_invariants(devs, len(dl.splitlines()))
    assert any("dsl:reach" in e.event_id for e in devs)

    # 3. Apple Xcode Scheme & Workspace XML (.xcscheme/.xcworkspacedata, #609)
    xc = '<Scheme>\n  <BuildAction>\n    <BuildableReference BlueprintName="App"/>\n  </BuildAction>\n  <LaunchAction/>\n</Scheme>\n'
    xevs = extract_skeleton(xc, "App.xcscheme")
    _assert_disjoint_invariants(xevs, len(xc.splitlines()))
    assert any("xc:App" in e.event_id for e in xevs)

    # 4. ROS RViz / Gazebo & Legacy GLSL Shaders (.rviz/.gazebo/.vsh/.fsh, #610)
    sh = "uniform vec4 uColor;\nvec4 shade(vec2 uv) {\n  return uColor;\n}\nvoid main() {\n  gl_FragColor = shade(vec2(0.0));\n}\n"
    sevs = extract_skeleton(sh, "quad.fsh")
    _assert_disjoint_invariants(sevs, len(sh.splitlines()))
    assert any("rvsh:main" in e.event_id for e in sevs)

    # 5. Quantum Chemistry & DFT Decks (.qcin/.dal/.cp2k/.qe/.potcar, #611)
    qc = "$molecule\n0 1\nO 0 0 0\n$end\n$rem\nMETHOD B3LYP\n$end\n"
    qevs = extract_skeleton(qc, "h2o.qcin")
    _assert_disjoint_invariants(qevs, len(qc.splitlines()))
    assert any("dft:molecule" in e.event_id for e in qevs)
    assert any("dft:rem" in e.event_id for e in qevs)


def test_extract_call_edges_linear_time_no_per_event_regex_compile() -> None:
    import time
    from prism.skeleton import extract_call_edges

    # 1,500 distinct functions in one large header/file + two unrelated `def main()`
    src_a = "\n".join(f"def fn_{i}(x):\n    return fn_{(i + 1) % 1500}(x) + {i}\n" for i in range(1500))
    src_b = "def main():\n    return 1\n"
    src_c = "def main():\n    return 2\n"
    evs = (*extract_skeleton(src_a, "big.py"), *extract_skeleton(src_b, "b.py"), *extract_skeleton(src_c, "c.py"))
    sources = {"big.py": src_a, "b.py": src_b, "c.py": src_c}
    t0 = time.monotonic()
    edges = extract_call_edges(evs, sources)
    dt = time.monotonic() - t0
    assert dt < 1.0, f"extract_call_edges took {dt:.2f}s on 1500 events (expected < 1.0s)"
    assert "big.py::fn_1" in edges["big.py::fn_0"]
    assert "c.py::main" not in edges.get("b.py::main", ())


def test_tier126_lookml_hlo_asmdef_a3m_appstream_extractors() -> None:
    # 1. LookML / DBML / SQL Dialects (.lkml/.lookml/.dbml/.tsql/.pgsql, #612)
    lk = "view: orders {\n  dimension: id {\n    primary_key: yes\n  }\n  measure: total_usd {\n    type: sum\n  }\n}\n"
    levs = extract_skeleton(lk, "orders.lkml")
    _assert_disjoint_invariants(levs, len(lk.splitlines()))
    assert any("bi:total_usd" in e.event_id for e in levs)

    # 2. ML Compiler & GPU IRs (.hlo/.mhlo/.stablehlo/.tosa/.amdgcn/.nvptx, #613)
    hlo = "HloModule dot_add\n\nENTRY %main (a: f32[4]) -> f32[4] {\n  %p = f32[4] parameter(0)\n  ROOT %r = add(%p, %p)\n}\n"
    hevs = extract_skeleton(hlo, "mod.hlo")
    _assert_disjoint_invariants(hevs, len(hlo.splitlines()))
    assert any("hlo:main" in e.event_id for e in hevs)

    # 3. Unity asmdef / Godot gdextension / RSP (.asmdef/.gdextension/.rsp, #614)
    gd = '[configuration]\nentry_symbol = "init"\n\n[libraries]\nmacos.debug = "lib.dylib"\n'
    gevs = extract_skeleton(gd, "ext.gdextension")
    _assert_disjoint_invariants(gevs, len(gd.splitlines()))
    assert any("eng:libraries" in e.event_id for e in gevs)

    # 4. Protein MSA & Profile-HMM (.a3m/.hhr/.hhm/.pssm/.clustalw/.swiss, #615)
    a3m = ">query\nMKTAYIAKQRQ\n>hit1\nMKTAYIAKQRQ\n>hit2\nMKTA-IAKQRQ\n"
    aevs = extract_skeleton(a3m, "seq.a3m")
    _assert_disjoint_invariants(aevs, len(a3m.splitlines()))
    assert any("msa:hit2" in e.event_id for e in aevs)

    # 5. Linux AppStream / Flatpak / World (.appdata/.metainfo/.flatpakrepo/.lin, #616)
    app = '<component type="desktop">\n  <id>org.example.App</id>\n  <releases>\n    <release version="1.2.0"/>\n  </releases>\n</component>\n'
    xevs = extract_skeleton(app, "app.appdata")
    _assert_disjoint_invariants(xevs, len(app.splitlines()))
    assert any("app:releases" in e.event_id for e in xevs)


def test_julia_short_fn_trailing_equals_multiline_rhs() -> None:
    src = (
        "get_creation_time(metadata::Ptr{Cvoid}) =\n"
        "    unix2datetime(ccall((:readstat_get_creation_time, libreadstat),\n"
        "        UInt, (Ptr{Cvoid},), metadata))\n\n"
        "get_version(metadata::Ptr{Cvoid}) =\n"
        "    ccall((:readstat_version, libreadstat), Cint, (Ptr{Cvoid},), metadata)\n"
    )
    evs = extract_skeleton(src, "wrappers.jl")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id: e for e in evs}
    assert by_id["wrappers.jl::get_creation_time"].start_line == 1
    assert by_id["wrappers.jl::get_creation_time"].end_line == 3
    assert by_id["wrappers.jl::get_version"].start_line == 5
    assert by_id["wrappers.jl::get_version"].end_line == 6


def test_tier127_candbc_tofu_conllu_nef_ipkg_extractors() -> None:
    # 1. Automotive CAN DBC & Drone/ROS Repos (.dbc/.param/.repos/.rosinstall, #617)
    dbc = 'BU_: ECM ABS\n\nBO_ 256 ENGINE_DATA: 8 ECM\n  SG_ RPM : 0|16@1+ (0.25,0) [0|8000] "rpm" ABS\n\nBO_ 512 BRAKE_STATUS: 4 ABS\n  SG_ PRES : 0|16@1+ (1,0) [0|1000] "kPa" ECM\n'
    devs = extract_skeleton(dbc, "car.dbc")
    _assert_disjoint_invariants(devs, len(dbc.splitlines()))
    assert any("can:ENGINE_DATA" in e.event_id for e in devs)
    assert any("can:BRAKE_STATUS" in e.event_id for e in devs)

    # 2. Cloud IaC: OpenTofu / TFTest / Skaffold / Tilt (.tofu/.tftest/.skaffold, #618)
    tofu = 'resource "aws_s3_bucket" "logs" {\n  bucket = "gex"\n}\n\noutput "arn" {\n  value = aws_s3_bucket.logs.arn\n}\n'
    tevs = extract_skeleton(tofu, "infra.tofu")
    _assert_disjoint_invariants(tevs, len(tofu.splitlines()))
    assert any("iac:aws_s3_bucket_logs" in e.event_id for e in tevs)

    # 3. Computational Linguistics & Speech (.conllu/.textgrid/.usfm/.eaf, #619)
    ud = "# sent_id = s1\n1\tHello\thello\tINTJ\t_\t_\t0\troot\t_\t_\n\n# sent_id = s2\n1\tWorld\tworld\tNOUN\t_\t_\t0\troot\t_\t_\n"
    uevs = extract_skeleton(ud, "tree.conllu")
    _assert_disjoint_invariants(uevs, len(ud.splitlines()))
    assert any("ling:s2" in e.event_id for e in uevs)

    # 4. NMR Structural Biology & Diffraction (.nef/.bmrb/.tbl/.xye/.dx, #620)
    nef = "data_nef_my_prot\n\nsave_nef_nmr_meta_data\n  _nef_nmr_meta_data.sf_category nef_nmr_meta_data\nsave_\n"
    nevs = extract_skeleton(nef, "prot.nef")
    _assert_disjoint_invariants(nevs, len(nef.splitlines()))
    assert any("nmr:nef_nmr_meta_data" in e.event_id for e in nevs)

    # 5. Formal-Proof & Package Descriptors (.ipkg/.merlin/.drat/.lrat, #621)
    ipkg = "package prism\nversion = 0.1.0\n\nmodules = Prism.Core\nexecutable = prism\n"
    pevs = extract_skeleton(ipkg, "pkg.ipkg")
    _assert_disjoint_invariants(pevs, len(ipkg.splitlines()))
    assert any("prf:Prism.Core" in e.event_id for e in pevs)


def test_csharp_interpolated_verbatim_multiline_string() -> None:
    """Real-OSS regression (FastGenericNew): `@$"..."` multiline interpolation containing `"..."` must not close the method early."""
    cs_src = (
        "public class FastGen {\n"
        "    public string Generate(bool flag) {\n"
        '        var s = @$"class Foo\n'
        "        {{\n"
        '            public static readonly string X = GetFlags({(flag\n'
        '                ? "BindingFlags.Public | BindingFlags.NonPublic"\n'
        '                : "BindingFlags.Public")});\n'
        '            public static readonly bool FakeInsideString = true;\n'
        '        }}";\n'
        "        return s;\n"
        "    }\n"
        "\n"
        "    public int AfterMethod() {\n"
        "        return 42;\n"
        "    }\n"
        "}\n"
    )
    evs = extract_skeleton(cs_src, "FastGen.cs")
    _assert_disjoint_invariants(evs, len(cs_src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any("FastGen.Generate" in eid for eid in ids)
    assert any("FastGen.AfterMethod" in eid for eid in ids)
    assert not any("FakeInsideString" in eid for eid in ids)
    gen = [e for e in evs if "FastGen.Generate" in e.event_id][0]
    assert gen.start_line == 2 and gen.end_line == 11


def test_tier128_spdx_bsdl_pac_eps_mw_extractors() -> None:
    # 1. Supply-Chain SBOM & SARIF (.spdx/.sarif/.cdx/.vex, #622)
    spdx = "SPDXVersion: SPDX-2.3\nDataLicense: CC0-1.0\n\nPackageName: prism-core\nLicenseID: MIT\n"
    sevs = extract_skeleton(spdx, "bom.spdx")
    _assert_disjoint_invariants(sevs, len(spdx.splitlines()))
    assert any("sbom:prism-core" in e.event_id for e in sevs)

    # 2. IEEE-BSDL JTAG & RF Touchstone (.bsdl/.svf/.s3p, #623)
    bsdl = "entity STM32F4 is\n  attribute BOUNDARY_LENGTH of STM32F4 : entity is 144;\n\n  attribute INSTRUCTION_OPCODE of STM32F4 : entity is\n    \"EXTEST (00000)\";\nend STM32F4;\n"
    bevs = extract_skeleton(bsdl, "chip.bsdl")
    _assert_disjoint_invariants(bevs, len(bsdl.splitlines()))
    assert any("STM32F4" in e.event_id for e in bevs)

    # 3. Browser Proxy-PAC / UserCSS / WARC (.pac/.usercss/.warc, #624)
    pac = "function FindProxyForURL(url, host) {\n  if (shExpMatch(host, '*.internal')) return 'DIRECT';\n  return 'PROXY 10.0.0.1:8080';\n}\n"
    pevs = extract_skeleton(pac, "proxy.pac")
    _assert_disjoint_invariants(pevs, len(pac.splitlines()))
    assert any("FindProxyForURL" in e.event_id for e in pevs)

    # 4. TetGen FEM Mesh & Encapsulated PostScript (.node/.ele/.eps, #625)
    eps = "%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n\n/drawbox { moveto lineto stroke } def\n%%EOF\n"
    eevs = extract_skeleton(eps, "fig.eps")
    _assert_disjoint_invariants(eevs, len(eps.splitlines()))
    assert any("drawbox" in e.event_id for e in eevs)

    # 5. Moodle-GIFT / MediaWiki / Groff (.gift/.mw/.groff, #626)
    mw = "== Overview ==\nPrism indexes 626 languages.\n\n=== Architecture ===\nZero external deps.\n"
    mevs = extract_skeleton(mw, "doc.mw")
    _assert_disjoint_invariants(mevs, len(mw.splitlines()))
    assert any("Architecture" in e.event_id for e in mevs)


def test_tier129_sigma_nml_ulp_viz_scxml_extractors() -> None:
    # 1. Threat-Intel / ClamAV / Osquery (.sigma/.osquery/.ndb/.ioc, #627)
    sig = "title: Suspicious PowerShell\nid: 1234-abcd\ndetection:\n  selection:\n    Image: powershell.exe\n  condition: selection\n"
    sevs = extract_skeleton(sig, "rule.sigma")
    _assert_disjoint_invariants(sevs, len(sig.splitlines()))
    assert any("sec:Suspicious_PowerShell" in e.event_id for e in sevs)

    # 2. CFD / Chemkin / Fortran Namelist (.nml/.su2/.cti/.pqi, #628)
    nml = "&grid_nml\n  nx = 128\n/\n\n&solver_nml\n  cfl = 0.5\n/\n"
    nevs = extract_skeleton(nml, "input.nml")
    _assert_disjoint_invariants(nevs, len(nml.splitlines()))
    assert any("nml:solver_nml" in e.event_id for e in nevs)

    # 3. EAGLE ULP / KiCad DRU / Gerber Job (.ulp/.kicad_dru/.gbrjob, #629)
    dru = '(version 1)\n\n(rule "DiffPair90"\n  (constraint diff_pair_gap (min 0.15mm))\n)\n'
    devs = extract_skeleton(dru, "board.kicad_dru")
    _assert_disjoint_invariants(devs, len(dru.splitlines()))
    assert any("dru:DiffPair90" in e.event_id for e in devs)

    # 4. Declarative Diagrams Vega-Lite / BlockDiag / Nomnoml (.vl/.blockdiag/.nomnoml, #630)
    bd = "blockdiag {\n  A -> B -> C;\n  group {\n    B; C;\n  }\n}\n"
    bevs = extract_skeleton(bd, "arch.blockdiag")
    _assert_disjoint_invariants(bevs, len(bd.splitlines()))
    assert any("diag:blockdiag" in e.event_id for e in bevs)

    # 5. Statecharts & MDE W3C-SCXML / BehaviorTree / ATL (.scxml/.btproj/.atl, #631)
    sc = '<scxml initial="idle">\n  <state id="idle">\n    <transition event="go" target="run"/>\n  </state>\n  <state id="run"/>\n</scxml>\n'
    xevs = extract_skeleton(sc, "fsm.scxml")
    _assert_disjoint_invariants(xevs, len(sc.splitlines()))
    assert any("st:run" in e.event_id for e in xevs)


def test_tier130_easybuild_jscad_dimacs_mkiv_plan_extractors() -> None:
    # 1. HPC EasyBuild / Spack / Conan / Guix (.eb/.spack/.conanfile/.guix, #632)
    eb = 'easyblock = "CMakeMake"\nname = "OpenFOAM"\nversion = "11"\ntoolchain = {"name": "foss", "version": "2023a"}\n'
    eevs = extract_skeleton(eb, "OpenFOAM.eb")
    _assert_disjoint_invariants(eevs, len(eb.splitlines()))
    assert any("pkg:toolchain" in e.event_id for e in eevs)

    # 2. FreeCAD Macro & OpenJSCAD (.fcmacro/.jscad, #633)
    jscad = 'const { cube } = require("@jscad/modeling").primitives;\nfunction main(params) {\n  return cube({ size: 10 });\n}\n'
    jevs = extract_skeleton(jscad, "part.jscad")
    _assert_disjoint_invariants(jevs, len(jscad.splitlines()))
    assert any("cad:main" in e.event_id for e in jevs)

    # 3. SAT-DIMACS & Optimization GMPL/GAMS (.dimacs/.gmpl/.gams/.dat, #634)
    sat = "c 3-SAT instance\np cnf 3 2\n1 -2 0\n2 3 0\n"
    sevs = extract_skeleton(sat, "inst.dimacs")
    _assert_disjoint_invariants(sevs, len(sat.splitlines()))
    assert any("sat:cnf_3" in e.event_id for e in sevs)

    # 4. ConTeXt MkIV/MkXL & Troff-Eqn (.ctx/.mkiv/.mkxl/.eqn, #635)
    mkiv = "\\unexpanded\\def\\prismbox#1{\\framed{#1}}\n\\starttext\n\\section{Overview}\nHello ConTeXt\n\\stoptext\n"
    mevs = extract_skeleton(mkiv, "core.mkiv")
    _assert_disjoint_invariants(mevs, len(mkiv.splitlines()))
    assert any("ctx:prismbox" in e.event_id for e in mevs)

    # 5. QGroundControl Mission Plans & CCSDS Ephemeris (.plan/.mission/.aem, #636)
    plan = '{\n  "fileType": "Plan",\n  "geoFence": {"circles": []},\n  "mission": {"items": []}\n}\n'
    pevs = extract_skeleton(plan, "flight.plan")
    _assert_disjoint_invariants(pevs, len(plan.splitlines()))
    assert any("qgc:mission" in e.event_id for e in pevs)


def test_tier131_aplf_a68_mtr_gel_sdp_extractors() -> None:
    # 1. Dyalog APL Link Source (.aplf/.apln/.aplc, #637)
    apl = ":Namespace Math\n  ∇ r ← Sum v\n    r ← +/v\n  ∇\n:EndNamespace\n"
    aevs = extract_skeleton(apl, "Math.apln")
    _assert_disjoint_invariants(aevs, len(apl.splitlines()))
    assert any("apl:Sum" in e.event_id for e in aevs)

    # 2. Historic Systems Languages Algol68/BCPL/BLISS (.a68/.bcpl/.bli, #638)
    a68 = "PROC gcd = (INT a, b) INT:\n  (b = 0 | a | gcd(b, a MOD b));\n"
    hevs = extract_skeleton(a68, "math.a68")
    _assert_disjoint_invariants(hevs, len(a68.splitlines()))
    assert any("sys:gcd" in e.event_id for e in hevs)

    # 3. id Tech 4 / OGRE 3D Materials (.mtr/.compositor/.overlay, #639)
    mtr = "textures/base/metal_floor\n{\n  diffusemap textures/base/metal_d.tga\n}\n"
    mevs = extract_skeleton(mtr, "base.mtr")
    _assert_disjoint_invariants(mevs, len(mtr.splitlines()))
    assert any("mat:textures_base_metal_floor" in e.event_id for e in mevs)

    # 4. Modern/Graph/CEP Query DSLs (.gel/.yql/.partiql/.epl, #640)
    gel = "module default {\n  type Repo {\n    required name: str;\n  }\n}\n"
    gevs = extract_skeleton(gel, "schema.gel")
    _assert_disjoint_invariants(gevs, len(gel.splitlines()))
    assert any("qry:Repo" in e.event_id for e in gevs)

    # 5. Telecom SDP & Net-Daemon Controls (.sdp/.siv/.radvd/.hostapd, #641)
    sdp = "v=0\no=prism 123 456 IN IP4 127.0.0.1\ns=Stream\nm=video 5004 RTP/AVP 96\n"
    sevs = extract_skeleton(sdp, "call.sdp")
    _assert_disjoint_invariants(sevs, len(sdp.splitlines()))
    assert any("sdp:m_video" in e.event_id for e in sevs)


def test_tier132_jsfx_xul_resource_cicd_spirv_extractors() -> None:
    # 1. REAPER JSFX/EEL2 & DecentSampler (.jsfx/.eel/.dspreset, #642)
    jsfx = "desc:Soft Clipper\n@init\n  gain = 1.0;\nfunction clamp(x) ( max(-1, min(1, x)); );\n@sample\n  spl0 = clamp(spl0 * gain);\n"
    jevs = extract_skeleton(jsfx, "clip.jsfx")
    _assert_disjoint_invariants(jevs, len(jsfx.splitlines()))
    assert any("eel:clamp" in e.event_id for e in jevs)

    # 2. Mozilla XUL/XBL & wxWidgets XRC (.xul/.xbl/.xrc, #643)
    xul = '<window id="main-win">\n  <dialog id="prefs">\n  </dialog>\n</window>\n'
    xevs = extract_skeleton(xul, "app.xul")
    _assert_disjoint_invariants(xevs, len(xul.splitlines()))
    assert any("ui:prefs" in e.event_id for e in xevs)

    # 3. Robot Framework Resource / Karate / BDD (.resource/.karate/.bdd, #644)
    rf = "*** Settings ***\nLibrary    OperatingSystem\n\n*** Keywords ***\nDeploy Prism\n    Log    OK\n"
    revs = extract_skeleton(rf, "common.resource")
    _assert_disjoint_invariants(revs, len(rf.splitlines()))
    assert any("kw:Deploy_Prism" in e.event_id for e in revs)

    # 4. CI/CD Pipelines (.buildkite/.drone/.earthly, #645)
    ci = "steps:\n  - label: Test\n    command: pytest -q\n"
    cevs = extract_skeleton(ci, "ci.buildkite")
    _assert_disjoint_invariants(cevs, len(ci.splitlines()))
    assert any("ci:steps" in e.event_id for e in cevs)

    # 5. GPU SPIR-V / PTXAS / ONNX-Text IR (.spirv/.ptxas/.onnxtxt, #646)
    spv = "%main = OpFunction %void None %fn_type\n  OpReturn\nOpFunctionEnd\n"
    sevs = extract_skeleton(spv, "kern.spirv")
    _assert_disjoint_invariants(sevs, len(spv.splitlines()))
    assert any("spv:main" in e.event_id for e in sevs)


def test_ts_const_multiline_class_expression() -> None:
    """Real-OSS regression (lobe-editor): `export const X: T = class\\n  extends A\\n  implements B\\n{` must not ASI-terminate before `{`."""
    ts_src = (
        "export interface Opts { delay?: number; }\n"
        "\n"
        "export const AutoPlugin: Ctor<Opts> = class\n"
        "  extends KernelPlugin\n"
        "  implements IPlugin<Opts>\n"
        "{\n"
        "  static pluginName = 'AutoPlugin';\n"
        "  run(): void {\n"
        "    console.log('ok');\n"
        "  }\n"
        "};\n"
        "\n"
        "export function helper(): number { return 1; }\n"
    )
    evs = extract_skeleton(ts_src, "index.ts")
    _assert_disjoint_invariants(evs, len(ts_src.splitlines()))
    plug = [e for e in evs if e.event_id.endswith("::AutoPlugin")][0]
    assert plug.kind == "class"
    assert plug.start_line == 3 and plug.end_line == 11
    assert any(e.event_id.endswith("::helper") for e in evs)


def test_tier133_rgbds_bean_hwh_extxyz_onix_extractors() -> None:
    # 1. GameBoy RGBDS / 65816 / ARM Retro Assemblers (.rgbasm/.rgbinc/.65816, #647)
    asm = 'SECTION "Main", ROM0\nStart::\n  ld a, 1\n  ret\n'
    aevs = extract_skeleton(asm, "main.rgbasm")
    _assert_disjoint_invariants(aevs, len(asm.splitlines()))
    assert any("asm:Start" in e.event_id for e in aevs)

    # 2. Beancount Plain-Text Accounting & FpML (.bean/.fpml, #648)
    bean = 'option "title" "Ledger"\n2026-01-01 open Assets:Cash USD\n2026-01-02 * "Coffee"\n  Expenses:Food 5 USD\n'
    bevs = extract_skeleton(bean, "books.bean")
    _assert_disjoint_invariants(bevs, len(bean.splitlines()))
    assert any("bean:2026-01-01_open" in e.event_id for e in bevs)

    # 3. FPGA SoC Hardware Handoff Xilinx-HWH / Intel-Qsys (.hwh/.qsys, #649)
    hwh = '<EDKSYSTEM>\n  <MODULE INSTANCE="axi_dma_0" MODTYPE="axi_dma">\n    <MEMRANGE NAME="Reg"/>\n  </MODULE>\n</EDKSYSTEM>\n'
    hevs = extract_skeleton(hwh, "design.hwh")
    _assert_disjoint_invariants(hevs, len(hwh.splitlines()))
    assert any("soc:axi_dma_0" in e.event_id for e in hevs)

    # 4. Atomistic Extended-XYZ & GROMACS Residue Topology (.extxyz/.rtp, #650)
    rtp = "[ ALA ]\n  [ atoms ]\n    N NH1 -0.47 0\n"
    revs = extract_skeleton(rtp, "amber.rtp")
    _assert_disjoint_invariants(revs, len(rtp.splitlines()))
    assert any("rtp:ALA" in e.event_id for e in revs)

    # 5. Archival & Publishing XML EAD/ONIX/UBL (.ead/.onix/.ubl, #651)
    onix = '<ONIXMessage>\n  <Product id="bk1">\n    <RecordReference>123</RecordReference>\n  </Product>\n</ONIXMessage>\n'
    oevs = extract_skeleton(onix, "cat.onix")
    _assert_disjoint_invariants(oevs, len(onix.splitlines()))
    assert any("xml:ONIXMessage" in e.event_id for e in oevs)


def test_scala3_braceless_enum_indentation() -> None:
    """Real-OSS regression (pencil): Scala 3 colon-indented `enum Foo:` must cover all indented `case` variants."""
    sc_src = (
        "package demo\n\n"
        "enum Code(val value: Int):\n"
        "  case `220` extends Code(220)\n"
        "  case `250` extends Code(250)\n"
        "  case `500`\n"
        "      extends Code(500)\n"
        "  def ok: Boolean = value < 400\n\n"
        "object Code:\n"
        "  def parse(n: Int): Option[Code] = None\n"
    )
    evs = extract_skeleton(sc_src, "Code.scala")
    _assert_disjoint_invariants(evs, len(sc_src.splitlines()))
    enum_ev = [e for e in evs if e.event_id.endswith("::Code")][0]
    assert enum_ev.start_line == 3 and enum_ev.end_line == 8
    obj_evs = [e for e in evs if e.start_line == 10]
    assert len(obj_evs) == 1 and obj_evs[0].end_line == 11


def test_tier134_quadlet_jte_gabc_ncml_gimple_extractors() -> None:
    # 1. Podman Quadlet / Butane / Ignition (.container/.kube/.butane, #652)
    qd = "[Unit]\nDescription=Prism\n\n[Container]\nImage=ghcr.io/prism:latest\n"
    qevs = extract_skeleton(qd, "prism.container")
    _assert_disjoint_invariants(qevs, len(qd.splitlines()))
    assert any("unit:Container" in e.event_id for e in qevs)

    # 2. Java-JTE / Pebble / Phalcon-Volt / Tpl (.jte/.peb/.volt/.tpl, #653)
    jte = '@param String title\n<h1>${title}</h1>\n{{- define "footer" }}\n<footer>ok</footer>\n{{- end }}\n'
    jevs = extract_skeleton(jte, "page.jte")
    _assert_disjoint_invariants(jevs, len(jte.splitlines()))
    assert any("tpl:footer" in e.event_id for e in jevs)

    # 3. Gregorian GABC / PMX / Humdrum (.gabc/.pmx/.humdrum, #654)
    gabc = "name: Kyrie;\nmode: 1;\n%%\n(c4) Ky(f)ri(g)e(h)\n"
    gevs = extract_skeleton(gabc, "kyrie.gabc")
    _assert_disjoint_invariants(gevs, len(gabc.splitlines()))
    assert any("gabc:chant_body" in e.event_id for e in gevs)

    # 4. Geospatial NcML / CityGML / LandXML (.ncml/.citygml/.landxml, #655)
    ncml = '<netcdf>\n  <dimension name="time" length="10"/>\n  <variable name="temp" type="float"/>\n</netcdf>\n'
    nevs = extract_skeleton(ncml, "grid.ncml")
    _assert_disjoint_invariants(nevs, len(ncml.splitlines()))
    assert any("geo:temp" in e.event_id for e in nevs)

    # 5. Compiler IRs GCC-GIMPLE / GHC-STG (.gim/.stg/.s_expr, #656)
    gim = "main (int argc)\n{\n  return 0;\n}\n"
    ievs = extract_skeleton(gim, "dump.gim")
    _assert_disjoint_invariants(ievs, len(gim.splitlines()))
    assert any("ir:main" in e.event_id for e in ievs)


def test_tier135_psql_openinventor_csp_iob_bnfc_extractors() -> None:
    # 1. Analytical/Warehouse SQL (.psql/.duckdb/.trino, #657)
    psql = "\\set ON_ERROR_STOP on\nCREATE TABLE events (id INT, ts TIMESTAMP);\nWITH recent AS (\n  SELECT * FROM events\n)\nSELECT * FROM recent;\n"
    pevs = extract_skeleton(psql, "schema.psql")
    _assert_disjoint_invariants(pevs, len(psql.splitlines()))
    assert any("sql:events" in e.event_id for e in pevs)

    # 2. 3D Scene Graphs OpenInventor/X3DV/OOGL (.iv/.x3dv/.oogl, #658)
    iv = "#Inventor V2.1 ascii\nDEF MainScene Separator {\n  Material { diffuseColor 0.8 0.2 0.2 }\n  Coordinate3 { point [ 0 0 0, 1 0 0 ] }\n}\n"
    ivevs = extract_skeleton(iv, "scene.iv")
    _assert_disjoint_invariants(ivevs, len(iv.splitlines()))
    assert any("sg:MainScene" in e.event_id for e in ivevs)

    # 3. Formal CSP & Web/PKI Security Policies (.csp/.openssl/.acme, #659)
    csp = "channel a, b\nP = a -> b -> P\nassert P :[deadlock free [F]]\n"
    cevs = extract_skeleton(csp, "proto.csp")
    _assert_disjoint_invariants(cevs, len(csp.splitlines()))
    assert any("proc:P" in e.event_id for e in cevs)

    # 4. NLP Sequence Tagging & ML Corpora (.iob/.iob2/.conll03/.brat, #660)
    iob = "-DOCSTART- -X- O\n# sent_id = s1\nJohn\tB-PER\nworks\tO\n"
    nevs = extract_skeleton(iob, "ner.iob2")
    _assert_disjoint_invariants(nevs, len(iob.splitlines()))
    assert any("ml:" in e.event_id for e in nevs)

    # 5. Bioinformatics GFF2/GTF2 & Parser-Gen Menhir/BNFC (.gff2/.gtf2/.bnfc, #661)
    bnfc = "entrypoints Exp ;\nEAdd. Exp ::= Exp \"+\" Exp ;\nEInt. Exp ::= Integer ;\n"
    bevs = extract_skeleton(bnfc, "calc.bnfc")
    _assert_disjoint_invariants(bevs, len(bnfc.splitlines()))
    assert any("bg:EAdd" in e.event_id for e in bevs)


def test_julia_generator_comprehension_and_multiline_const_array() -> None:
    # Real-OSS regression: moleculargraph_jl/src/querycontainment.jl (`for`/`if` inside parenthesized
    # generator expression must NOT increment `end`-block depth) + periodictable_jl/src/elements.jl
    # (multiline `const X = [ ... ]` must span through closing `]`).
    jl = (
        "const DEFAULT_QUERIES = let\n"
        "    terms = Int[]\n"
        "    for rcd in items\n"
        "        t = NamedTuple((Symbol(k), v) for (k, v) in rcd if v > 0)\n"
        "        push!(terms, t)\n"
        "    end\n"
        "    terms\n"
        "end\n\n"
        "function resolve_disjoint(x)\n"
        "    return sum(v for v in x if v != 0)\n"
        "end\n\n"
        "const TABLE = [\n"
        "    (1, \"H\"),\n"
        "    (2, \"He\"),\n"
        "]\n"
    )
    evs = extract_skeleton(jl, "query.jl")
    _assert_disjoint_invariants(evs, len(jl.splitlines()))
    by_sym = {e.event_id.split("::")[-1]: e for e in evs}
    assert "DEFAULT_QUERIES" in by_sym
    assert by_sym["DEFAULT_QUERIES"].start_line == 1 and by_sym["DEFAULT_QUERIES"].end_line == 8
    assert "resolve_disjoint" in by_sym
    assert by_sym["resolve_disjoint"].start_line == 10 and by_sym["resolve_disjoint"].end_line == 12
    assert "TABLE" in by_sym
    assert by_sym["TABLE"].start_line == 14 and by_sym["TABLE"].end_line == 17


def test_tier136_nle_qec_capl_fst_bionetgen_extractors() -> None:
    # 1. Video NLE & VFX Compositing (.nk/.mlt/.fcpxml/.edl, #662)
    nk = "Root {\n inputs 0\n}\nRead {\n file plate.exr\n name ReadPlate\n}\n"
    nevs = extract_skeleton(nk, "comp.nk")
    _assert_disjoint_invariants(nevs, len(nk.splitlines()))
    assert any("nk:Read.ReadPlate" in e.event_id for e in nevs)

    # 2. Quantum QEC & Circuit IR (.stim/.dem/.qasm2/.quil, #663)
    stim = "QUBIT_COORDS(0, 0) 0\nREPEAT 5 {\n  M 0\n  DETECTOR(0, 0) rec[-1]\n}\n"
    sevs = extract_skeleton(stim, "surf.stim")
    _assert_disjoint_invariants(sevs, len(stim.splitlines()))
    assert any("repeat:5" in e.event_id for e in sevs)

    # 3. Automotive CAPL & ODX Diagnostics (.capl/.odx-d/.fibex, #664)
    capl = "variables {\n  int n = 0;\n}\non message 0x100 {\n  n++;\n}\n"
    cevs = extract_skeleton(capl, "ecu.capl")
    _assert_disjoint_invariants(cevs, len(capl.splitlines()))
    assert any("on:message_0x100" in e.event_id for e in cevs)

    # 4. Computational Linguistics FST/Praat/Hunspell (.lexc/.praat/.aff, #665)
    lexc = "Multichar_Symbols +N +Pl\nLEXICON Root\n  cat +N+Pl:s # ;\n"
    levs = extract_skeleton(lexc, "morph.lexc")
    _assert_disjoint_invariants(levs, len(lexc.splitlines()))
    assert any("lexicon:Root" in e.event_id for e in levs)

    # 5. Systems Biology & Neuroscience (.bngl/.ka/.neuroml/.lems, #666)
    bngl = "begin model\nbegin parameters\n  kf 0.1\nend parameters\nbegin reaction rules\n  A() -> B() kf\nend reaction rules\nend model\n"
    bevs = extract_skeleton(bngl, "egfr.bngl")
    _assert_disjoint_invariants(bevs, len(bngl.splitlines()))
    assert any("bngl:reaction_rules" in e.event_id for e in bevs)


def test_tier137_adif_68k_mcrl2_zil_p4info_extractors() -> None:
    # 1. Amateur Radio / Seismology / EPANET (.adi/.stationxml/.epanet, #667)
    epanet = "[TITLE]\nNet1\n[JUNCTIONS]\nJ1 100 0\n[PIPES]\nP1 R1 J1 1000\n"
    eevs = extract_skeleton(epanet, "net1.epanet")
    _assert_disjoint_invariants(eevs, len(epanet.splitlines()))
    assert any("epanet:PIPES" in e.event_id for e in eevs)

    # 2. Retro 68k/8080 Assembly & Chiptune (.s68/.a80/.tic, #668)
    s68 = "    SECTION code\nSTART:\n    MOVE.L #$2000,A7\n    RTS\n"
    aevs = extract_skeleton(s68, "boot.s68")
    _assert_disjoint_invariants(aevs, len(s68.splitlines()))
    assert any("lbl:START" in e.event_id for e in aevs)

    # 3. Process Algebra & SyGuS (.mcrl2/.lnt/.sygus, #669)
    mcrl = "sort D = struct d1 | d2;\nact r, s : D;\nproc S = r(d1) . S;\ninit S;\n"
    mevs = extract_skeleton(mcrl, "abp.mcrl2")
    _assert_disjoint_invariants(mevs, len(mcrl.splitlines()))
    assert any("mcrl2:proc" in e.event_id for e in mevs)

    # 4. Interactive Fiction ZIL / TADS3 / Twine2 (.zil/.t3/.tw2, #670)
    zil = '<GLOBAL SCORE 0>\n<ROOM WEST-OF-HOUSE (DESC "West")>\n<ROUTINE GO () <RTRUE>>\n'
    zevs = extract_skeleton(zil, "zork.zil")
    _assert_disjoint_invariants(zevs, len(zil.splitlines()))
    assert any("zil:routine_GO" in e.event_id for e in zevs)

    # 5. Network Router OS & P4Info/RPKI (.ios/.mikrotik/.p4info, #671)
    p4 = 'pkg_info {\n  arch: "v1model"\n}\ntables {\n  preamble {\n    name: "MyIngress.ipv4_lpm"\n  }\n}\n'
    pevs = extract_skeleton(p4, "l3.p4info")
    _assert_disjoint_invariants(pevs, len(p4.splitlines()))
    assert any("p4:tables.MyIngress.ipv4_lpm" in e.event_id for e in pevs)


def test_tier138_rle_openrc_openair_genexpr_mpost_extractors() -> None:
    # 1. Cellular Automata Golly RLE & Rule (.rle/.rule/.cells, #672)
    rle = "#N Glider\nx = 3, y = 3, rule = B3/S23\nbob$2bo$3o!\n"
    revs = extract_skeleton(rle, "glider.rle")
    _assert_disjoint_invariants(revs, len(rle.splitlines()))
    assert any("rle:3x3_B3_S23" in e.event_id for e in revs)

    # 2. Linux Init & Firewall (.openrc/.dinit/.ufw, #673)
    rc = 'description="OpenSSH"\ndepend() {\n  need net\n}\n'
    ievs = extract_skeleton(rc, "sshd.openrc")
    _assert_disjoint_invariants(ievs, len(rc.splitlines()))
    assert any("init:depend" in e.event_id for e in ievs)

    # 3. Aviation Airspace & Flight Plans (.openair/.fpl/.aixm, #674)
    oa = "AC B\nAN SEATTLE CLASS B\nAL SFC\nAH 10000FT\n"
    aevs = extract_skeleton(oa, "sea.openair")
    _assert_disjoint_invariants(aevs, len(oa.splitlines()))
    assert any("oa:B_SEATTLE_CLASS_B" in e.event_id for e in aevs)

    # 4. Audio DSP GenExpr/Nyquist/Zyn (.genexpr/.nyq/.xiz, #675)
    ge = "Param cutoff(1000);\nonepole(x, c) {\n  return x * c;\n}\n"
    gevs = extract_skeleton(ge, "flt.genexpr")
    _assert_disjoint_invariants(gevs, len(ge.splitlines()))
    assert any("gen:onepole" in e.event_id for e in gevs)

    # 5. MetaPost & PCB Excellon (.mpost/.excellon/.ipc356, #676)
    mp = "prologues := 3;\nbeginfig(1);\n  draw fullcircle scaled 10;\nendfig;\n"
    mevs = extract_skeleton(mp, "fig.mpost")
    _assert_disjoint_invariants(mevs, len(mp.splitlines()))
    assert any("mp:beginfig_1" in e.event_id for e in mevs)


def test_cpp_lowercase_guard_macro_before_namespace() -> None:
    # Real-OSS regression: ddspp_cpp/ddspp.h places lowercase warning-push/pop macros
    # (`ddspp_warning_underlying_enum_type_begin`) alone on a line right before `namespace ddspp {`.
    cpp = (
        "ddspp_warning_begin\n\n"
        "namespace ddspp\n{\n"
        "  struct Header { int magic; };\n"
        "  inline int decode(const Header& h) { return h.magic; }\n"
        "}\n"
        "ddspp_warning_end\n"
    )
    evs = extract_skeleton(cpp, "ddspp.h")
    _assert_disjoint_invariants(evs, len(cpp.splitlines()))
    by_sym = {e.event_id.split("::")[-1]: e for e in evs}
    assert "ddspp" in by_sym and by_sym["ddspp"].kind == "block"
    assert "ddspp.Header" in by_sym and by_sym["ddspp.Header"].kind == "class"
    assert "ddspp.decode" in by_sym and by_sym["ddspp.decode"].kind == "func"


def test_tier139_zmx_gldefs_iso20022_ims_seclang_extractors() -> None:
    # 1. Optical Raytracing Zemax/CODE-V (.zmx/.seq/.len, #677)
    zmx = "VERS 140124\nMODE SEQ\nSURF 0\n  TYPE STANDARD\nSURF 1\n  CURV 0.045\n"
    zevs = extract_skeleton(zmx, "lens.zmx")
    _assert_disjoint_invariants(zevs, len(zmx.splitlines()))
    assert any("opt:SURF_1" in e.event_id for e in zevs)

    # 2. GZDoom Engine Defs (.gldefs/.sbarinfo/.dehacked, #678)
    gld = 'pointlight TORCH {\n  color 1.0 0.6 0.2\n}\nobject Torch {\n  frame TRCH { light TORCH }\n}\n'
    gevs = extract_skeleton(gld, "lights.gldefs")
    _assert_disjoint_invariants(gevs, len(gld.splitlines()))
    assert any("gzd:pointlight_TORCH" in e.event_id for e in gevs)

    # 3. Financial ISO-20022 / FIXML (.iso20022/.pacs/.fixml, #679)
    pacs = "<Document>\n  <FIToFICstmrCdtTrf>\n    <GrpHdr><MsgId>M1</MsgId></GrpHdr>\n  </FIToFICstmrCdtTrf>\n</Document>\n"
    fevs = extract_skeleton(pacs, "pay.pacs")
    _assert_disjoint_invariants(fevs, len(pacs.splitlines()))
    assert any("fin:grphdr" in e.event_id for e in fevs)

    # 4. IBM IMS Mainframe DBD/PSB/MFS (.dbd/.psb/.mfs, #680)
    dbd = "         DBD NAME=ORDERDB,ACCESS=HDAM\n         SEGM NAME=ORDER,BYTES=120\n         DBDGEN\n"
    ievs = extract_skeleton(dbd, "order.dbd")
    _assert_disjoint_invariants(ievs, len(dbd.splitlines()))
    assert any("ims:segm_ORDER" in e.event_id for e in ievs)

    # 5. WAF ModSecurity SecLang & SELinux (.seclang/.modsec/.selinux, #681)
    waf = 'SecRuleEngine On\nSecRule ARGS "@detectSQLi" \\\n  "id:942100,phase:2,deny"\n'
    wevs = extract_skeleton(waf, "crs.seclang")
    _assert_disjoint_invariants(wevs, len(waf.splitlines()))
    assert any("waf:secrule_id_942100" in e.event_id for e in wevs)


def test_tier140_edk2_gap_overpass_uiua_lazarus_extractors() -> None:
    # 1. UEFI TianoCore EDK2 Firmware (.dec/.fdf/.vfr/.uni, #682)
    dec = "[Defines]\n  PACKAGE_NAME = MdePkg\n[Protocols]\n  gEfiGuid = { 0x1, 0x2 }\n"
    devs = extract_skeleton(dec, "MdePkg.dec")
    _assert_disjoint_invariants(devs, len(dec.splitlines()))
    assert any("edk2:Protocols" in e.event_id for e in devs)

    # 2. Computer Algebra Systems GAP/Maple/Singular (.gi/.mpl/.sing, #683)
    gi = "InstallMethod( Size, [ IsGroup ], function(G)\n  return 1;\nend );\nInstallGlobalFunction( OrbitLen, function(G) return 1; end );\n"
    gevs = extract_skeleton(gi, "group.gi")
    _assert_disjoint_invariants(gevs, len(gi.splitlines()))
    assert any("gap:Size" in e.event_id for e in gevs)

    # 3. GIS OverpassQL / CartoCSS / osm2pgsql (.overpassql/.carto/.style, #684)
    oql = '[out:json][timeout:25];\n(\n  node["amenity"="cafe"](47.6,-122.4,47.7,-122.3);\n);\nout body;\n'
    oevs = extract_skeleton(oql, "cafes.overpassql")
    _assert_disjoint_invariants(oevs, len(oql.splitlines()))
    assert any("oql:out_" in e.event_id for e in oevs)

    # 4. Array/Stack/Esoteric Uiua / Forth-FRT (.uiua/.lol/.frt, #685)
    uiua = '~ "math.ua"\n┌─╴Vec\n  Dot ← /+×\n└─╴\nMain ← Vec~Dot [1 2]\n'
    uevs = extract_skeleton(uiua, "vec.uiua")
    _assert_disjoint_invariants(uevs, len(uiua.splitlines()))
    assert any("uiua:Dot" in e.event_id for e in uevs)

    # 5. Lazarus / Oberon / FreePascal (.lpi/.oberon, #686)
    lpi = '<CONFIG>\n  <ProjectOptions>\n    <BuildModes>\n      <Item Name="Release"/>\n    </BuildModes>\n  </ProjectOptions>\n</CONFIG>\n'
    levs = extract_skeleton(lpi, "app.lpi")
    _assert_disjoint_invariants(levs, len(lpi.splitlines()))
    assert any("lpi:item_Release" in e.event_id for e in levs)


def test_tier141_svd_krl_hddl_qtr_freemarker_extractors() -> None:
    # 1. ARM CMSIS-SVD / ATDF / Pack (.svd/.atdf/.pdsc, #687)
    svd = "<device>\n  <name>STM32F4</name>\n  <peripherals>\n    <peripheral>\n      <name>GPIOA</name>\n    </peripheral>\n  </peripherals>\n</device>\n"
    sevs = extract_skeleton(svd, "stm32.svd")
    _assert_disjoint_invariants(sevs, len(svd.splitlines()))
    assert any("svd:peripheral_GPIOA" in e.event_id for e in sevs)

    # 2. Industrial Robotics KRL / RAPID / URScript (.krl/.rapid/.urscript, #688)
    krl = "DEF WELD()\n  PTP HOME\nEND\nGLOBAL DEF CAL()\n  WAIT SEC 1\nEND\n"
    kevs = extract_skeleton(krl, "weld.krl")
    _assert_disjoint_invariants(kevs, len(krl.splitlines()))
    assert any("rob:def_WELD" in e.event_id for e in kevs)

    # 3. Hierarchical AI Planning HDDL / XCSP3 / Gringo (.hddl/.xcsp/.gringo, #689)
    hddl = "(define (domain transport)\n  (:task deliver :parameters (?v))\n  (:action drive :parameters (?v))\n)\n"
    hevs = extract_skeleton(hddl, "trans.hddl")
    _assert_disjoint_invariants(hevs, len(hddl.splitlines()))
    assert any("hddl:task_deliver" in e.event_id for e in hevs)

    # 4. Qtractor DAW & OpenType/CID Font Metrics (.qtr/.cid/.metrics, #690)
    qtr = '<session name="Master">\n  <tracks>\n    <track name="Drums" type="audio"/>\n  </tracks>\n</session>\n'
    qevs = extract_skeleton(qtr, "mix.qtr")
    _assert_disjoint_invariants(qevs, len(qtr.splitlines()))
    assert any("qtr:track_Drums" in e.event_id for e in qevs)

    # 5. JVM Enterprise Web Templates (.tagx/.facelet/.freemarker, #691)
    ftl = '<#import "lib.ftl" as lib>\n<#macro card title>\n  <div>${title}</div>\n</#macro>\n'
    fevs = extract_skeleton(ftl, "page.freemarker")
    _assert_disjoint_invariants(fevs, len(ftl.splitlines()))
    assert any("ftl:macro_card" in e.event_id for e in fevs)


def test_scala3_hkt_extension_and_check_dsl() -> None:
    src = (
        "package demo\n"
        "object Ops {\n"
        "  extension[F[_], K, V](using Monad[F])(self: Cache[F, K, V]) {\n"
        "    def getOrUpdate(k: K): F[V] = {\n"
        "      self.get(k)\n"
        "    }\n"
        "  }\n"
        "}\n"
        "abstract class Suite {\n"
        '  check("appends") { s =>\n'
        "    s.run()\n"
        "  }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "Ops.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any("Ops.ext_Cache.getOrUpdate" in e.event_id for e in evs)
    assert any("Suite.check" in e.event_id for e in evs)


def test_tier142_ice_opf_cgfx_xpr_cfd_extractors() -> None:
    # 1. ZeroC-Ice / Franca IDL (.ice/.fdepl/.rpcl, #692)
    ice = '#include <Ice/Identity.ice>\nmodule Demo {\n  interface Printer {\n    void printString(string s);\n  };\n};\n'
    ievs = extract_skeleton(ice, "Printer.ice")
    _assert_disjoint_invariants(ievs, len(ice.splitlines()))
    assert any("idl:interface_Printer" in e.event_id for e in ievs)

    # 2. EPUB-OPF / NCX / ALTO (.opf/.ncx/.alto, #693)
    opf = '<package version="3.0">\n  <metadata>\n    <dc:title>Book</dc:title>\n  </metadata>\n  <manifest>\n    <item id="ch1" href="c1.xhtml"/>\n  </manifest>\n</package>\n'
    oevs = extract_skeleton(opf, "content.opf")
    _assert_disjoint_invariants(oevs, len(opf.splitlines()))
    assert any("doc:manifest" in e.event_id for e in oevs)

    # 3. GPU CgFX / GLSL-Stage (.cgfx/.glslv/.glslf, #694)
    cgfx = '#include "common.glsli"\nfloat4x4 WVP;\nfloat4 mainPS(float2 uv : TEXCOORD0) : COLOR {\n  return float4(uv, 0, 1);\n}\ntechnique Main {\n  pass P0 {\n    PixelShader = compile ps_3_0 mainPS();\n  }\n}\n'
    cevs = extract_skeleton(cgfx, "mat.cgfx")
    _assert_disjoint_invariants(cevs, len(cgfx.splitlines()))
    assert any("gpu:technique_Main" in e.event_id for e in cevs)

    # 4. Xilinx Vivado XPR / Code::Blocks CBP (.xpr/.vqm/.cbp, #695)
    xpr = '<Project Version="7">\n  <FileSets>\n    <FileSet Name="sources_1" Type="DesignSrcs"/>\n  </FileSets>\n  <Runs>\n    <Run Id="synth_1" Type="Ft3:Synth"/>\n  </Runs>\n</Project>\n'
    xevs = extract_skeleton(xpr, "soc.xpr")
    _assert_disjoint_invariants(xevs, len(xpr.splitlines()))
    assert any("ide:run_synth_1" in e.event_id for e in xevs)

    # 5. OpenFOAM Dict / Fluent CAS (.dict/.cas/.blockmesh, #696)
    foam = 'FoamFile {\n  version 2.0;\n  class dictionary;\n}\nsolvers {\n  p {\n    solver PCG;\n  }\n}\n'
    fevs = extract_skeleton(foam, "fvSolution.dict")
    _assert_disjoint_invariants(fevs, len(foam.splitlines()))
    assert any("foam:solvers" in e.event_id for e in fevs)


def test_scala_nextline_ctor_param_list() -> None:
    src = (
        "package demo\n"
        "abstract class Base[E, S]\n"
        "(\n"
        "  x: Int,\n"
        "  y: String\n"
        ") extends Parent {\n"
        "  def run(): Int = {\n"
        "    x + 1\n"
        "  }\n"
        "}\n"
        "class Sub\n"
        "(\n"
        "  a: Int\n"
        ") {\n"
        "  val k: Int = a\n"
        "}\n"
    )
    evs = extract_skeleton(src, "Base.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any("Base.run" in e.event_id for e in evs)
    assert any("Sub.k" in e.event_id for e in evs)


def test_tier143_proof_md5_autodock_audio_pld_extractors() -> None:
    # 1. Logical Frameworks / Proof IR (.dedukti/.dk/.lambdapi/.ott/.thm, #697)
    lp = "require open Std.Nat;\nsymbol add : N -> N -> N;\ntheorem add_comm (x y : N) : x = y\nbegin\n  reflexivity;\nend;\n"
    pevs = extract_skeleton(lp, "nat.lambdapi")
    _assert_disjoint_invariants(pevs, len(lp.splitlines()))
    assert any("proof:theorem_add_comm" in e.event_id for e in pevs)

    # 2. idTech4 MD5 / LDtk (.md5mesh/.md5anim/.ldtk, #698)
    md5 = 'MD5Version 10\nnumJoints 2\njoints {\n  "origin" -1 ( 0 0 0 ) ( 0 0 0 )\n}\nmesh {\n  shader "hero"\n}\n'
    mevs = extract_skeleton(md5, "hero.md5mesh")
    _assert_disjoint_invariants(mevs, len(md5.splitlines()))
    assert any("md5:joints" in e.event_id for e in mevs)

    # 3. AutoDock / Cheminformatics (.dpf/.gpf/.inchi/.ctab, #699)
    dpf = "autodock_parameter_version 4.2\nreceptor prot.pdbqt\nga_run 50\nanalysis\n"
    devs = extract_skeleton(dpf, "dock.dpf")
    _assert_disjoint_invariants(devs, len(dpf.splitlines()))
    assert any("chem:ga_run" in e.event_id for e in devs)

    # 4. Audio Synth Preset & Sampler (.aupreset/.h2p/.decentsampler/.xpm, #700!)
    ds = '<DecentSampler minVersion="1.0">\n  <groups>\n    <group name="Strings">\n      <sample path="c3.wav"/>\n    </group>\n  </groups>\n</DecentSampler>\n'
    aevs = extract_skeleton(ds, "pad.decentsampler")
    _assert_disjoint_invariants(aevs, len(ds.splitlines()))
    assert any("aud:group_Strings" in e.event_id for e in aevs)

    # 5. Hardware PLD / JTAG STAPL / JEDEC (.stapl/.bsd/.jed/.cupl/.pld, #701!)
    stapl = 'NOTE "CREATOR" "QUARTUS";\nACTION PROGRAM = DO_ERASE;\nPROCEDURE DO_ERASE;\n  STATE RESET;\nENDPROC;\n'
    sevs = extract_skeleton(stapl, "prog.stapl")
    _assert_disjoint_invariants(sevs, len(stapl.splitlines()))
    assert any("pld:procedure_DO_ERASE" in e.event_id for e in sevs)
    jed = "JEDEC file*\nQF2194*\nQP20*\nL0000 11110000*\nC1A2B*\n"
    jevs = extract_skeleton(jed, "gal16v8.jed")
    _assert_disjoint_invariants(jevs, len(jed.splitlines()))
    assert any("jed:QF_2194" in e.event_id for e in jevs)


def test_tier144_ned_spad_vxml_exsd_xslfo_extractors() -> None:
    # 1. OMNeT++ NED (.ned/.omnet, #702)
    ned = "package inet.node;\nimport inet.linklayer.Ieee80211;\nmodule Router {\n  parameters:\n    int mtu = 1500;\n  submodules:\n    nic: Ieee80211;\n}\n"
    nevs = extract_skeleton(ned, "Router.ned")
    _assert_disjoint_invariants(nevs, len(ned.splitlines()))
    assert any("ned:module_Router" in e.event_id for e in nevs)

    # 2. FriCAS / Axiom / Aldor (.spad/.aldor, #703)
    spad = ")abbrev domain POLY Polynomial\nPolynomial(R: Ring): Exports == Implementation where\n  add\n    degree(p: %) == 0\n"
    sevs = extract_skeleton(spad, "poly.spad")
    _assert_disjoint_invariants(sevs, len(spad.splitlines()))
    assert any("spad:domain_Polynomial" in e.event_id for e in sevs)

    # 3. W3C VoiceXML / Speech Grammar (.vxml/.grxml/.ssml, #704)
    vxml = '<vxml version="2.1">\n  <form id="welcome">\n    <field name="pin"/>\n  </form>\n</vxml>\n'
    vevs = extract_skeleton(vxml, "ivr.vxml")
    _assert_disjoint_invariants(vevs, len(vxml.splitlines()))
    assert any("vxml:form_welcome" in e.event_id for e in vevs)

    # 4. Eclipse RCP / OSGi Schema (.exsd/.product/.classpath, #705)
    exsd = '<schema targetNamespace="org.eclipse.ui">\n  <element name="view">\n    <attribute name="id" type="string"/>\n  </element>\n</schema>\n'
    eevs = extract_skeleton(exsd, "views.exsd")
    _assert_disjoint_invariants(eevs, len(exsd.splitlines()))
    assert any("ecl:element_view" in e.event_id for e in eevs)

    # 5. XSL-FO / DITAVal / PDP-11 (.xslfo/.nvdl/.ditaval/.pdp11, #706)
    fo = '<fo:root>\n  <fo:page-sequence master-reference="A4">\n    <fo:flow flow-name="body"/>\n  </fo:page-sequence>\n</fo:root>\n'
    fevs = extract_skeleton(fo, "doc.xslfo")
    _assert_disjoint_invariants(fevs, len(fo.splitlines()))
    assert any("pub:page-sequence_A4" in e.event_id for e in fevs)


def test_julia_at_doc_and_tuple_const() -> None:
    src = (
        "const EMU2019, ESU2019 = EMU, ESU\n"
        '@doc """\n'
        "    turn(U)\n"
        "Complete rotation angle.\n"
        '""" turn\n'
        '@doc """\n'
        "    spat(U)\n"
        "Complete solid angle.\n"
        '""" spat, steradian\n'
    )
    evs = extract_skeleton(src, "units.jl")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any("EMU2019" in e.event_id for e in evs)
    assert any("doc:turn" in e.event_id for e in evs)
    assert any("doc:spat" in e.event_id for e in evs)


def test_tier145_tmdl_fga_pubxml_proguard_dft_extractors() -> None:
    # 1. Power BI TMDL / DAX / PowerQuery (.tmdl/.dax/.pq, #707)
    tmdl = "table Sales\n  measure 'Total Revenue' = SUM(Sales[Amount])\n  column Amount\n    dataType: double\n"
    tevs = extract_skeleton(tmdl, "Sales.tmdl")
    _assert_disjoint_invariants(tevs, len(tmdl.splitlines()))
    assert any("tmdl:measure_Total_Revenue" in e.event_id for e in tevs)

    # 2. Authorization DSLs OpenFGA / CedarSchema / XACML (.fga/.cedarschema/.xacml, #708)
    fga = "model\n  schema 1.1\ntype user\ntype document\n  relations\n    define owner: [user]\n"
    fevs = extract_skeleton(fga, "model.fga")
    _assert_disjoint_invariants(fevs, len(fga.splitlines()))
    assert any("authz:define_owner" in e.event_id for e in fevs)

    # 3. .NET MSBuild Publish & Settings XML (.pubxml/.settings, #709)
    pub = '<Project ToolsVersion="4.0">\n  <PropertyGroup>\n    <PublishProtocol>FileSystem</PublishProtocol>\n  </PropertyGroup>\n  <Target Name="AfterPublish"/>\n</Project>\n'
    pevs = extract_skeleton(pub, "Release.pubxml")
    _assert_disjoint_invariants(pevs, len(pub.splitlines()))
    assert any("msxml:Target_AfterPublish" in e.event_id for e in pevs)

    # 4. Android ProGuard / RenderScript (.proguard/.renderscript, #710)
    pg = "-dontwarn okhttp3.**\n-keep class com.app.Model { *; }\n"
    gevs = extract_skeleton(pg, "rules.proguard")
    _assert_disjoint_invariants(gevs, len(pg.splitlines()))
    assert any("pg:keep_class_com.app.Model" in e.event_id for e in gevs)

    # 5. Quantum DFT & Game Scripting (.abinit/.siesta/.papyrus, #711)
    si = "SystemName Silicon\n%block LatticeVectors\n  0.0 0.5 0.5\n%endblock LatticeVectors\n"
    devs = extract_skeleton(si, "si.siesta")
    _assert_disjoint_invariants(devs, len(si.splitlines()))
    assert any("dft:block_LatticeVectors" in e.event_id for e in devs)


def test_scala3_braceless_match_body() -> None:
    src = (
        "def pEval(env: Env, term: Term): IRPack = term match\n"
        "  case Term.Brk => IRPack(1)\n"
        "  case Term.Num(v) =>\n"
        "    val x = v + 1\n"
        "    IRPack(x)\n"
        "\n"
        "def helper(x: Int): Int = x + 1\n"
    )
    evs = extract_skeleton(src, "Eval.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    pe = [e for e in evs if e.event_id.endswith("::pEval")][0]
    assert pe.start_line == 1 and pe.end_line == 5
    assert any(e.event_id.endswith("::helper") for e in evs)


def test_tier146_javaee_a51_qir_toolchain_lsdyna_extractors() -> None:
    # 1. Java EE / Jakarta XML (.tld/.xjb/.jnlp/.hbm, #712)
    tld = '<taglib version="2.1">\n  <tag>\n    <name>forEach</name>\n    <tag-class>c.ForEachTag</tag-class>\n  </tag>\n</taglib>\n'
    tevs = extract_skeleton(tld, "core.tld")
    _assert_disjoint_invariants(tevs, len(tld.splitlines()))
    assert any("jee:tag_forEach" in e.event_id for e in tevs)

    # 2. Intel 8051 / Motorola 6809 Assembly (.a51/.6809/.8085, #713)
    a51 = "$NOMOD51\nNAME STARTUP\nCSEG AT 0\nMAIN:\n  MOV A, #0FFH\n  SJMP MAIN\n"
    aevs = extract_skeleton(a51, "startup.a51")
    _assert_disjoint_invariants(aevs, len(a51.splitlines()))
    assert any("asm8:MAIN" in e.event_id for e in aevs)

    # 3. Quantum Photonic & Pulse IR (.eqasm/.xbb/.qobj, #714)
    xbb = "name bell\nversion 1.0\ntarget fock (cutoff_dim=5)\nSgate(0.5) | 0\n"
    qevs = extract_skeleton(xbb, "bell.xbb")
    _assert_disjoint_invariants(qevs, len(xbb.splitlines()))
    assert any("qir:name_bell" in e.event_id for e in qevs)

    # 4. Toolchain & Linter Configs (.tool-versions/.mise/.goreleaser, #715)
    tv = "python 3.12.4\nrust 1.80.0\nzig 0.13.0\n"
    cevs = extract_skeleton(tv, "proj.tool-versions")
    _assert_disjoint_invariants(cevs, len(tv.splitlines()))
    assert any("tool:rust" in e.event_id for e in cevs)

    # 5. LS-DYNA Explicit FEA Decks (.lsdyna/.key2/.dat2, #716)
    dyna = "*KEYWORD\n*TITLE\nBumper Impact\n*PART\nBumper\n*CONTROL_TERMINATION\n0.05\n*END\n"
    devs = extract_skeleton(dyna, "crash.lsdyna")
    _assert_disjoint_invariants(devs, len(dyna.splitlines()))
    assert any("dyna:CONTROL_TERMINATION" in e.event_id for e in devs)


def test_tier147_soy_slnx_pvl_bpmn2_swig_extractors() -> None:
    # 1. Google Closure Soy / DustJS (.soy/.dust, #717)
    soy = "{namespace app.ui}\n{template .card}\n  {@param title: string}\n  <h1>{$title}</h1>\n{/template}\n"
    sevs = extract_skeleton(soy, "card.soy")
    _assert_disjoint_invariants(sevs, len(soy.splitlines()))
    assert any("soy:template_card" in e.event_id for e in sevs)

    # 2. Modern .NET Solutions & SQL/Test Projects (.slnx/.sqlproj/.runsettings, #718)
    slnx = '<Solution>\n  <Folder Name="/src/">\n    <Project Path="src/Core.csproj"/>\n  </Folder>\n</Solution>\n'
    nevs = extract_skeleton(slnx, "App.slnx")
    _assert_disjoint_invariants(nevs, len(slnx.splitlines()))
    assert any("sln:Folder_src" in e.event_id for e in nevs)

    # 3. NASA Planetary PVL & IVOA ADQL (.pvl/.adql, #719)
    pvl = "PDS_VERSION_ID = PDS3\nOBJECT = IMAGE\n  LINES = 1024\nEND_OBJECT = IMAGE\n"
    pevs = extract_skeleton(pvl, "mars.pvl")
    _assert_disjoint_invariants(pevs, len(pvl.splitlines()))
    assert any("pvl:object_IMAGE" in e.event_id for e in pevs)

    # 4. OMG BPMN2 / DMN2 / Sirius XML (.bpmn2/.dmn2/.aird, #720)
    bpmn = '<bpmn2:definitions id="d1">\n  <bpmn2:process id="order_proc">\n    <bpmn2:serviceTask id="charge" name="ChargeCard"/>\n  </bpmn2:process>\n</bpmn2:definitions>\n'
    bevs = extract_skeleton(bpmn, "flow.bpmn2")
    _assert_disjoint_invariants(bevs, len(bpmn.splitlines()))
    assert any("bpmn:serviceTask_ChargeCard" in e.event_id for e in bevs)

    # 5. SWIG C/C++ Multi-Language Bridge (.i, #721)
    swig = '%module swigfaiss\n%include "std_vector.i"\n%typemap(in) float* {\n  $1 = NULL;\n}\n%template(FloatVector) std::vector<float>;\nclass IndexFlat {\npublic:\n  void add(int n);\n};\n'
    wevs = extract_skeleton(swig, "faiss.i")
    _assert_disjoint_invariants(wevs, len(swig.splitlines()))
    assert any("swig:template_FloatVector" in e.event_id for e in wevs)


def test_csharp_preprocessor_split_modifier_header() -> None:
    src = (
        "using System;\n"
        "namespace Mono.Math {\n"
        "#if INSIDE_CORLIB\n"
        "    internal\n"
        "#else\n"
        "    public\n"
        "#endif\n"
        "    class BigInteger {\n"
        "        public int Add(int a, int b) {\n"
        "            return a + b;\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "BigInteger.cs")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any("BigInteger.Add" in e.event_id for e in evs)


def test_tier148_ipp_bnd_rnw_rgs_arc_extractors() -> None:
    # 1. C++ Template Implementation Headers (.ipp/.tpp/.tcc/.icc, #722)
    ipp = "namespace math {\ntemplate <typename T>\nT dot(const T* a, const T* b, int n) {\n  T s = 0;\n  for (int i = 0; i < n; ++i) s += a[i] * b[i];\n  return s;\n}\n}\n"
    ievs = extract_skeleton(ipp, "vec.ipp")
    _assert_disjoint_invariants(ievs, len(ipp.splitlines()))
    assert any("math.dot" in e.event_id for e in ievs)

    # 2. OSGi Bnd / Bndtools & Eclipse e4 (.bnd/.bndrun/.e4xmi, #723)
    bnd = "-buildpath: osgi.core\nBundle-SymbolicName: com.demo.core\nExport-Package: com.demo.api\n"
    bevs = extract_skeleton(bnd, "bnd.bnd")
    _assert_disjoint_invariants(bevs, len(bnd.splitlines()))
    assert any("bnd:Export-Package" in e.event_id for e in bevs)

    # 3. Sweave R-LaTeX & Ox/Dynare (.rnw/.ox/.dynare, #724)
    rnw = "\\section{Model}\n<<fit_ols, echo=TRUE>>=\nm <- lm(y ~ x)\n@\n"
    revs = extract_skeleton(rnw, "paper.rnw")
    _assert_disjoint_invariants(revs, len(rnw.splitlines()))
    assert any("rnw:chunk_fit_ols" in e.event_id for e in revs)

    # 4. Windows ATL COM Registry & Unity Animator (.rgs/.controller, #725)
    rgs = "HKCR\n{\n  ForceRemove 'Demo.Server.1' = s 'Demo'\n  {\n    CLSID = s '{1234}'\n  }\n}\n"
    gevs = extract_skeleton(rgs, "com.rgs")
    _assert_disjoint_invariants(gevs, len(rgs.splitlines()))
    assert any("rgs:ForceRemove_Demo.Server.1" in e.event_id for e in gevs)

    # 5. Alternative Lisps Arc / PicoLisp / newLISP (.arc/.picolisp/.newlisp, #726)
    arc = '(require "lib.arc")\n(def fib (n)\n  (if (< n 2) n (+ (fib (- n 1)) (fib (- n 2)))))\n'
    aevs = extract_skeleton(arc, "web.arc")
    _assert_disjoint_invariants(aevs, len(arc.splitlines()))
    assert any("lisp:def_fib" in e.event_id for e in aevs)


def test_tier149_ypp_vdm_ocio_mof_ftlh_extractors() -> None:
    # 1. Bison/Flex C++ & Parser-Gen Specs (.ypp/.lpp/.jison/.sablecc, #727)
    ypp = "%{\n#include <iostream>\n%}\n%token NUM\n%%\nexpr:\n  NUM;\n%%\nvoid yyerror(const char *s) {\n  (void)s;\n}\n"
    yevs = extract_skeleton(ypp, "calc.ypp")
    _assert_disjoint_invariants(yevs, len(ypp.splitlines()))
    assert any("grammar:expr" in e.event_id for e in yevs)

    # 2. VDM / Event-B / KORE Formal Methods (.vdmpp/.bum/.kore, #728)
    vdm = "class Account\ninstance variables\n  bal : nat := 0;\noperations\n  public Deposit : nat ==> ()\n  Deposit(x) == bal := bal + x;\nend Account\n"
    vevs = extract_skeleton(vdm, "bank.vdmpp")
    _assert_disjoint_invariants(vevs, len(vdm.splitlines()))
    assert any("vdm:Deposit" in e.event_id for e in vevs)

    # 3. OpenColorIO / ACES CLF / OpenSim (.ocio/.clf/.osim, #729)
    ocio = "ocio_profile_version: 2\nroles:\n  default: linear\ncolorspaces:\n  - !<ColorSpace>\n    name: ACEScg\n    family: ACES\n"
    oevs = extract_skeleton(ocio, "config.ocio")
    _assert_disjoint_invariants(oevs, len(ocio.splitlines()))
    assert any("ocio:ColorSpace_ACEScg" in e.event_id for e in oevs)

    # 4. CIM/WMI MOF & Windows PS1XML/ResW (.mof/.ps1xml/.resw/.wsc, #730)
    mof = '#pragma namespace("\\\\\\\\.\\\\root\\\\cimv2")\nclass MSFT_Service {\n  string Name;\n};\n'
    mevs = extract_skeleton(mof, "dsc.mof")
    _assert_disjoint_invariants(mevs, len(mof.splitlines()))
    assert any("mof:class_MSFT_Service" in e.event_id for e in mevs)

    # 5. FreeMarker / JSP-Tag / XHTML / Surface Templates (.ftlh/.tag/.xhtml/.sface, #731)
    ftlh = '<#ftl output_format="HTML">\n<#macro card title>\n  <section id="card">${title}</section>\n</#macro>\n'
    fevs = extract_skeleton(ftlh, "card.ftlh")
    _assert_disjoint_invariants(fevs, len(ftlh.splitlines()))
    assert any("ftl:macro_card" in e.event_id for e in fevs)


def test_elixir_multiline_sigil_module_attributes() -> None:
    """Real-OSS Elixir heal: multi-line `@attr ~w(...)a` word-list sigils containing `fn`/`do`/`end`."""
    src = (
        "defmodule SafeParts do\n"
        "  @safe_ops ~w(\n"
        "    Kernel\n"
        "    fn\n"
        "    do\n"
        "    end\n"
        "  )a\n"
        "\n"
        "  def safe_ops, do: @safe_ops\n"
        "end\n"
        "\n"
        "defmodule SecondMod do\n"
        "  def ping, do: :pong\n"
        "end\n"
    )
    evs = extract_skeleton(src, "safe_parts.ex")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.event_id.endswith("SafeParts.safe_ops") and e.start_line == 2 and e.end_line == 7 for e in evs)
    assert any(e.event_id.endswith("SecondMod.ping") for e in evs)


def test_tier150_semweb_hpc_rddl_dox_cake_extractors() -> None:
    # 1. SemWeb ShEx / OBDA / R2RML / DOAP (.shexc/.obda/.r2rml/.doap, #732)
    obda = "[PrefixDeclaration]\nex: http://example.org/\n[MappingDeclaration]\nmappingId m1\ntarget ex:s/{id} a ex:Student .\nsource SELECT id FROM student\n"
    oevs = extract_skeleton(obda, "uni.obda")
    _assert_disjoint_invariants(oevs, len(obda.splitlines()))
    assert any("obda:map_m1" in e.event_id for e in oevs)

    # 2. Parallel HPC X10 / UPC / SAC / Dex (.x10/.upc/.sac/.dex, #733)
    x10 = "package hpc;\npublic class MatMul {\n  public static def dot(a:Rail[Double]):Double {\n    return 0.0;\n  }\n}\n"
    xevs = extract_skeleton(x10, "mat.x10")
    _assert_disjoint_invariants(xevs, len(x10.splitlines()))
    assert any("hpc:def_dot" in e.event_id for e in xevs)

    # 3. Probabilistic Model Checking RDDL / SMC / JANI (.rddl/.smc/.jani, #734)
    rddl = "domain nav_mdp {\n  types { cell : object; };\n  pvariables { at(cell) : { state-fluent, bool, default = false }; };\n  cpfs { at'(?c) = true; };\n}\n"
    revs = extract_skeleton(rddl, "nav.rddl")
    _assert_disjoint_invariants(revs, len(rddl.splitlines()))
    assert any("rddl:domain_nav_mdp" in e.event_id for e in revs)

    # 4. Doxygen & Music Notation (.dox/.doxyfile/.alda/.kern, #735)
    dox = "/**\n * @page intro Introduction\n * @section arch Architecture\n * Details.\n */\n"
    devs = extract_skeleton(dox, "guide.dox")
    _assert_disjoint_invariants(devs, len(dox.splitlines()))
    assert any("dox:page_intro" in e.event_id for e in devs)

    # 5. Build/Task Automation & LDraw / BeanShell (.cake/.nant/.ldr/.mpd/.bsh, #736)
    cake = '#tool nuget:?package=xunit\nTask("Build")\n  .Does(() => {\n    DotNetBuild("./app.sln");\n  });\n'
    cevs = extract_skeleton(cake, "build.cake")
    _assert_disjoint_invariants(cevs, len(cake.splitlines()))
    assert any("cake:Task_Build" in e.event_id for e in cevs)


def test_haskell_ormolu_multiline_instance_header() -> None:
    """Real-OSS Haskell heal: ormolu/fourmolu multi-line `instance\\n  (Ctx ...) =>\\n  Class Type\\n  where`."""
    src = (
        "module TensorSafe.Layers.Conv2D where\n"
        "\n"
        "data Conv2D c f = Conv2D\n"
        "\n"
        "instance\n"
        "  ( KnownNat c,\n"
        "    KnownNat f\n"
        "  ) =>\n"
        "  Layer (Conv2D c f)\n"
        "  where\n"
        "  forward x = x\n"
    )
    evs = extract_skeleton(src, "Conv2D.hs")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.event_id.endswith("instance_Layer") and e.start_line == 5 and e.end_line == 11 for e in evs)


def test_tier151_cds_cspm_ecf_gren_bmx_extractors() -> None:
    # 1. SAP CAP / ABAP CDS & RAP (.cds/.bdef/.ddls, #737)
    cds = "namespace bookshop;\nentity Books {\n  key ID : Integer;\n}\nservice CatalogService {\n  entity Books as projection on bookshop.Books;\n}\n"
    cevs = extract_skeleton(cds, "schema.cds")
    _assert_disjoint_invariants(cevs, len(cds.splitlines()))
    assert any("cds:entity_Books" in e.event_id for e in cevs)

    # 2. Process Algebra CSPm / FSP / LTS (.cspm/.fsp/.lts, #738)
    cspm = "channel lock, unlock\nMUTEX = lock -> unlock -> MUTEX\nassert MUTEX :[deadlock free]\n"
    pevs = extract_skeleton(cspm, "mutex.cspm")
    _assert_disjoint_invariants(pevs, len(cspm.splitlines()))
    assert any("csp:proc_MUTEX" in e.event_id for e in pevs)

    # 3. Eiffel / Lazarus / VB6 Project Specs (.ecf/.lpk/.vbp, #739)
    ecf = '<system name="demo">\n  <target name="demo">\n    <cluster name="src" location=".\\src\\"/>\n  </target>\n</system>\n'
    eevs = extract_skeleton(ecf, "app.ecf")
    _assert_disjoint_invariants(eevs, len(ecf.splitlines()))
    assert any("prj:cluster_src" in e.event_id for e in eevs)

    # 4. Alt-Compile Web & Effect Languages (.litcoffee/.cjsx/.gren/.effekt, #740)
    gren = "module Main exposing (main)\ntype Msg = Click | Reset\nmain : Program {} Int Msg\nmain = Browser.element {}\n"
    gevs = extract_skeleton(gren, "Main.gren")
    _assert_disjoint_invariants(gevs, len(gren.splitlines()))
    assert any("gren:fn_main" in e.event_id for e in gevs)

    # 5. Indie BASICs & Oz (.bmx/.pbi/.mx2/.cxs/.oz, #741)
    bmx = "SuperStrict\nType TPlayer\n  Method Update(dt:Float)\n  End Method\nEnd Type\nFunction InitGame()\nEnd Function\n"
    bevs = extract_skeleton(bmx, "game.bmx")
    _assert_disjoint_invariants(bevs, len(bmx.splitlines()))
    assert any("basic:function_InitGame" in e.event_id for e in bevs)


def test_swift_ocaml_julia_wave157_triple_heal() -> None:
    """Real-OSS Wave 157 triple heal: Swift #\"\"\"...\"\"\"#, OCaml multi-line include (...), Julia top-level let/assign."""
    # 1. Swift extended multi-line raw string property span
    sw = (
        "extension Translations {\n"
        '    static let table = #"""\n'
        "line1\n"
        "line2\n"
        '"""#\n'
        "}\n"
    )
    sevs = extract_skeleton(sw, "Translations.swift")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    assert any(e.event_id.endswith("Translations.table") and e.start_line == 2 and e.end_line == 5 for e in sevs)

    # 2. OCaml multi-line `include (...)` functor application
    ml = (
        "module M = struct\n"
        "  include (\n"
        "    Make\n"
        "      (struct type t = int end)\n"
        "      (struct let x = 1 end))\n"
        "end\n"
    )
    mevs = extract_skeleton(ml, "selective.ml")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    assert any(e.event_id.endswith("M.imports") and e.start_line == 2 and e.end_line == 5 for e in mevs)

    # 3. Julia top-level `name = let ... end` & `name = Call(...)` in non-empty files
    jl = (
        "using LinearAlgebra\n"
        "\n"
        "sys1 = let\n"
        "    a = 1\n"
        "    a + 2\n"
        "end\n"
        "prob1 = ODEProblem(\n"
        "    sys1,\n"
        "    0.0\n"
        ")\n"
    )
    jevs = extract_skeleton(jl, "enright_pryce.jl")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    assert any(e.event_id.endswith("sys1") and e.start_line == 3 and e.end_line == 6 for e in jevs)
    assert any(e.event_id.endswith("prob1") and e.start_line == 7 and e.end_line == 10 for e in jevs)


def test_tier152_nrx_cm_cell_sbe_volume_extractors() -> None:
    # 1. NetRexx / Informix-4GL / JCL Proc (.nrx/.fgl/.proc, #742)
    nrx = "package com.demo\nclass Hello\n  method main(args=String[]) static\n    say 'Hi'\n"
    nevs = extract_skeleton(nrx, "hello.nrx")
    _assert_disjoint_invariants(nevs, len(nrx.splitlines()))
    assert any("rexx:class_Hello" in e.event_id for e in nevs)

    # 2. Standard ML CM / CakeML / VHDL Sim (.cm/.fun/.vho, #743)
    cm = "Library\n  structure Core\nis\n  core.sml\n"
    cevs = extract_skeleton(cm, "sources.cm")
    _assert_disjoint_invariants(cevs, len(cm.splitlines()))
    assert any("smlcm:structure_Core" in e.event_id for e in cevs)

    # 3. nuXmv / CASTEP / VCML Formal-Sci (.nuxmv/.cell/.vcml, #744)
    cell = "%BLOCK LATTICE_CART\n  5.43 0 0\n%ENDBLOCK LATTICE_CART\nKPOINT_MP_GRID : 4 4 4\n"
    kevs = extract_skeleton(cell, "si.cell")
    _assert_disjoint_invariants(kevs, len(cell.splitlines()))
    assert any("castep:block_LATTICE_CART" in e.event_id for e in kevs)

    # 4. OTIO / FIX SBE / ALE / JGF (.otio/.sbe/.ale/.jgf, #745)
    sbe = '<sbe:messageSchema package="fix" id="1">\n  <types>\n    <composite name="Price"/>\n  </types>\n  <sbe:message name="NewOrder" id="10"/>\n</sbe:messageSchema>\n'
    sevs = extract_skeleton(sbe, "order.sbe")
    _assert_disjoint_invariants(sevs, len(sbe.splitlines()))
    assert any("sch:message_NewOrder" in e.event_id for e in sevs)

    # 5. KiCad Lib-Tables / Podman Quadlets / Metalink (.volume/.meta4/.fp-lib-table, #746)
    vol = "[Unit]\nDescription=Data Volume\n[Volume]\nDriver=local\n"
    vevs = extract_skeleton(vol, "app.volume")
    _assert_disjoint_invariants(vevs, len(vol.splitlines()))
    assert any("rc:sec_Volume" in e.event_id for e in vevs)


def test_tier153_hdl_ur_yyp_ridl_amm_extractors() -> None:
    # 1. Functional HDL / SPARK (.clash/.spark/.amaranth, #747)
    clash = "module ALU where\ndata Op = Add | Sub\nlet step x = x\n"
    cevs = extract_skeleton(clash, "alu.clash")
    _assert_disjoint_invariants(cevs, len(clash.splitlines()))
    assert any("hdl:data_Op" in e.event_id for e in cevs)

    # 2. Ur/Web & HPCC ECL (.ur/.urs/.ecl, #748)
    ecl = "EXPORT Layout := RECORD\n  STRING name;\nEND;\nEXPORT Run := DATASET('f', Layout, FLAT);\n"
    eevs = extract_skeleton(ecl, "sales.ecl")
    _assert_disjoint_invariants(eevs, len(ecl.splitlines()))
    assert any("ecl:record_Layout" in e.event_id for e in eevs)

    # 3. Godot GDNative / GameMaker / HXSL (.gdnlib/.yyp/.hxsl, #749)
    gdn = '[general]\nsingleton=false\n[entry]\nX11.64="res://lib.so"\n'
    gevs = extract_skeleton(gdn, "lib.gdnlib")
    _assert_disjoint_invariants(gevs, len(gdn.splitlines()))
    assert any("godot:general_general" in e.event_id for e in gevs)

    # 4. WebRPC RIDL / HL7 CDA / SCAP OCIL (.ridl/.widl/.cda, #750)
    ridl = "webrpc = v1\nname = demo\nstruct User\n  - id: uint64\nservice Api\n  - GetUser(id: uint64) => (user: User)\n"
    revs = extract_skeleton(ridl, "api.ridl")
    _assert_disjoint_invariants(revs, len(ridl.splitlines()))
    assert any("idl:rpc_GetUser" in e.event_id for e in revs)

    # 5. Plan 9 mk / Ammonite / Jake (.mkfile/.amm/.jake, #751 — 751 UNIVERSAL LANGUAGES!)
    mk = "CC=8c\nall:V: main.8\n\t8l -o main main.8\n"
    mevs = extract_skeleton(mk, "build.mkfile")
    _assert_disjoint_invariants(mevs, len(mk.splitlines()))
    assert any("mk:target_all" in e.event_id for e in mevs)


def test_tier154_pyproj_atg_hsp_tbd_nwchem_extractors() -> None:
    # 1. VS Polyglot MSBuild Projects (.pyproj/.njsproj/.esproj, #752)
    pyp = '<Project DefaultTargets="Build">\n  <PropertyGroup>\n    <Name>Demo</Name>\n  </PropertyGroup>\n  <Target Name="BeforeBuild"/>\n</Project>\n'
    pevs = extract_skeleton(pyp, "app.pyproj")
    _assert_disjoint_invariants(pevs, len(pyp.splitlines()))
    assert any("vsproj:Target_BeforeBuild" in e.event_id for e in pevs)

    # 2. Coco/R, TableGen & Citrus Grammars (.atg/.tablegen/.citrus, #753)
    atg = "COMPILER Calc\nCHARACTERS\n  digit = '0'..'9'.\nTOKENS\n  number = digit {digit}.\nPRODUCTIONS\nCalc = number.\nEND Calc.\n"
    aevs = extract_skeleton(atg, "calc.atg")
    _assert_disjoint_invariants(aevs, len(atg.splitlines()))
    assert any("cocor:prod_Calc" in e.event_id for e in aevs)

    # 3. HSPICE/Spectre/Liberty/Silice EDA (.hsp/.silice/.liberty, #754)
    hsp = "* inverter\n.subckt inv in out vdd gnd\n.tran 1p 10n\n.ends\n"
    hevs = extract_skeleton(hsp, "inv.hsp")
    _assert_disjoint_invariants(hevs, len(hsp.splitlines()))
    assert any("spice:subckt_inv" in e.event_id for e in hevs)

    # 4. Apple TBD Stubs, Metal MSL & Packer/Blaze (.tbd/.msl/.blazerc, #755)
    tbd = "--- !tapi-tbd\ntbd-version: 4\ninstall-name: '/usr/lib/libSystem.B.dylib'\nexports:\n  - targets: [ arm64-macos ]\n"
    tevs = extract_skeleton(tbd, "libSystem.tbd")
    _assert_disjoint_invariants(tevs, len(tbd.splitlines()))
    assert any("tbd:install-name" in e.event_id for e in tevs)

    # 5. MD Force-Field Potentials & QChem Decks (.tersoff/.reax/.nwchem, #756)
    nw = "start h2o\ngeometry units angstroms\n  O 0 0 0\nend\nbasis\n  * library 6-31g*\nend\ntask scf\n"
    nevs = extract_skeleton(nw, "water.nwchem")
    _assert_disjoint_invariants(nevs, len(nw.splitlines()))
    assert any("qchem:geometry" in e.event_id for e in nevs)


def test_tier155_master_rdf_isa_dtrace_spin_extractors() -> None:
    # 1. ASP.NET Master / Inkscape INX / Inno ISL (.master/.inx/.isl, #757)
    mas = '<%@ Master Language="C#" Inherits="App.SiteMaster" %>\n<asp:ContentPlaceHolder ID="MainContent" runat="server"/>\n'
    mevs = extract_skeleton(mas, "Site.master")
    _assert_disjoint_invariants(mevs, len(mas.splitlines()))
    assert any("asp:Master_App.SiteMaster" in e.event_id for e in mevs)

    # 2. W3C Semantic Web RDF/OWL (.rdfxml/.turtle/.owl2, #758)
    rdf = '<rdf:RDF>\n  <owl:Class rdf:about="#Person"/>\n  <owl:ObjectProperty rdf:about="#knows"/>\n</rdf:RDF>\n'
    revs = extract_skeleton(rdf, "ont.rdfxml")
    _assert_disjoint_invariants(revs, len(rdf.splitlines()))
    assert any("owl:Class_Person" in e.event_id for e in revs)

    # 3. gem5 ISA / AArch64 / Baksmali (.isa/.aarch64/.baksmali, #759)
    isa = "def template BranchDeclare {{\n  class %(class_name)s;\n}};\ndecode OPCODE {\n  0x0: nop();\n}\n"
    ievs = extract_skeleton(isa, "arm.isa")
    _assert_disjoint_invariants(ievs, len(isa.splitlines()))
    assert any("isa:decode_OPCODE" in e.event_id for e in ievs)

    # 4. DTrace / VTK MultiBlock / LAPW DFT (.dtrace/.vtm/.trc, #760)
    dt = "BEGIN {\n  @c = count();\n}\nsyscall::read:entry {\n  @r[execname] = count();\n}\n"
    devs = extract_skeleton(dt, "io.dtrace")
    _assert_disjoint_invariants(devs, len(dt.splitlines()))
    assert any("dtrace:syscall_read_entry" in e.event_id for e in devs)

    # 5. Parallax Spin / GDMO / PostScript (.spin/.gdmo/.postscript, #761)
    sp = "CON\n  _clkmode = xtal1\nPUB Main\n  dira[16]~~\nPRI Toggle(pin)\n  !outa[pin]\n"
    sevs = extract_skeleton(sp, "blink.spin")
    _assert_disjoint_invariants(sevs, len(sp.splitlines()))
    assert any("spin:PUB_Main" in e.event_id for e in sevs)


def test_tier156_t4_biblatex_aura_drawio_dmm_extractors() -> None:
    # 1. .NET T4 / EDMX / Roslyn Ruleset (.tt/.edmx/.ruleset, #762)
    tt = '<#@ template debug="false" language="C#" #>\n<#@ parameter name="Model" #>\n<#+\npublic string Upper(string s) {\n  return s;\n}\n#>\n'
    tevs = extract_skeleton(tt, "gen.tt")
    _assert_disjoint_invariants(tevs, len(tt.splitlines()))
    assert any("t4:template_template" in e.event_id for e in tevs)
    assert any("t4:fn_Upper" in e.event_id for e in tevs)

    # 2. BibLaTeX Style/Citation/Localization (.bbx/.cbx/.lbx/.ist, #763)
    bbx = "\\ProvidesFile{ieee.bbx}\n\\DeclareBibliographyDriver{article}{\n  \\usebibmacro{bibindex}\n}\n"
    bevs = extract_skeleton(bbx, "ieee.bbx")
    _assert_disjoint_invariants(bevs, len(bbx.splitlines()))
    assert any("biblatex:DeclareBibliographyDriver_article" in e.event_id for e in bevs)

    # 3. Salesforce Aura / Visualforce / RelaxNG (.aura/.vf/.relaxng, #764)
    au = '<aura:component controller="CardCtrl">\n  <aura:attribute name="title" type="String"/>\n  <aura:method name="refresh"/>\n</aura:component>\n'
    aevs = extract_skeleton(au, "Card.aura")
    _assert_disjoint_invariants(aevs, len(au.splitlines()))
    assert any("sfdc:component_CardCtrl" in e.event_id for e in aevs)

    # 4. Draw.io / Excalidraw / V-Ray / Mitsuba (.drawio/.vrscene/.mitsuba, #765)
    dr = '<mxfile>\n  <diagram name="System">\n    <mxGraphModel/>\n  </diagram>\n</mxfile>\n'
    devs = extract_skeleton(dr, "arch.drawio")
    _assert_disjoint_invariants(devs, len(dr.splitlines()))
    assert any("diag:diagram_System" in e.event_id for e in devs)

    # 5. BYOND DMM / KSP Craft / MenuDef / Uncrustify (.dmm/.craft/.uncrustify, #766)
    cr = "ship = MunLander\nPART\n{\n  part = mk1pod\n}\n"
    cevs = extract_skeleton(cr, "ship.craft")
    _assert_disjoint_invariants(cevs, len(cr.splitlines()))
    assert any("ksp:PART" in e.event_id for e in cevs)


def test_csharp_top_level_statements_and_ts_nextline_template_const() -> None:
    # Real-OSS heal 1 (Wave 162 faceaisharp_cs): C# 9+ top-level statements Program.cs
    cs_src = (
        "using System;\n"
        "using System.CommandLine;\n\n"
        "var root = new RootCommand(\"cli\");\n"
        "root.SetAction(_ => 0);\n"
        "return await root.Parse(args).InvokeAsync();\n"
    )
    cs_evs = extract_skeleton(cs_src, "Program.cs")
    _assert_disjoint_invariants(cs_evs, len(cs_src.splitlines()))
    assert any(e.kind == "imports" for e in cs_evs)
    assert any("top_level" in e.event_id for e in cs_evs)

    # Real-OSS heal 2 (Wave 162 chatgl_ts): TS non-exported const with `=\n` template literal
    ts_src = (
        "const fragShader =\n"
        "`precision mediump float;\n"
        "void main() {\n"
        "  gl_FragColor = vec4(1.0);\n"
        "}`;\n\n"
        "export function compile(): void {}\n"
    )
    ts_evs = extract_skeleton(ts_src, "render.ts")
    _assert_disjoint_invariants(ts_evs, len(ts_src.splitlines()))
    assert any(e.event_id.endswith("::fragShader") and e.start_line == 1 and e.end_line == 5 for e in ts_evs)
    assert any(e.event_id.endswith("::compile") for e in ts_evs)


def test_tier157_aadl_lalrpop_tptp_uxntal_deb_extractors() -> None:
    # 1. Modelica / AADL / SysML SSP / Eiffel (.aadl/.mos/.ssd/.eif, #767)
    aadl = "package FlightCtrl\npublic\n  system Autopilot\n    features\n      imu: in data port;\n  end Autopilot;\nend FlightCtrl;\n"
    aevs = extract_skeleton(aadl, "flight.aadl")
    _assert_disjoint_invariants(aevs, len(aadl.splitlines()))
    assert any("aadl:package_FlightCtrl" in e.event_id for e in aevs)

    # 2. Rust LALRPOP / Parol / Alex Grammars (.lalrpop/.parol/.x, #768)
    lp = 'use std::str::FromStr;\ngrammar;\npub Term: i32 = {\n    <n:Num> => n,\n};\nNum: i32 = r"[0-9]+" => i32::from_str(<>).unwrap();\n'
    levs = extract_skeleton(lp, "expr.lalrpop")
    _assert_disjoint_invariants(levs, len(lp.splitlines()))
    assert any("lalrpop:rule_Term" in e.event_id for e in levs)

    # 3. Formal ATP / ZIMPL / Gobra / Twelf (.thf/.gobra/.zimpl/.elf, #769)
    thf = "include('Axioms/SET007+0.ax').\nthf(ax1, axiom, ![X:$i]: (p @ X)).\nthf(conj, conjecture, ?[X:$i]: (p @ X)).\n"
    tevs = extract_skeleton(thf, "prop.thf")
    _assert_disjoint_invariants(tevs, len(thf.splitlines()))
    assert any("tptp:thf_ax1" in e.event_id for e in tevs)

    # 4. Retro Assembly & Embedded Forth (.uxntal/.kick/.sjasm/.gforth, #770)
    uxn = "%EMIT { #18 DEO }\n@on-reset ( -> )\n  #41 EMIT\n  BRK\n@helper ( a -- b )\n  INC JMP2r\n"
    uevs = extract_skeleton(uxn, "kernel.uxntal")
    _assert_disjoint_invariants(uevs, len(uxn.splitlines()))
    assert any("uxn:on-reset" in e.event_id for e in uevs)

    # 5. Debian Packaging & GNOME Schemas (.symbols/.shlibs/.gschema/.gtkrc, #771)
    sym = "libfoo.so.1 libfoo1 #MINVER#\n foo_init@Base 1.0.0\nlibbar.so.2 libbar2 #MINVER#\n bar_exec@Base 2.0.0\n"
    sevs = extract_skeleton(sym, "libfoo.symbols")
    _assert_disjoint_invariants(sevs, len(sym.splitlines()))
    assert any("deb:lib_libfoo.so.1" in e.event_id for e in sevs)


def test_rust_crate_inner_doc_comments() -> None:
    # Real-OSS heal (Milestone Wave 163 avocado_rs & winterfell): crate-level `//!` inner docs
    rs = (
        "// Copyright\n\n"
        "//! # Winterfell STARK prover\n"
        "//!\n"
        "//! Efficient STARK prover and verifier.\n\n"
        "pub mod prover;\n"
        "pub fn verify() -> bool { true }\n"
    )
    evs = extract_skeleton(rs, "src/lib.rs")
    _assert_disjoint_invariants(evs, len(rs.splitlines()))
    assert any(e.kind == "doc" and e.event_id.endswith("::__doc__") and e.start_line == 3 and e.end_line == 5 for e in evs)
    assert any(e.event_id.endswith("::verify") for e in evs)


def test_tier158_eblif_stockholm_sal_xinetd_tads_extractors() -> None:
    # 1. EDA / VLSI EBLIF & CAD Layout Scripts (.eblif/.dru/.cam/.ext, #772)
    eb = ".model alu\n.inputs a b\n.outputs y\n.names a b y\n11 1\n.end\n"
    eevs = extract_skeleton(eb, "alu.eblif")
    _assert_disjoint_invariants(eevs, len(eb.splitlines()))
    assert any("eblif:model_alu" in e.event_id for e in eevs)

    # 2. Computational Chemistry & Stockholm MSA (.stk/.str/.gam/.pwscf, #773)
    stk = "# STOCKHOLM 1.0\n#=GF ID Kinase\n#=GF AC PF00069\nSEQ1 ACDEFGH\n//\n"
    sevs = extract_skeleton(stk, "pfam.stk")
    _assert_disjoint_invariants(sevs, len(stk.splitlines()))
    assert any("stk:ID_Kinase" in e.event_id for e in sevs)

    # 3. REAPER Chains, Nyquist SAL & Troff/Info (.rfxchain/.sal/.info, #774)
    sal = "define function pluck(pitch)\n  return osc(pitch)\nexec play(pluck(60))\n"
    revs = extract_skeleton(sal, "synth.sal")
    _assert_disjoint_invariants(revs, len(sal.splitlines()))
    assert any("sal:define_function_pluck" in e.event_id for e in revs)

    # 4. Classic Unix Daemons & RC Specs (.xinetd/.mbsyncrc/.irbrc/.profile, #775)
    xi = "service ftp\n{\n  disable = no\n  socket_type = stream\n}\n"
    xevs = extract_skeleton(xi, "ftp.xinetd")
    _assert_disjoint_invariants(xevs, len(xi.splitlines()))
    assert any("xinetd:service_ftp" in e.event_id for e in xevs)

    # 5. IF/TADS, Game Scripting & Formal Aliases (.tads/.angelscript/.why3, #776)
    td = "startRoom: Room\n  roomName = 'Cellar'\n;\n+ lamp: LightSource\n;\n"
    tevs = extract_skeleton(td, "dungeon.tads")
    _assert_disjoint_invariants(tevs, len(td.splitlines()))
    assert any("tads:obj_startRoom" in e.event_id for e in tevs)


def test_tier159_kv3_jasm_bgpd_webmanifest_ros_extractors() -> None:
    # 1. Valve Source/Source 2 KV3 & GZDoom (.kv3/.kv/.qci, #777)
    kv = '<!-- kv3 encoding:text:version{e21c7f3c} -->\n{\n  HeroData =\n  {\n    hp = 600\n  }\n}\n'
    kevs = extract_skeleton(kv, "hero.kv3")
    _assert_disjoint_invariants(kevs, len(kv.splitlines()))
    assert any("kv:HeroData" in e.event_id for e in kevs)

    # 2. OpenJDK JASM/JCOD, Krakatau & NXC (.jasm/.jcod/.nxc, #778)
    ja = 'super public class Main version 65:0 {\n  public Method main:"([Ljava/lang/String;)V" stack 2 {\n    return;\n  }\n}\n'
    jevs = extract_skeleton(ja, "Main.jasm")
    _assert_disjoint_invariants(jevs, len(ja.splitlines()))
    assert any("jasm:class_Main" in e.event_id for e in jevs)

    # 3. FRR Routing, Web & Mail Daemons (.bgpd/.varnish/.rspamd, #779)
    bg = "hostname edge-rtr\nrouter bgp 65001\n neighbor 10.0.0.1 remote-as 65002\n!\nroute-map ALLOW permit 10\n"
    bevs = extract_skeleton(bg, "edge.bgpd")
    _assert_disjoint_invariants(bevs, len(bg.splitlines()))
    assert any("frr:router_bgp" in e.event_id for e in bevs)

    # 4. RPM Provisioning & Web/Media Manifests (.webmanifest/.rpmmacros, #780)
    wm = '{\n  "name": "Prism",\n  "short_name": "Prism",\n  "display": "standalone"\n}\n'
    wevs = extract_skeleton(wm, "app.webmanifest")
    _assert_disjoint_invariants(wevs, len(wm.splitlines()))
    assert any("pwa:short_name" in e.event_id for e in wevs)

    # 5. RINEX GNSS, Weather & Roswell/RouterOS (.obs/.nav/.ros, #781)
    rs = '#!/bin/sh\n(defun main (&rest argv)\n  (format t "~A~%" argv))\n'
    revs = extract_skeleton(rs, "cli.ros")
    _assert_disjoint_invariants(revs, len(rs.splitlines()))
    assert any("ros:defun_main" in e.event_id for e in revs)


def test_tier160_pine_kbd_conky_gld_vhdr_extractors() -> None:
    # 1. Quant & Trading DSLs: Pine Script, MQL4/5, AFL (.pine/.mq5/.afl, #782)
    pn = '//@version=5\nindicator("RSI Band", overlay=true)\nemaStep(src, len) =>\n    ta.ema(src, len)\n'
    pevs = extract_skeleton(pn, "rsi.pine")
    _assert_disjoint_invariants(pevs, len(pn.splitlines()))
    assert any("pine:fn_emaStep" in e.event_id for e in pevs)

    # 2. Keyboard Layouts, KMonad, Keyman, XKB & Terminfo (.kbd/.kmn/.xkb, #783)
    kb = "(defcfg process-unmapped-keys yes)\n(defsrc a s d f)\n(deflayer base a s d f)\n"
    kevs = extract_skeleton(kb, "ergo.kbd")
    _assert_disjoint_invariants(kevs, len(kb.splitlines()))
    assert any("kbd:deflayer_base" in e.event_id for e in kevs)

    # 3. Linux Wayland/X11 Window Managers & Desktop Configs (.conkyrc/.fvwm/.jwmrc, #784)
    ck = "conky.config = {\n  update_interval = 1.0\n}\nconky.text = [[\n  CPU: $cpu%\n]]\n"
    cevs = extract_skeleton(ck, "hud.conkyrc")
    _assert_disjoint_invariants(cevs, len(ck.splitlines()))
    assert any("conky:conky.config" in e.event_id for e in cevs)

    # 4. Dynamics X++, Plain-Text Accounting & Linker Scripts (.xpp/.gld/.lcf, #785)
    ld = "MEMORY {\n  program (xr) : ORIGIN = 0x200, LENGTH = 0x2A00\n}\nSECTIONS {\n  .text : { *(.text) }\n}\n"
    levs = extract_skeleton(ld, "pic.gld")
    _assert_disjoint_invariants(levs, len(ld.splitlines()))
    assert any("ld:MEMORY" in e.event_id for e in levs)

    # 5. BrainVision EEG, Bioinformatics, Graphite GDL & AstrOmatic (.vhdr/.vmrk/.gdl, #786)
    bv = "Brain Vision Data Exchange Header File Version 1.0\n[Common Infos]\nDataFile=eeg.eeg\n[Channel Infos]\nCh1=Fp1,,0.1,uV\n"
    bevs = extract_skeleton(bv, "eeg.vhdr")
    _assert_disjoint_invariants(bevs, len(bv.splitlines()))
    assert any("bv:Channel_Infos" in e.event_id for e in bevs)


def test_swift_multiline_generic_and_cpp_attributed_namespace() -> None:
    # Real-OSS heal 1 (Wave 166 stores_swift): Swift multi-line generic class header
    sw = (
        "public final class MultiStore<\n"
        "  Object: Codable & Identifiable\n"
        ">: BaseStore {\n"
        "  public func save(_ obj: Object) throws {\n"
        "    print(obj)\n"
        "  }\n"
        "}\n"
    )
    sevs = extract_skeleton(sw, "MultiStore.swift")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    assert any(e.event_id.endswith("::MultiStore") for e in sevs)
    assert any(e.event_id.endswith("::MultiStore.save") for e in sevs)

    # Real-OSS heal 2 (Wave 166 coasync_cpp): C++ macro-attributed / [[attr]] namespace
    cpp = (
        'namespace COASYNC_ATTR((gnu::visibility("default"))) coasync {\n'
        "  namespace [[nodiscard]] detail {\n"
        "    struct frame {\n"
        "      void resume() {}\n"
        "    };\n"
        "  }\n"
        "}\n"
    )
    cevs = extract_skeleton(cpp, "generator.hpp")
    _assert_disjoint_invariants(cevs, len(cpp.splitlines()))
    assert any("coasync.detail.frame" in e.event_id for e in cevs)
    assert any("resume" in e.event_id for e in cevs)


def test_tier161_vsix_pvtu_tick_sva_vb6_extractors() -> None:
    # 1. Visual Studio VSIX, Templates, Snippets & DGML (.vsixmanifest/.dgml/.snippet, #787)
    vx = '<PackageManifest Version="2.0.0">\n  <Metadata>\n    <Identity Id="Prism.Ext" Version="1.0"/>\n  </Metadata>\n</PackageManifest>\n'
    vevs = extract_skeleton(vx, "ext.vsixmanifest")
    _assert_disjoint_invariants(vevs, len(vx.splitlines()))
    assert any("vs:Identity_Prism.Ext" in e.event_id for e in vevs)

    # 2. CalculiX/Nastran/OpenFOAM FEM & Parallel VTK (.pvtu/.fbd/.case, #788)
    pv = '<VTKFile type="PUnstructuredGrid">\n  <PUnstructuredGrid>\n    <Piece Source="part_0.vtu"/>\n  </PUnstructuredGrid>\n</VTKFile>\n'
    pevs = extract_skeleton(pv, "mesh.pvtu")
    _assert_disjoint_invariants(pevs, len(pv.splitlines()))
    assert any("pvtk:Piece_part_0.vtu" in e.event_id for e in pevs)

    # 3. InfluxDB TICKscript, Painless, Kusto & Rel (.tick/.painless/.kusto/.rel, #789)
    tk = 'dbrp "telegraf"."autogen"\nvar data = stream\n    |from()\n        .measurement(\'cpu\')\n    |alert()\n        .crit(lambda: "usage" > 90)\n'
    tevs = extract_skeleton(tk, "cpu.tick")
    _assert_disjoint_invariants(tevs, len(tk.splitlines()))
    assert any("tick:node_alert" in e.event_id for e in tevs)

    # 4. SystemVerilog Assertions, FPGA Timing & CAB/DDF (.sva/.twr/.ddf, #790)
    sv = "checker bus_chk(clk, req, ack);\n  property req_ack;\n    @(posedge clk) req |-> ##[1:4] ack;\n  endproperty\n  assert property (req_ack);\nendchecker\n"
    sevs = extract_skeleton(sv, "bus.sva")
    _assert_disjoint_invariants(sevs, len(sv.splitlines()))
    assert any("sva:property_req_ack" in e.event_id for e in sevs)

    # 5. Music DSL Aliases & VB6 Text Designers (.chuck/.dsr/.dob, #791)
    vb = 'VERSION 5.00\nBegin VB.UserDocument DocMain\nEnd\nPrivate Sub UserDocument_Show()\n  MsgBox "Hi"\nEnd Sub\n'
    bevs = extract_skeleton(vb, "form.dob")
    _assert_disjoint_invariants(bevs, len(vb.splitlines()))
    assert any("vb:fn_UserDocument_Show" in e.event_id for e in bevs)


def test_tier162_maya_maxima_sgml_podfile_natural_extractors() -> None:
    # 1. Maya ASCII, Photometric IES & 3D ASCII (.ma/.ies/.vta, #792)
    ma = 'requires maya "2024";\ncreateNode transform -n "root";\ncreateNode mesh -n "bodyShape" -p "root";\n'
    mevs = extract_skeleton(ma, "rig.ma")
    _assert_disjoint_invariants(mevs, len(ma.splitlines()))
    assert any("maya:createNode_bodyShape" in e.event_id for e in mevs)

    # 2. Computer Algebra & Econometrics (.maxima/.maple/.gss, #793)
    mx = "square(x) := x^2;\ncube(x) := x^3;\n"
    xevs = extract_skeleton(mx, "poly.maxima")
    _assert_disjoint_invariants(xevs, len(mx.splitlines()))
    assert any("cas:cube" in e.event_id for e in xevs)

    # 3. SGML, S1000D, BITS & Avro Protocol (.sgml/.avpr, #794)
    sg = '<!DOCTYPE book PUBLIC "-//OASIS//DTD DocBook V4.1//EN">\n<book id="manual">\n  <chapter id="intro">\n    <title>Hi</title>\n  </chapter>\n</book>\n'
    sevs = extract_skeleton(sg, "guide.sgml")
    _assert_disjoint_invariants(sevs, len(sg.splitlines()))
    assert any("sgml:chapter_intro" in e.event_id for e in sevs)

    # 4. DevOps IaC Manifests, Xcode Breakpoints & Ignore Specs (.podfile/.xcbkptlist, #795)
    pf = "target 'MyApp' do\n  pod 'Alamofire', '~> 5.8'\nend\n"
    pevs = extract_skeleton(pf, "app.podfile")
    _assert_disjoint_invariants(pevs, len(pf.splitlines()))
    assert any("iac:pod_Alamofire" in e.event_id for e in pevs)

    # 5. Mainframe Natural/FOCUS/ISPF & Thermal Label DSLs (.natural/.tspl, #796)
    nt = "DEFINE DATA\nLOCAL\n1 #X (I4)\nEND-DEFINE\nDEFINE SUBROUTINE CALC\n  ADD 1 TO #X\nEND-SUBROUTINE\n"
    nevs = extract_skeleton(nt, "prog.natural")
    _assert_disjoint_invariants(nevs, len(nt.splitlines()))
    assert any("mf:DEFINE_SUBROUTINE_CALC" in e.event_id for e in nevs)


def test_tier163_netlogo_seatbelt_jakt_fastlane_xmp_extractors() -> None:
    # 1. NetLogo, GAMA & EnergyPlus/gbXML (.nlogo/.gaml/.idf, #797)
    nl = "globals [ max-speed ]\nto setup\n  clear-all\nend\nto-report avg-heading\n  report mean [heading] of turtles\nend\n"
    nevs = extract_skeleton(nl, "flocking.nlogo")
    _assert_disjoint_invariants(nevs, len(nl.splitlines()))
    assert any("nlogo:to-report_avg-heading" in e.event_id for e in nevs)

    # 2. Apple Seatbelt Sandbox, MobileConfig & WAF (.sb/.mobileconfig, #798)
    sb = "(version 1)\n(deny default)\n(define (allow-read p) (allow file-read* (subpath p)))\n"
    sevs = extract_skeleton(sb, "app.sb")
    _assert_disjoint_invariants(sevs, len(sb.splitlines()))
    assert any("sb:" in e.event_id for e in sevs)

    # 3. SerenityOS Jakt, Ante, Zig ZIR & GLE (.jakt/.ante/.zir, #799)
    jk = "struct Vec2 {\n    x: f64\n    y: f64\n}\nfunction dot(a: Vec2, b: Vec2) -> f64 {\n    return a.x * b.x + a.y * b.y\n}\n"
    jevs = extract_skeleton(jk, "vec.jakt")
    _assert_disjoint_invariants(jevs, len(jk.splitlines()))
    assert any("jakt:" in e.event_id and "dot" in e.event_id for e in jevs)

    # 4. Fastlane, Rake, Snakemake & MLproject (.fastfile/.snakefile, #800)
    fl = "platform :ios do\n  lane :beta do\n    build_app\n  end\nend\n"
    fevs = extract_skeleton(fl, "ios.fastfile")
    _assert_disjoint_invariants(fevs, len(fl.splitlines()))
    assert any("lane" in e.event_id or "beta" in e.event_id for e in fevs)

    # 5. Adobe XMP RDF, NASA SPICE & CCSDS KVN (.xmp/.tm, #801 -> 801 UNIVERSAL LANGS!)
    xm = '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n  <rdf:RDF>\n    <rdf:Description rdf:about="#img1"/>\n  </rdf:RDF>\n</x:xmpmeta>\n'
    xevs = extract_skeleton(xm, "photo.xmp")
    _assert_disjoint_invariants(xevs, len(xm.splitlines()))
    assert any("meta:" in e.event_id for e in xevs)


def test_ts_inline_decorator_interleaved_imports_and_cpp_if_zero_unbalanced_braces() -> None:
    # Wave 169 Heal #1: AssemblyScript/TS inline `@lazy export const` followed by `import` must never leak
    # `pending_dec_start` across `imports` (eliminates DISJOINT_INVARIANT_ERR in wasi_shim_ts).
    ts_src = (
        'import { proc_exit } from "./wasi";\n'
        '@lazy export const tempbuf = memory.data(32);\n'
        'import { dtoa } from "util/number";\n'
        'export function wasi_abort(): void {\n'
        '  proc_exit(1);\n'
        '}\n'
    )
    tevs = extract_skeleton(ts_src, "wasi_internal.ts")
    _assert_disjoint_invariants(tevs, len(ts_src.splitlines()))
    assert any(e.event_id.endswith("::tempbuf") and e.start_line == 2 for e in tevs)
    assert any(e.event_id.endswith("::wasi_abort") and e.start_line == 4 for e in tevs)

    # Wave 169 Heal #2: C/C++ `#if 0` block containing unbalanced `} else {` must not prematurely close
    # the enclosing function and swallow subsequent methods into a giant `::else` const (vsgcs_cpp).
    cpp_src = (
        'void MapManipulator::pan(double dx) {\n'
        '  if (dx > 0) {\n'
        '    apply(dx);\n'
        '#if 0\n'
        '  } else {\n'
        '    legacy(dx);\n'
        '  }\n'
        '#endif\n'
        '  }\n'
        '}\n'
        '\n'
        'void MapManipulator::rotate(double dx, double dy) {\n'
        '  spin(dx, dy);\n'
        '}\n'
    )
    cevs = extract_skeleton(cpp_src, "MapManipulator.cpp")
    _assert_disjoint_invariants(cevs, len(cpp_src.splitlines()))
    assert any("MapManipulator.pan" in e.event_id and e.end_line == 10 for e in cevs)
    assert any("MapManipulator.rotate" in e.event_id and e.start_line == 12 for e in cevs)
    assert not any(e.event_id.endswith("::else") for e in cevs)


def test_tier164_defold_arend_uxml_sgdc_coredns_extractors() -> None:
    # 1. Defold Engine Protobuf-Text & Scripts (.collection/.gui_script/.fp, #802)
    df = 'local MAX_HP = 100\nfunction init(self)\n  self.hp = MAX_HP\nend\n'
    devs = extract_skeleton(df, "hud.gui_script")
    _assert_disjoint_invariants(devs, len(df.splitlines()))
    assert any("defold:init" in e.event_id for e in devs)

    # 2. Formal Proof & Hardware Model-Checking DSLs (.ard/.lem/.btor2/.essence, #803)
    ar = "\\import Logic\n\\data Nat | zero | suc Nat\n\\func add (n m : Nat) : Nat => n\n"
    aevs = extract_skeleton(ar, "Nat.ard")
    _assert_disjoint_invariants(aevs, len(ar.splitlines()))
    assert any("arend:func_add" in e.event_id for e in aevs)

    # 3. Unity UXML / UI Toolkit / Timeline & Shader Includes (.uxml/.gdshaderinc, #804)
    ux = '<ui:UXML xmlns:ui="UnityEngine.UIElements">\n  <Style src="panel.uss" />\n  <ui:VisualElement name="root-box" />\n</ui:UXML>\n'
    uevs = extract_skeleton(ux, "panel.uxml")
    _assert_disjoint_invariants(uevs, len(ux.splitlines()))
    assert any("uxml:ui:VisualElement_root-box" in e.event_id for e in uevs)

    # 4. idTech4/Quake, Touchstone RF & SpyGlass SGDC (.sgdc/.af/.s6p, #805)
    sg = "current_design top_soc\nclock -name clk_sys -period 10\nreset -name rst_n -value 0\n"
    sevs = extract_skeleton(sg, "chip.sgdc")
    _assert_disjoint_invariants(sevs, len(sg.splitlines()))
    assert any("sgdc:current_design_top_soc" in e.event_id for e in sevs)

    # 5. Cloud-Native, Procfile, CoreDNS, Snyk & Sys Config (.procfile/.coredns/.snyk, #806)
    cf = ".:53 {\n  errors\n  forward . 1.1.1.1\n}\n"
    cevs = extract_skeleton(cf, "Corefile.coredns")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert any("netcfg:.:53" in e.event_id for e in cevs)


def test_tier165_asam_sublime_intellij_eda_daw_extractors() -> None:
    # 1. ASAM OpenDRIVE/OpenSCENARIO, Webots & ARGoS (.xodr/.wbt/.argos, #807)
    od = '<OpenDRIVE>\n  <header revMajor="1" name="hwy"/>\n  <road name="main_lane" id="1" length="500"/>\n</OpenDRIVE>\n'
    oevs = extract_skeleton(od, "highway.xodr")
    _assert_disjoint_invariants(oevs, len(od.splitlines()))
    assert any("asam:road_main_lane" in e.event_id for e in oevs)

    # 2. Sublime Text / TextMate Grammars & VS Code Workspace (.sublime-syntax/.tmlanguage, #808)
    sb = 'name: MiniRust\nscope: source.minirust\ncontexts:\n  main:\n    - match: "\\bfn\\b"\n'
    sevs = extract_skeleton(sb, "rust.sublime-syntax")
    _assert_disjoint_invariants(sevs, len(sb.splitlines()))
    assert any("sublime:ctx_main" in e.event_id for e in sevs)

    # 3. JetBrains IntelliJ, Eclipse, Xcode Themes & hOCR (.iml/.project/.hocr, #809)
    im = '<module type="JAVA_MODULE">\n  <component name="NewModuleRootManager"/>\n</module>\n'
    ievs = extract_skeleton(im, "app.iml")
    _assert_disjoint_invariants(ievs, len(im.splitlines()))
    assert any("ide:component_NewModuleRootManager" in e.event_id for e in ievs)

    # 4. EDA / FPGA / MCU Embedded Projects & PCB Lihata (.xise/.lht/.cprj, #810)
    lh = "ha:pcb-rnd-board-v8 {\n  ha:data {\n    li:layers {\n    }\n  }\n}\n"
    levs = extract_skeleton(lh, "board.lht")
    _assert_disjoint_invariants(levs, len(lh.splitlines()))
    assert any("lht:ha_pcb-rnd-board-v8" in e.event_id for e in levs)

    # 5. Audio DAW / Max Gen~ DSP / Carla / Hydrogen (.gendsp/.carxp/.h2song, #811)
    cx = '<CARLA-PROJECT VERSION="2.5">\n  <EngineSettings/>\n  <Plugin/>\n</CARLA-PROJECT>\n'
    cevs = extract_skeleton(cx, "rack.carxp")
    _assert_disjoint_invariants(cevs, len(cx.splitlines()))
    assert any("daw:CARLA-PROJECT" in e.event_id for e in cevs)


def test_ts_conditional_return_object_type_and_kotlin_context_receiver_prefix() -> None:
    # Wave 171 Heal #1: TypeScript conditional return type `? { ... } : { ... }` must not truncate function body (ink_picture_ts).
    ts_src = (
        'export function useImage<T extends "pixels" | "png">(mode: T): T extends "png"\n'
        '  ? { imageData: Uint8Array; error: boolean }\n'
        '  : { imageData: string; error: boolean } {\n'
        '  const ok = true;\n'
        '  return { imageData: "" as any, error: !ok };\n'
        '}\n'
    )
    tevs = extract_skeleton(ts_src, "useImage.ts")
    _assert_disjoint_invariants(tevs, len(ts_src.splitlines()))
    assert any(e.event_id.endswith("::useImage") and e.start_line == 1 and e.end_line == 6 for e in tevs)

    # Wave 171 Heal #2: Kotlin `context(KeyNamespace)` receiver prefix preserves attached KDoc above `fun` (anvil_kt).
    kt_src = (
        "package org.example\n"
        "\n"
        "/**\n"
        " * Builds a key inside KeyNamespace.\n"
        " */\n"
        "context(KeyNamespace)\n"
        "inline fun <reified T : Any> buildSimple(): T {\n"
        "  return error(\"todo\")\n"
        "}\n"
    )
    kevs = extract_skeleton(kt_src, "KeyBuilding.kt")
    _assert_disjoint_invariants(kevs, len(kt_src.splitlines()))
    assert any(e.event_id.endswith("::buildSimple") and e.start_line == 3 and e.end_line == 9 for e in kevs)


def test_tier166_natvis_kettle_qgis_iec61850_xasm_extractors() -> None:
    # 1. Visual Studio Natvis, IDA Pro IDC & YARA-L (.natvis/.idc/.yaral, #812)
    nv = '<AutoVisualizer>\n  <Type Name="std::vector&lt;*&gt;">\n    <DisplayString>size</DisplayString>\n  </Type>\n</AutoVisualizer>\n'
    nevs = extract_skeleton(nv, "stl.natvis")
    _assert_disjoint_invariants(nevs, len(nv.splitlines()))
    assert any("re:Type_std::vector" in e.event_id for e in nevs)

    # 2. Pentaho Kettle ETL, SSIS, Tableau & WS-BPEL (.ktr/.twb/.bpel, #813)
    kt = "<transformation>\n  <info><name>etl_orders</name></info>\n  <step>\n    <name>ReadCSV</name>\n  </step>\n</transformation>\n"
    kevs = extract_skeleton(kt, "load.ktr")
    _assert_disjoint_invariants(kevs, len(kt.splitlines()))
    assert any("etl:step_ReadCSV" in e.event_id for e in kevs)

    # 3. QGIS Layout, tldraw Canvas & TileJSON (.qpt/.tldraw/.tilejson, #814)
    qp = '<Layout name="AtlasPrint">\n  <LayoutItem id="legend_box" type="65642"/>\n</Layout>\n'
    qevs = extract_skeleton(qp, "map.qpt")
    _assert_disjoint_invariants(qevs, len(qp.splitlines()))
    assert any("qgis:LayoutItem_legend_box" in e.event_id for e in qevs)

    # 4. IEC 61850 Substation ICD, IEEE HLA FOM & PX4 uORB (.icd/.fom/.uorb, #815)
    ic = '<SCL>\n  <IED name="RELAY_01">\n    <LDevice inst="PROT"/>\n  </IED>\n</SCL>\n'
    ievs = extract_skeleton(ic, "ied.icd")
    _assert_disjoint_invariants(ievs, len(ic.splitlines()))
    assert any("ind:IED_RELAY_01" in e.event_id for e in ievs)

    # 5. ORNL XACC Quantum XASM & MIT Meep/MPB (.xasm/.meep/.mpb, #816)
    xa = "__qpu__ void bell(qreg q) {\n  H(q[0]);\n  CX(q[0], q[1]);\n}\n"
    xevs = extract_skeleton(xa, "bell.xasm")
    _assert_disjoint_invariants(xevs, len(xa.splitlines()))
    assert any("xasm:bell" in e.event_id for e in xevs)


def test_tier167_mjml_xcprivacy_gpml_rproj_cura_extractors() -> None:
    # 1. Mailjet MJML & Web Toolchain Configs (.mjml/.browserslistrc/.swcrc, #817)
    mj = '<mjml>\n  <mj-head>\n    <mj-title>Hi</mj-title>\n  </mj-head>\n  <mj-body>\n    <mj-section css-class="hero"/>\n  </mj-body>\n</mjml>\n'
    mevs = extract_skeleton(mj, "welcome.mjml")
    _assert_disjoint_invariants(mevs, len(mj.splitlines()))
    assert any("mjml:mj-section_hero" in e.event_id for e in mevs)

    # 2. Apple PrivacyInfo .xcprivacy & Xcode .xctestplan (.xcprivacy/.xctestplan/.rsh, #818)
    xp = '<plist version="1.0">\n<dict>\n  <key>NSPrivacyTracking</key>\n  <false/>\n</dict>\n</plist>\n'
    xevs = extract_skeleton(xp, "PrivacyInfo.xcprivacy")
    _assert_disjoint_invariants(xevs, len(xp.splitlines()))
    assert any("apple:NSPrivacyTracking" in e.event_id for e in xevs)

    # 3. Bioinformatics Pathways GPML/KGML & Madagascar RSF (.gpml/.kgml/.rsf, #819)
    gp = '<Pathway Name="Glycolysis">\n  <DataNode TextLabel="Glucose" GraphId="n1"/>\n</Pathway>\n'
    gevs = extract_skeleton(gp, "glycolysis.gpml")
    _assert_disjoint_invariants(gevs, len(gp.splitlines()))
    assert any("bio:DataNode_Glucose" in e.event_id for e in gevs)

    # 4. Visual Studio Packaging/VSTest & RStudio .rproj (.wapproj/.trx/.rproj, #820)
    rp = "Version: 1.0\nRestoreWorkspace: Default\nBuildType: Package\n"
    revs = extract_skeleton(rp, "pkg.rproj")
    _assert_disjoint_invariants(revs, len(rp.splitlines()))
    assert any("rproj:BuildType" in e.event_id for e in revs)

    # 5. 3D Printing Slicer Profiles & CAD Scripts (.curaprofile/.fff/.build123d, #821)
    cp = "[general]\nversion = 4\n[values]\nlayer_height = 0.12\n"
    cevs = extract_skeleton(cp, "pla.curaprofile")
    _assert_disjoint_invariants(cevs, len(cp.splitlines()))
    assert any("slicer:values" in e.event_id for e in cevs)


def test_swift_top_level_main_script_statements() -> None:
    # Wave 173 Heal: Swift top-level executable `main.swift` script emits chunked `top_level` blocks (littleswift_swift).
    sw = (
        "import Foundation\n"
        "let argc = CommandLine.argc\n"
        "if argc <= 1 {\n"
        "  print(\"usage\")\n"
        "} else {\n"
        "  let a = 1\n"
        "  let b = 2\n"
        "  let c = 3\n"
        "  let d = 4\n"
        "  let e = 5\n"
        "  let f = 6\n"
        "  print(a + b + c + d + e + f)\n"
        "}\n"
    )
    sevs = extract_skeleton(sw, "main.swift")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    assert any(e.event_id.endswith("::argc") for e in sevs)
    assert any(e.event_id.endswith("::top_level") and e.start_line == 3 and e.end_line == 13 for e in sevs)


def test_tier168_xtext_kcfg_kte_lyx_quakec_extractors() -> None:
    # 1. Eclipse Xtext, MWE2, OMG SysML v2 & ReqIF (.xtext/.sysml/.reqif, #822)
    xt = "grammar org.demo.Arith with org.eclipse.xtext.common.Terminals\nExpr: Term ('+' Term)*;\n"
    xevs = extract_skeleton(xt, "Arith.xtext")
    _assert_disjoint_invariants(xevs, len(xt.splitlines()))
    assert any("xtext:rule_Expr" in e.event_id for e in xevs)

    # 2. KDE KConfigXT & systemd/udev .hwdb (.kcfg/.kcfgc/.hwdb, #823)
    kc = '<kcfg>\n  <group name="General">\n    <entry name="Theme" type="String"/>\n  </group>\n</kcfg>\n'
    kevs = extract_skeleton(kc, "prefs.kcfg")
    _assert_disjoint_invariants(kevs, len(kc.splitlines()))
    assert any("kcfg:entry_Theme" in e.event_id for e in kevs)

    # 3. JVM Templates (.jspf/.kte/.qute/.pebble/.jad, #824)
    kt = "@import java.util.List\n@param items: List<String>\n<ul></ul>\n"
    tevs = extract_skeleton(kt, "home.kte")
    _assert_disjoint_invariants(tevs, len(kt.splitlines()))
    assert any("kte:import_java.util.List" in e.event_id for e in tevs)

    # 4. LyX Scientific Docs, Julia Weave .jmd & Sweave .snw (.lyx/.jmd/.snw, #825)
    lx = "\\begin_header\n\\textclass article\n\\end_header\n\\begin_body\n\\begin_layout Section\nIntroduction\n\\end_layout\n\\end_body\n"
    levs = extract_skeleton(lx, "paper.lyx")
    _assert_disjoint_invariants(levs, len(lx.splitlines()))
    assert any("lyx:begin_layout_Section_Introduction" in e.event_id for e in levs)

    # 5. QuakeC Headers .qh, Build Engine .con & FOMOD (.qh/.con/.fomod, #826)
    cn = "define MAX_AMMO 200\nstate fire_laser\n  shoot LASER\nends\n"
    cevs = extract_skeleton(cn, "duke.con")
    _assert_disjoint_invariants(cevs, len(cn.splitlines()))
    assert any("con:state_fire_laser" in e.event_id for e in cevs)


def test_kotlin_multiline_string_interpolation_braces() -> None:
    """Wave 174 heal: Kotlin multi-line `${...}` string template must not unbalance enclosing braces."""
    src = (
        "package crypto.test\n\n"
        "val SymmetricTest by suite {\n"
        '    "CBC" - {\n'
        '        withClue(\n'
        '            "KEY: ${\n'
        '                key.toHexString()\n'
        '            }, iv: ${iv.toHexString()}"\n'
        '        ) {\n'
        '            check(true)\n'
        '        }\n'
        '    }\n'
        '    "GCM" - {\n'
        '        check(true)\n'
        '    }\n'
        "}\n"
        "fun trailingHelper(): Int = 42\n"
    )
    evs = extract_skeleton(src, "SymmetricTest.kt")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    sym = [e for e in evs if e.event_id.endswith("::SymmetricTest")]
    assert len(sym) == 1
    assert sym[0].start_line == 3 and sym[0].end_line == 16
    assert any(e.event_id.endswith("::trailingHelper") for e in evs)


def test_tier169_extractors() -> None:
    """Tier-169 (#827-#831 -> 831 Universal Languages, Prism v21.6)."""
    # 1. Petri Net PNML/LoLA/TINA (.pnml/.lola/.tpn, #827)
    pn = '<pnml>\n  <net id="mutex_net">\n    <place id="p0"/>\n    <transition id="t_lock"/>\n  </net>\n</pnml>\n'
    pevs = extract_skeleton(pn, "mutex.pnml")
    _assert_disjoint_invariants(pevs, len(pn.splitlines()))
    assert any("petri:net_mutex_net" in e.event_id for e in pevs)

    # 2. Eclipse BIRT Reports / FOP / JDO (.rptdesign/.rptlibrary/.fop/.jdo, #828)
    bp = '<report>\n  <data-sources>\n    <oda-data-source name="PostgresDS"/>\n  </data-sources>\n  <body>\n    <table name="OrdersTable"/>\n  </body>\n</report>\n'
    bevs = extract_skeleton(bp, "sales.rptdesign")
    _assert_disjoint_invariants(bevs, len(bp.splitlines()))
    assert any("rpt:oda-data-source_PostgresDS" in e.event_id for e in bevs)

    # 3. AngelCode BMFont .fnt & GIMP Palette .gpl (#829)
    fn = 'info face="Arial" size=32\ncommon lineHeight=32\npage id=0 file="pixel_0.png"\nchars count=95\n'
    fevs = extract_skeleton(fn, "pixel.fnt")
    _assert_disjoint_invariants(fevs, len(fn.splitlines()))
    assert any("bmfont:info_L1" in e.event_id for e in fevs)

    gp = 'GIMP Palette\nName: Solarized\nColumns: 8\n# Base tones\n  0  43  54 Base03\n'
    gevs = extract_skeleton(gp, "solarized.gpl")
    _assert_disjoint_invariants(gevs, len(gp.splitlines()))
    assert any("gpl:GIMP_Palette" in e.event_id for e in gevs)

    # 4. FPGA BRAM .bmm/.mmi & SEGGER .jlink (#830)
    jl = 'device STM32F407VG\nsi SWD\nspeed 4000\nerase\nloadfile firmware.hex\nr\ng\nq\n'
    jevs = extract_skeleton(jl, "flash.jlink")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    assert any("jlink:device_L1" in e.event_id for e in jevs)

    # 5. CI/Linter Configs (.nycrc/.mocharc/.url/.adm, #831)
    ny = '{\n  "all": true,\n  "reporter": ["text", "lcov"],\n  "include": ["src/**"]\n}\n'
    nevs = extract_skeleton(ny, "cov.nycrc")
    _assert_disjoint_invariants(nevs, len(ny.splitlines()))
    assert any("cfg:reporter" in e.event_id for e in nevs)


def test_cpp20_trailing_parenthesized_requires_clause_body() -> None:
    """Wave 175 heal: `requires(expr) { body }` must not swallow the function body as a requires-expression."""
    src = (
        "class BoxTree {\n"
        "public:\n"
        "  template<typename Mode>\n"
        "  static BoxTree Create(Mode m) noexcept\n"
        "    requires(HasCreate<Mode> && !IsVoid<Mode>)\n"
        "  {\n"
        "    return BoxTree{};\n"
        "  }\n"
        "  template<typename T>\n"
        "  int measure(T x)\n"
        "    requires requires(T a) { a.size(); }\n"
        "  {\n"
        "    return x.size();\n"
        "  }\n"
        "};\n"
    )
    evs = extract_skeleton(src, "ot_managed.h")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id.split("::")[-1] for e in evs]
    assert "BoxTree.Create" in ids, ids
    assert "BoxTree.measure" in ids, ids


def test_tier170_extractors() -> None:
    """Tier-170 (#832-#836 -> 836 Universal Languages, Prism v21.7)."""
    # 1. ColdFusion / CFML (.cfc/.cfm/.cfml, #832)
    cf = 'component accessors="true" {\n  property string name;\n  public array function listUsers() {\n    return [];\n  }\n}\n'
    cevs = extract_skeleton(cf, "UserService.cfc")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert any("cfc:listUsers" in e.event_id for e in cevs)

    # 2. Maya MEL & 3ds Max MacroScript (.mel/.mcr, #833)
    ml = 'source "commonUtil.mel";\nglobal proc string buildRig(string $root) {\n  return $root;\n}\n'
    mevs = extract_skeleton(ml, "rigTools.mel")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    assert any("mel:proc_buildRig" in e.event_id for e in mevs)

    # 3. Gemini Gemtext & Texinfo (.gmi/.gemtext/.txi, #834)
    gm = "# Capsule Home\n=> /about.gmi About\n```python\nprint(1)\n```\n## Posts\n=> /p1.gmi Post 1\n"
    gevs = extract_skeleton(gm, "index.gmi")
    _assert_disjoint_invariants(gevs, len(gm.splitlines()))
    assert any("gmi:h1_Capsule_Home" in e.event_id for e in gevs)

    # 4. Go HTML Templates & Package Install Hooks (.gohtml/.install, #835)
    gh = '{{define "header"}}\n<header id="top">Hi</header>\n{{end}}\n{{define "body"}}\n<main id="content">Body</main>\n{{end}}\n'
    hevs = extract_skeleton(gh, "layout.gohtml")
    _assert_disjoint_invariants(hevs, len(gh.splitlines()))
    assert any("gohtml:define_header" in e.event_id for e in hevs)

    # 5. Formal PRISM .pctl, mCRL2 .mcf, GXL & Ipe (.pctl/.mcf/.ipe/.gxl, #836)
    pc = 'const int N = 4;\nformula deadlock = "deadlock";\nP>=1 [ F "elected" ]\n'
    pevs = extract_skeleton(pc, "mutex.pctl")
    _assert_disjoint_invariants(pevs, len(pc.splitlines()))
    assert any("pctl:formula_deadlock" in e.event_id for e in pevs)

    # Unicode NFKD heading slug preservation (Wave 176 Worker 1 QA heal)
    ugm = "## Los móviles y ordenadores como habitaciones (segunda parte)\n=> /p2\n"
    ugevs = extract_skeleton(ugm, "post.gmi")
    _assert_disjoint_invariants(ugevs, len(ugm.splitlines()))
    assert any("gmi:h2_Los_moviles_y_ordenadores_como_habitaciones_segunda_parte" in e.event_id for e in ugevs)


def test_tier171_extractors() -> None:
    """Tier-171 (#837-#841 -> 841 Universal Languages, Prism v21.8)."""
    # 1. Draw.io .dio / Papyrus / SBGN (#837)
    di = '<mxfile>\n  <diagram id="d1" name="Pipeline">\n    <mxGraphModel>\n    </mxGraphModel>\n  </diagram>\n</mxfile>\n'
    devs = extract_skeleton(di, "arch.dio")
    _assert_disjoint_invariants(devs, len(di.splitlines()))
    assert any("dio:diagram_d1" in e.event_id for e in devs)

    # 2. LaTeX .clo/.fd/.lco & Gnuplot (#838)
    cl = '\\ProvidesFile{size10.clo}\n\\renewcommand\\normalsize{\\fontsize{10}{12}\\selectfont}\n'
    cevs = extract_skeleton(cl, "size10.clo")
    _assert_disjoint_invariants(cevs, len(cl.splitlines()))
    assert any("clo:ProvidesFile_size10.clo" in e.event_id for e in cevs)

    # 3. Godot Dialogue Manager .dialogue & Quest .aslx (#839)
    dl = '~ start\nGuard: Halt!\n- Bribe => bribe\n~ bribe\nGuard: Fine.\n'
    gdevs = extract_skeleton(dl, "intro.dialogue")
    _assert_disjoint_invariants(gdevs, len(dl.splitlines()))
    assert any("dialogue:node_start" in e.event_id for e in gdevs)

    # 4. VAX MACRO-32 .mar & BLISS (#840)
    mr = '.TITLE BOOT\n.PSECT CODE,EXE\n.ENTRY START,^M<>\n  RET\n'
    mevs = extract_skeleton(mr, "boot.mar")
    _assert_disjoint_invariants(mevs, len(mr.splitlines()))
    assert any("mar:entry_START" in e.event_id for e in mevs)

    # 5. Apache .vhost & XRDML (#841)
    vh = '<VirtualHost *:443>\n  ServerName example.org\n  <Location /api>\n    ProxyPass http://127.0.0.1:8080\n  </Location>\n</VirtualHost>\n'
    vevs = extract_skeleton(vh, "app.vhost")
    _assert_disjoint_invariants(vevs, len(vh.splitlines()))
    assert any("vhost:location_api" in e.event_id for e in vevs)


def test_tier172_extractors() -> None:
    """Tier-172 (#842-#846 -> 846 Universal Languages, Prism v21.9)."""
    # 1. Racket Scribble / Rhombus / SXP (#842)
    sc = "#lang scribble/manual\n@title{Guide}\n@section{API}\n@defproc[(foo [x number?]) number?]{Docs}\n"
    sevs = extract_skeleton(sc, "guide.scrbl")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    assert any("scrbl:defproc_foo" in e.event_id for e in sevs)

    # 2. Spoofax SDF3 / Stratego / Statix / Rascal (#843)
    sd = "module Expr\nimports Common\ncontext-free syntax\n  Exp.Add = <<Exp> + <Exp>>\n"
    sdevs = extract_skeleton(sd, "expr.sdf3")
    _assert_disjoint_invariants(sdevs, len(sd.splitlines()))
    assert any("sdf3:Exp_Add" in e.event_id for e in sdevs)

    # 3. Azure BicepParam / VSCT / Delphi Projects (#844)
    bp = "using './main.bicep'\nparam location = 'westus2'\nparam sku = 'Standard'\n"
    bevs = extract_skeleton(bp, "prod.bicepparam")
    _assert_disjoint_invariants(bevs, len(bp.splitlines()))
    assert any("bicepparam:param_location" in e.event_id for e in bevs)

    # 4. WebGPU WESL / Bluespec BH / Modest (#845)
    wl = "import package::math::dot;\nstruct Vertex { pos: vec3f }\nfn main(v: Vertex) -> vec4f {\n  return vec4f(v.pos, 1.0);\n}\n"
    wevs = extract_skeleton(wl, "shader.wesl")
    _assert_disjoint_invariants(wevs, len(wl.splitlines()))
    assert any("wesl:fn_main" in e.event_id for e in wevs)

    # 5. PMML ML Markup / WKT2 / Toolchain (#846)
    pm = '<PMML version="4.4">\n  <DataDictionary>\n    <DataField name="age"/>\n  </DataDictionary>\n  <TreeModel name="RiskTree">\n  </TreeModel>\n</PMML>\n'
    pevs = extract_skeleton(pm, "tree.pmml")
    _assert_disjoint_invariants(pevs, len(pm.splitlines()))
    assert any("pmml:TreeModel_RiskTree" in e.event_id for e in pevs)


def test_ruby_visibility_def_and_haskell_string_gaps_splices() -> None:
    """Wave 178 heals: Ruby 2.1+ `private def` / `public def`, Haskell §2.6 string gaps, and TH `$(...)` splices."""
    rb = (
        "class Feed\n"
        "  public def series\n"
        "    [1, 2]\n"
        "  end\n"
        "  private def talk(topic)\n"
        "    topic.to_s\n"
        "  end\n"
        "  private def inline_id(x) = x\n"
        "end\n"
    )
    revs = extract_skeleton(rb, "feed.rb")
    _assert_disjoint_invariants(revs, len(rb.splitlines()))
    rids = [e.event_id.split("::")[-1] for e in revs]
    assert "Feed.series" in rids and "Feed.talk" in rids and "Feed.inline_id" in rids, rids

    hs = (
        "module Main where\n\n"
        'defaultShell = "\\\n'
        '\\{-# LANGUAGE TemplateHaskell #-}\\n\\\n'
        '\\"\n\n'
        "main :: IO ()\n"
        "main = pure ()\n\n"
        "$(singletonsOnly [d|\n"
        "  foo :: Int -> Int\n"
        "  foo x = x + 1\n"
        "  |])\n"
    )
    hevs = extract_skeleton(hs, "Main.hs")
    _assert_disjoint_invariants(hevs, len(hs.splitlines()))
    hids = [e.event_id.split("::")[-1] for e in hevs]
    assert "main" in hids and "splice_singletonsOnly" in hids, hids


def test_tier173_extractors() -> None:
    """Tier-173 (#847-#851 -> HISTORIC 851 Universal Languages!! Prism v22.0)."""
    # 1. SAP HANA CDS / ABAP RAP (.asddls/.hdbtable/.xsjs, #847)
    sp = "define root view entity ZI_Order as select from zorders {\n  key order_id\n}\n"
    spevs = extract_skeleton(sp, "zi_order.asddls")
    _assert_disjoint_invariants(spevs, len(sp.splitlines()))
    assert any("asddls:ZI_Order" in e.event_id for e in spevs)

    # 2. LibreOffice XCU / Scribus SLA / ICML (.xcu/.sla/.icml, #848)
    lo = '<oor:component-data oor:name="Common">\n  <node oor:name="Misc">\n    <prop oor:name="UseSystemFileDialog"/>\n  </node>\n</oor:component-data>\n'
    loevs = extract_skeleton(lo, "registry.xcu")
    _assert_disjoint_invariants(loevs, len(lo.splitlines()))
    assert any("xcu:prop_UseSystemFileDialog" in e.event_id for e in loevs)

    # 3. Quantum XSF / DFTB+ HSD / mzIdentML (.xsf/.hsd/.mzid, #849)
    xs = "CRYSTAL\nPRIMVEC\n  2.7 2.7 0.0\nPRIMCOORD\n  2 1\n  Si 0.0 0.0 0.0\n"
    xevs = extract_skeleton(xs, "si.xsf")
    _assert_disjoint_invariants(xevs, len(xs.splitlines()))
    assert any("xsf:xsf_PRIMCOORD" in e.event_id for e in xevs)

    # 4. EDA IPC-2581 / SPICE Analysis (.ipc2581/.meas, #850)
    ip = '<IPC-2581 revision="B">\n  <Ecad name="MainPCB">\n    <Step name="PCB">\n    </Step>\n  </Ecad>\n</IPC-2581>\n'
    ievs = extract_skeleton(ip, "board.ipc2581")
    _assert_disjoint_invariants(ievs, len(ip.splitlines()))
    assert any("ipc2581:Ecad_MainPCB" in e.event_id for e in ievs)

    # 5. Systemd/WireGuard/Workflow XOML/OBO-JSON (.wireguard/.xoml/.obojson, #851)
    wg = "[Interface]\nAddress = 10.0.0.1/24\n[Peer]\nAllowedIPs = 10.0.0.2/32\n"
    wevs = extract_skeleton(wg, "wg0.wireguard")
    _assert_disjoint_invariants(wevs, len(wg.splitlines()))
    assert any("wireguard:sec_Peer" in e.event_id for e in wevs)


def test_elixir_call_attr_and_scala_tuple_val_chisel_when() -> None:
    """Wave 179 heals: Elixir `@attr Mod.fn(...)` / `%Struct{...}` attrs and Scala `val (a, b) = ...` + Chisel `when(...)`."""
    ex = (
        "defmodule StyleMap do\n"
        "  @samba_style Style.make_style(\n"
        "    short_name: \"samba\",\n"
        "    styles: %{keyword: \"#fff\"}\n"
        "  )\n"
        "  def samba_style, do: @samba_style\n"
        "end\n"
    )
    eevs = extract_skeleton(ex, "style_map.ex")
    _assert_disjoint_invariants(eevs, len(ex.splitlines()))
    eids = [e.event_id.split("::")[-1] for e in eevs]
    assert "StyleMap.samba_style" in eids, eids
    assert any(e.start_line == 2 and e.end_line == 5 for e in eevs), eevs

    sc = (
        "class DMA extends Module {\n"
        "  val (loadQ, storeQ) = io.pairs.map { p =>\n"
        "    (p.a, p.b)\n"
        "  }.unzip\n"
        "  when(io.in.fire) {\n"
        "    busy := true.B\n"
        "  }\n"
        "}\n"
    )
    sevs = extract_skeleton(sc, "DMA.scala")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    sids = [e.event_id.split("::")[-1] for e in sevs]
    assert "DMA.loadQ" in sids and "DMA.when" in sids, sids


def test_tier174_extractors() -> None:
    """Tier-174 (#852-#856 -> 856 Universal Languages, Prism v22.1)."""
    # 1. Erlang Leex/Yecc/ErlyDTL (.xrl/.yrl/.dtl, #852)
    yr = "Nonterminals expr.\nTerminals int '+'.\nRootsymbol expr.\nexpr -> int : '$1'.\nErlang code.\n"
    yevs = extract_skeleton(yr, "expr.yrl")
    _assert_disjoint_invariants(yevs, len(yr.splitlines()))
    assert any("yrl:Rootsymbol" in e.event_id for e in yevs)

    # 2. ATS2 / Clean / Oberon / Curry (.ats/.ob/.clean, #853)
    at = 'staload "prelude/SATS/list.sats"\nfun sum(n: int): int = n\n'
    aevs = extract_skeleton(at, "vec.ats")
    _assert_disjoint_invariants(aevs, len(at.splitlines()))
    assert any("ats:fun_sum" in e.event_id for e in aevs)

    # 3. LuxRender Scene DSL & Interactive Geometry (.lxs/.kig, #854)
    lx = 'Camera "perspective"\nWorldBegin\nMakeNamedMaterial "matte_red"\nShape "mesh"\nWorldEnd\n'
    levs = extract_skeleton(lx, "cornell.lxs")
    _assert_disjoint_invariants(levs, len(lx.splitlines()))
    assert any("lxs:MakeNamedMaterial_matte_red" in e.event_id for e in levs)

    # 4. Phylogenetics & HMMER (.mrbayes/.hmmer, #855)
    mb = "begin data;\n  dimensions ntax=4;\nend;\nbegin mrbayes;\n  mcmc ngen=10000;\nend;\n"
    mevs = extract_skeleton(mb, "phylo.mrbayes")
    _assert_disjoint_invariants(mevs, len(mb.splitlines()))
    assert any("mrbayes:begin_mrbayes" in e.event_id for e in mevs)

    # 5. JetBrains .icls / Sublime / jBPM jPDL / WMLScript (#856)
    ic = '<scheme name="Darcula">\n  <colors>\n    <option name="CARET_COLOR" value="bbbbbb"/>\n  </colors>\n</scheme>\n'
    ievs = extract_skeleton(ic, "darcula.icls")
    _assert_disjoint_invariants(ievs, len(ic.splitlines()))
    assert any("icls:option_CARET_COLOR" in e.event_id for e in ievs)


def test_ocaml_ppx_let_and_julia_multiline_export_block_comment_pluto() -> None:
    """Wave 180 heals: OCaml PPX `let%expect_test`, Julia multi-line `export` + `#=...=#` leading comments + Pluto.jl notebooks."""
    ml = (
        "open Core\n\n"
        'let%expect_test "Basic tensor usage" =\n'
        "  print_endline \"ok\";\n"
        "  [%expect {| ok |}]\n"
        ";;\n\n"
        "let%expect_test _ =\n"
        "  print_endline \"anon\"\n"
        ";;\n"
    )
    mevs = extract_skeleton(ml, "torch_refcount_tests.ml")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    mids = [e.event_id.split("::")[-1] for e in mevs]
    assert "expect_test_Basic_tensor_usage" in mids, mids
    assert "expect_test" in mids, mids

    jl = (
        "module GitHub\n\n"
        "export # owners.jl\n"
        "       Owner,\n"
        "       whoami\n\n"
        "#=\n"
        "Wolfram derivation\n"
        "=#\n"
        "function kern(x)\n"
        "    return x + 1\n"
        "end\n"
        "end\n"
    )
    jevs = extract_skeleton(jl, "GitHub.jl")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    assert any(e.kind == "imports" and e.start_line == 3 and e.end_line == 5 for e in jevs), jevs
    assert any(e.event_id.endswith("::GitHub.kern") and e.start_line == 7 and e.end_line == 12 for e in jevs), jevs

    pluto = (
        "### A Pluto.jl notebook ###\n"
        "# v0.19.0\n\n"
        "using Markdown\n\n"
        "# ╔═╡ 14c4144e-abc0-4802-8b26-f8f6f6a0ddc0\n"
        'md"# Design\nNotes"\n\n'
        "# ╔═╡ bc0da6fe-5b09-4d49-9bd8-e0530fac0186\n"
        "function sample(x)\n  x + 1\nend\n\n"
        "# ╔═╡ Cell order:\n"
        "# ╟─14c4144e-abc0-4802-8b26-f8f6f6a0ddc0\n"
    )
    pevs = extract_skeleton(pluto, "design.jl")
    _assert_disjoint_invariants(pevs, len(pluto.splitlines()))
    pids = [e.event_id.split("::")[-1] for e in pevs]
    assert "pluto_header" in pids and "md_Design" in pids and "sample" in pids and "pluto_cell_order" in pids, pids


def test_tier175_extractors() -> None:
    """Tier-175 (#857-#861 -> 861 Universal Languages, Prism v22.2)."""
    # 1. Qt QML Metadata & wxFormBuilder (.qmltypes/.fbp, #857)
    qm = 'import QtQuick.tooling 1.2\nModule {\n  Component {\n    name: "QQuickItem"\n    Method { name: "update" }\n  }\n}\n'
    qevs = extract_skeleton(qm, "plugins.qmltypes")
    _assert_disjoint_invariants(qevs, len(qm.splitlines()))
    assert qevs

    # 2. Linux Distro Repo & Ignition (.repo/.ign, #858)
    rp = "[fedora]\nname=Fedora\nbaseurl=https://example.org/fedora\n[updates]\nname=Updates\n"
    revs = extract_skeleton(rp, "fedora.repo")
    _assert_disjoint_invariants(revs, len(rp.splitlines()))
    assert any("updates" in e.event_id.lower() for e in revs)

    # 3. Picat / Bosque / C2 / Tonel (.pi/.bsq/.c2/.tonel, #859)
    pi = "import cp.\nmain =>\n  X :: 1..9,\n  solve([X]).\n"
    pevs = extract_skeleton(pi, "sudoku.pi")
    _assert_disjoint_invariants(pevs, len(pi.splitlines()))
    assert any("main" in e.event_id.lower() for e in pevs)

    # 4. SCons / Boost.Build / Tup (.sconstruct/.bjam/.tup, #860)
    sc = "Import('env')\ndef build_lib(e):\n    return e.StaticLibrary('core', ['a.c'])\n"
    sevs = extract_skeleton(sc, "app.sconstruct")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    assert any("build_lib" in e.event_id for e in sevs)

    # 5. OPeNDAP / PREMIS Archival XML (.das/.premis, #861)
    da = "Attributes {\n  NC_GLOBAL {\n    String title \"SST\";\n  }\n}\n"
    devs = extract_skeleton(da, "sst.das")
    _assert_disjoint_invariants(devs, len(da.splitlines()))
    assert any("NC_GLOBAL" in e.event_id for e in devs)


def test_ruby_toplevel_dsl_do_block_after_require() -> None:
    """Wave 181 heal: Ruby top-level `Rails.application.configure do ... end` DSL blocks after `require`."""
    rb = (
        'require "active_support/core_ext/integer/time"\n\n'
        "Rails.application.configure do\n"
        "  config.eager_load = true\n"
        "  config.log_level = :info\n"
        "end\n"
    )
    revs = extract_skeleton(rb, "production.rb")
    _assert_disjoint_invariants(revs, len(rb.splitlines()))
    assert revs[0].kind == "imports" and revs[0].end_line == 1
    assert any(e.kind == "block" and "Rails.application.configure" in e.event_id and e.start_line == 3 and e.end_line == 6 for e in revs), revs


def test_tier176_extractors() -> None:
    """Tier-176 (#862-#866 -> 866 Universal Languages, Prism v22.3)."""
    # 1. Apache Cocoon / Axis WSDD / Jakarta Faces (.xmap/.wsdd/.faces, #862)
    xm = '<map:sitemap>\n  <map:pipelines>\n    <map:pipeline>\n      <map:match pattern="*.html"/>\n    </map:pipeline>\n  </map:pipelines>\n</map:sitemap>\n'
    xevs = extract_skeleton(xm, "sitemap.xmap")
    _assert_disjoint_invariants(xevs, len(xm.splitlines()))
    assert any("xmap:match_html" in e.event_id for e in xevs)

    # 2. Vector VRL / Logstash / Icinga / ALFA (.vrl/.icinga/.alfa, #863)
    vr = '.parsed = parse_json!(.message)\nif .parsed.ok {\n  .tag = "ok"\n}\n'
    vevs = extract_skeleton(vr, "remap.vrl")
    _assert_disjoint_invariants(vevs, len(vr.splitlines()))
    assert any("vrl:assign_parsed" in e.event_id for e in vevs)

    # 3. SATySFi / SILE / MyST / Zim (.saty/.satyh/.sile/.zim, #864)
    st = '@require: stdja\nmodule Math : sig\n  val norm : int -> int\nend = struct\n  let norm x = x\nend\n'
    sevs = extract_skeleton(st, "paper.saty")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert any("saty:mod_Math" in e.event_id for e in sevs)

    # 4. Unicon / PL/M / ALGOL / Urbi (.unicon/.plm/.algol, #865)
    un = 'package graph\nclass Node(id)\n  method label()\n    return id\n  end\nend\n'
    uevs = extract_skeleton(un, "graph.unicon")
    _assert_disjoint_invariants(uevs, len(un.splitlines()))
    assert any("unicon:class_Node" in e.event_id for e in uevs)

    # 5. Synth Patch / QGIS WKT CRS (.qpj/.synth/.rack, #866)
    qp = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]]]\n'
    qevs = extract_skeleton(qp, "wgs84.qpj")
    _assert_disjoint_invariants(qevs, len(qp.splitlines()))
    assert any("qpj:geogcs_WGS_84" in e.event_id for e in qevs)


def test_ocaml_comment_char_literal_and_unindented_functor_struct() -> None:
    """Wave 182 heals: OCaml `(* '\"' *)` char literal inside comments + unindented `module Make = struct` body."""
    ml = (
        "module Make (X : S) =\n"
        "struct\n"
        "open Printf\n"
        "let f = function\n"
        "  | '\"' -> 1 (* '\"' *)\n"
        "  | _ -> 0\n"
        "let after_comment x = x + 1\n"
        "end\n"
    )
    mevs = extract_skeleton(ml, "package.ml")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    mids = [e.event_id.split("::")[-1] for e in mevs]
    assert "Make.f" in mids and "Make.after_comment" in mids, mids


def test_tier177_extractors() -> None:
    """Tier-177 (#867-#871 -> 871 Universal Languages, Prism v22.4)."""
    # 1. WeChat / Alipay Mini-Program (.wxml/.wxss, #867)
    wx = '<wxs module="fmt" src="./fmt.wxs"/>\n<template name="card">\n  <view class="box">{{title}}</view>\n</template>\n'
    wevs = extract_skeleton(wx, "index.wxml")
    _assert_disjoint_invariants(wevs, len(wx.splitlines()))
    assert any("wxml:template_card" in e.event_id for e in wevs)

    # 2. PowerBuilder / SAP ABAP / Easytrieve (.sru/.clas/.ezt, #868)
    pb = "forward\nglobal type n_calc from nonvisualobject\nend type\npublic function long of_add(long a, long b)\nreturn a + b\nend function\n"
    pevs = extract_skeleton(pb, "n_calc.sru")
    _assert_disjoint_invariants(pevs, len(pb.splitlines()))
    assert any("sru:function_long_of_add" in e.event_id for e in pevs)

    # 3. BioWare NWScript / LSL+ / Adv3 / RGSS (.nss/.lslp/.adv3, #869)
    nw = '#include "nw_i0_generic"\nvoid main()\n{\n  DetermineCombatRound();\n}\n'
    nevs = extract_skeleton(nw, "ai_combat.nss")
    _assert_disjoint_invariants(nevs, len(nw.splitlines()))
    assert any("nss:main" in e.event_id for e in nevs)

    # 4. Akoma Ntoso Legal XML / RuleML / DOORS DXL (.akn/.dxl, #870)
    ak = '<akomaNtoso>\n  <act name="statute">\n    <body>\n      <article eId="art_1"><content><p>Text</p></content></article>\n    </body>\n  </act>\n</akomaNtoso>\n'
    aevs = extract_skeleton(ak, "bill.akn")
    _assert_disjoint_invariants(aevs, len(ak.splitlines()))
    assert any("akn:article_art_1" in e.event_id for e in aevs)

    # 5. FANUC KAREL / PLCopen TC6 / Siemens UDT-FB (.kl/.tc6/.udt, #871)
    kl = "PROGRAM pick_place\nROUTINE move_home\nBEGIN\n  MOVE TO home_pos\nEND move_home\nBEGIN\n  move_home\nEND pick_place\n"
    kevs = extract_skeleton(kl, "pick.kl")
    _assert_disjoint_invariants(kevs, len(kl.splitlines()))
    assert any("kl:routine_move_home" in e.event_id for e in kevs)


def test_kotlin_multiline_ctor_annot_and_elixir_multiline_do_map() -> None:
    """Wave 183 heals: Kotlin multi-line `@Deprecated(...)` on primary constructor + Elixir multi-line `do: %{... fn -> end ...}`."""
    kt = (
        "public class Controller\n"
        "@Deprecated(\n"
        '    "old",\n'
        ")\n"
        "@RestrictTo(Scope.LIB)\n"
        "internal constructor(val x: Int) {\n"
        "    public fun activate() {\n"
        "        println(x)\n"
        "    }\n"
        "}\n"
    )
    kevs = extract_skeleton(kt, "Controller.kt")
    _assert_disjoint_invariants(kevs, len(kt.splitlines()))
    kids = [e.event_id.split("::")[-1] for e in kevs]
    assert "Controller" in kids and "Controller.activate" in kids, kids

    ex = (
        "defmodule Fixtures do\n"
        "  def generic,\n"
        "    do: %{\n"
        '      "a" => fn x ->\n'
        "        %{status: x}\n"
        "      end,\n"
        '      "b" => 2\n'
        "    }\n"
        "  def ok, do: :ok\n"
        "end\n"
    )
    eevs = extract_skeleton(ex, "fixtures.ex")
    _assert_disjoint_invariants(eevs, len(ex.splitlines()))
    assert any(e.event_id.endswith("::Fixtures.generic") and e.start_line == 2 and e.end_line == 8 for e in eevs), eevs


def test_tier178_extractors() -> None:
    """Tier-178 (#872-#876 -> 876 Universal Languages, Prism v22.5)."""
    # 1. Kaitai Struct & TextProto (.ksy/.txtpb, #872)
    ks = "meta:\n  id: elf\nseq:\n  - id: magic\ntypes:\n  header:\n    seq:\n      - id: bits\n"
    kevs = extract_skeleton(ks, "elf.ksy")
    _assert_disjoint_invariants(kevs, len(ks.splitlines()))
    assert any("ksy:type_header" in e.event_id for e in kevs)

    # 2. Swift Module Interface & dconf (.swiftinterface/.dconf, #873)
    sw = "import Swift\npublic struct Span {\n  public func count() -> Int\n}\n"
    sevs = extract_skeleton(sw, "Core.swiftinterface")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    assert any("swiftinterface:struct_Span" in e.event_id for e in sevs)

    # 3. Soot JVM IR (.jimple/.shimple, #874)
    jm = "public class Main extends java.lang.Object {\n  public static void main(java.lang.String[]) {\n    return;\n  }\n}\n"
    jevs = extract_skeleton(jm, "Main.jimple")
    _assert_disjoint_invariants(jevs, len(jm.splitlines()))
    assert any("jimple:main" in e.event_id for e in jevs)

    # 4. Kakoune Script (.kak, #875)
    kk = "provide-module lsp %{\n  define-command lsp-hover %{ nop }\n}\n"
    kkevs = extract_skeleton(kk, "lsp.kak")
    _assert_disjoint_invariants(kkevs, len(kk.splitlines()))
    assert any("kak:define-command_lsp-hover" in e.event_id for e in kkevs)

    # 5. CPLEX OPL / Xpress Mosel / NPL (.opl/.mosel/.npl, #876)
    op = "tuple Food { string name; float cost; }\nminimize sum(f in Foods) f.cost;\n"
    oevs = extract_skeleton(op, "diet.opl")
    _assert_disjoint_invariants(oevs, len(op.splitlines()))
    assert any("opl:tuple_Food" in e.event_id for e in oevs)


def test_julia_standalone_docstring_and_haskell_comma_first_module_export() -> None:
    """Wave 184 heals: Julia standalone `\"\"\"...\"\"\"\\nSym` docstrings + Haskell comma-first col-0 module export lists."""
    jl = (
        '"""\n'
        "`LatticePresets` submodule docs.\n"
        '"""\n'
        "LatticePresets\n\n"
        '"""\n'
        "Doc for `add`.\n"
        '"""\n'
        "function add(x, y)\n"
        "    return x + y\n"
        "end\n"
    )
    jevs = extract_skeleton(jl, "docstrings.jl")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    assert any(e.kind == "doc" and e.event_id.endswith("::doc:LatticePresets") and e.start_line == 1 and e.end_line == 4 for e in jevs), jevs
    assert any(e.kind == "func" and e.event_id.endswith("::add") and e.start_line == 6 and e.end_line == 11 for e in jevs), jevs

    hs = (
        "module Prometheus (\n"
        "    registerIO\n"
        ",   register\n"
        ",   Counter\n"
        ") where\n"
        "import Data.Text\n"
    )
    hevs = extract_skeleton(hs, "Prometheus.hs")
    _assert_disjoint_invariants(hevs, len(hs.splitlines()))
    assert any(e.event_id.endswith("::Prometheus") and e.start_line == 1 and e.end_line == 5 for e in hevs), hevs


def test_tier179_extractors() -> None:
    """Tier-179 (#877-#881 -> 881 Universal Languages, Prism v22.6)."""
    # 1. Arduino Sketch (.ino, #877)
    ino = "#include <Arduino.h>\nvoid setup() {\n  pinMode(13, OUTPUT);\n}\nvoid loop() {\n  digitalWrite(13, HIGH);\n}\n"
    ievs = extract_skeleton(ino, "blink.ino")
    _assert_disjoint_invariants(ievs, len(ino.splitlines()))
    assert any(e.event_id.endswith("::setup") for e in ievs)

    # 2. Houdini VEX & OGRE Material (.vfl/.material, #878)
    vf = "#include <math.h>\nsurface plastic(float r = 0.2) {\n  Cf = diffuse(N);\n}\n"
    vevs = extract_skeleton(vf, "noise.vfl")
    _assert_disjoint_invariants(vevs, len(vf.splitlines()))
    assert any("vfl:surface_plastic" in e.event_id for e in vevs)

    # 3. FASTBuild / EasyBuild / Skylark (.bff/.easyconfig/.sky, #879)
    bf = "Settings { .CachePath = '/tmp' }\nLibrary('core') {\n  .CompilerInputPath = 'src/'\n}\n"
    bevs = extract_skeleton(bf, "fbuild.bff")
    _assert_disjoint_invariants(bevs, len(bf.splitlines()))
    assert any("bff:Library_core" in e.event_id for e in bevs)

    # 4. Gauge / Tavern / Venom QA (.cpt/.tavern/.venom, #880)
    cp = "# Login as <user>\n* Navigate to login\n* Enter <user>\n"
    cevs = extract_skeleton(cp, "login.cpt")
    _assert_disjoint_invariants(cevs, len(cp.splitlines()))
    assert any("cpt:step_Login_as_user" in e.event_id for e in cevs)

    # 5. BibTeX BBL / Pajek / OpenFOAM (.bbl/.paj/.openfoam, #881)
    pj = "*Vertices 2\n1 \"A\"\n2 \"B\"\n*Edges\n1 2 1.0\n"
    pevs = extract_skeleton(pj, "net.paj")
    _assert_disjoint_invariants(pevs, len(pj.splitlines()))
    assert any("paj:paj_edges" in e.event_id for e in pevs)


def test_ocaml_functor_inline_sig_param_body() -> None:
    """Wave 185 heal: OCaml functor with inline `(AM: sig ... end) = struct` finds body `struct`, not param `sig`."""
    ml = (
        "module MakeOps\n"
        "    (L: LANGUAGE)\n"
        "    (AM: sig\n"
        "       val make : int -> int\n"
        "     end) =\n"
        "struct\n"
        "  let new_class x = x + 1\n"
        "  let add_enode y = y * 2\n"
        "end\n"
    )
    evs = extract_skeleton(ml, "generic.ml")
    _assert_disjoint_invariants(evs, len(ml.splitlines()))
    ids = [e.event_id.split("::")[-1] for e in evs]
    assert "MakeOps.new_class" in ids and "MakeOps.add_enode" in ids, ids


def test_tier180_extractors() -> None:
    """Tier-180 (#882-#886 -> 886 Universal Languages, Prism v22.7)."""
    # 1. AviSynth / DaVinci DCTL / JSFX Media (.avs/.dctl/.jsfx-inc, #882)
    av = 'LoadPlugin("mvtools2.dll")\nfunction Denoise(clip c) {\n  return c\n}\n'
    aevs = extract_skeleton(av, "denoise.avs")
    _assert_disjoint_invariants(aevs, len(av.splitlines()))
    assert any("avs:Denoise" in e.event_id for e in aevs)

    # 2. Inko / Fantom / Umka / Cyber (.inko/.fan/.umka, #883)
    ik = "import std.net.ip\nclass pub Socket {\n  fn pub read -> Int {\n    0\n  }\n}\n"
    ievs = extract_skeleton(ik, "net.inko")
    _assert_disjoint_invariants(ievs, len(ik.splitlines()))
    assert any("inko:Socket" in e.event_id for e in ievs) and any("inko:read" in e.event_id for e in ievs)

    # 3. Wannier90 / PLUMED / CERN MAD-X (.win/.plumed/.madx, #884)
    wn = "num_wann = 8\nbegin projections\nSi:sp3\nend projections\n"
    wevs = extract_skeleton(wn, "silicon.win")
    _assert_disjoint_invariants(wevs, len(wn.splitlines()))
    assert any("win:block_projections" in e.event_id for e in wevs)

    # 4. Scheme Dialects & Aleo/Sophia Contracts (.aleo/.aes/.gerbil, #885)
    al = "program token.aleo;\nrecord Token:\n  owner as address.private;\ntransition mint:\n  input r0 as address.private;\n"
    alevs = extract_skeleton(al, "token.aleo")
    _assert_disjoint_invariants(alevs, len(al.splitlines()))
    assert any("aleo:transition_mint" in e.event_id for e in alevs)

    # 5. Cloud Devfile / Kustomization / CFEngine (.devfile/.cfengine, #886)
    df = "schemaVersion: 2.2.0\ncomponents:\n  - name: tools\n"
    devs = extract_skeleton(df, "app.devfile")
    _assert_disjoint_invariants(devs, len(df.splitlines()))
    assert any("devfile:item_tools" in e.event_id for e in devs)


def test_cpp_same_line_namespace_and_struct_disjoint() -> None:
    """Wave 186 real-OSS heal: `namespace A::B{struct Foo{...` opening on the same line stays strictly disjoint."""
    src = (
        "#pragma once\n"
        "#include <vector>\n"
        "namespace Tegra::Engines{struct EngineInterface{int calls{};\n"
        " EngineInterface(){calls=0;}\n"
        " void CallMethod(int a){calls+=a;}\n"
        "};}\n"
    )
    evs = extract_skeleton(src, "engine_interface.h")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any("Tegra.Engines" in e.event_id for e in evs)
    assert any("EngineInterface.CallMethod" in e.event_id for e in evs)

    # Also test same-line `extern "C" {` empty block & `namespace X { typedef struct S {`
    src2 = (
        "int a = 1; extern \"C\" {\n"
        "}\n"
        "namespace X { typedef struct Vtable {\n"
        "  int (*open)(void*);\n"
        "  int (*close)(void*);\n"
        "} Vtable; }\n"
    )
    evs2 = extract_skeleton(src2, "vtable.h")
    _assert_disjoint_invariants(evs2, len(src2.splitlines()))


def test_tier181_extractors() -> None:
    """Tier-181 (#887-#891 -> 891 Universal Languages, Prism v22.8)."""
    # 1. Apertium MT & VISL CG-3 (.dix/.rlx, #887)
    dix = '<dictionary>\n  <pardefs>\n    <pardef n="cat__n">\n      <e><p><l/><r><s n="n"/></p></e>\n    </pardef>\n  </pardefs>\n</dictionary>\n'
    devs = extract_skeleton(dix, "en.dix")
    _assert_disjoint_invariants(devs, len(dix.splitlines()))
    assert any("dix:pardef_cat__n" in e.event_id for e in devs)

    cg = 'DELIMITERS = "<.>" ;\nLIST N = n ;\nSECTION\nREMOVE N IF (1C V) ;\n'
    cevs = extract_skeleton(cg, "rules.rlx")
    _assert_disjoint_invariants(cevs, len(cg.splitlines()))
    assert any("rlx:list_N" in e.event_id for e in cevs)

    # 2. DELPH-IN HPSG TDL (.tdl, #888)
    tdl = "noun-lex := basic-noun-lex &\n  [ SYNSEM.LOCAL.CAT.HEAD noun ].\n"
    tevs = extract_skeleton(tdl, "lex.tdl")
    _assert_disjoint_invariants(tevs, len(tdl.splitlines()))
    assert any("tdl:type_noun-lex" in e.event_id for e in tevs)

    # 3. OpenFL/Lime NMML & QSP (.nmml/.qsrc, #889)
    nmml = '<project>\n  <meta title="Demo" />\n  <haxelib name="openfl" />\n  <assets path="assets" />\n</project>\n'
    nevs = extract_skeleton(nmml, "project.nmml")
    _assert_disjoint_invariants(nevs, len(nmml.splitlines()))
    assert any("nmml:haxelib_openfl" in e.event_id for e in nevs)

    # 4. Retro 6502/6809 Asm & Graphviz (.asm65/.neato, #890)
    a65 = "RESET:\n  LDA #$00\n  RTS\n"
    aevs = extract_skeleton(a65, "boot.asm65")
    _assert_disjoint_invariants(aevs, len(a65.splitlines()))
    assert any("asm65:RESET" in e.event_id for e in aevs)

    # 5. GraphQL Schema .gqls & PowerQuery (.gqls/.powerquery, #891)
    gql = "type Query {\n  user(id: ID!): User\n}\ntype User {\n  id: ID!\n}\n"
    gevs = extract_skeleton(gql, "schema.gqls")
    _assert_disjoint_invariants(gevs, len(gql.splitlines()))
    assert any("gqls:type_Query" in e.event_id for e in gevs)


def test_ocaml_mixed_body_indent_and_cppo() -> None:
    """Wave 187 real-OSS heal: OCaml sig/struct with over-indented first `type` + col-0 cppo `#if`."""
    src = (
        "module List :\n"
        "    sig\n"
        "    type 'a t = 'a list\n"
        "#if OCAML >= 408\n"
        "    = [] | (::) of 'a * 'a list\n"
        "#endif\n"
        "\n"
        "  val init : int -> (int -> 'a) -> 'a list\n"
        "  (** builds a list *)\n"
        "\n"
        "  val make : int -> 'a -> 'a list\n"
        "val equal : ('a -> 'a -> bool) -> 'a list -> 'a list -> bool\n"
        "  exception Empty_list\n"
        "end\n"
    )
    evs = extract_skeleton(src, "extList.mli")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any("List.init" in i for i in ids), ids
    assert any("List.make" in i for i in ids), ids
    assert any("List.Empty_list" in i for i in ids), ids


def test_tier182_extractors() -> None:
    """Tier-182 (#892-#896 -> 896 Universal Languages, Prism v22.9)."""
    # 1. GitHub CodeQL (.ql/.qll, #892)
    ql = "import python\nclass TaintConfig extends DataFlow::Configuration {\n  override predicate isSource(DataFlow::Node src) { any() }\n}\nfrom TaintConfig c select c\n"
    qevs = extract_skeleton(ql, "taint.ql")
    _assert_disjoint_invariants(qevs, len(ql.splitlines()))
    assert any("ql:TaintConfig" in e.event_id for e in qevs) and any("ql:isSource" in e.event_id for e in qevs)

    # 2. Beckhoff TwinCAT 3 IEC 61131-3 XML (.tcpou, #893)
    tc = '<TcPlcObject>\n  <POU Name="FB_Motor">\n    <Declaration><![CDATA[FUNCTION_BLOCK FB_Motor\nVAR_INPUT\n  bEnable : BOOL;\nEND_VAR]]></Declaration>\n  </POU>\n</TcPlcObject>\n'
    tevs = extract_skeleton(tc, "FB_Motor.tcpou")
    _assert_disjoint_invariants(tevs, len(tc.splitlines()))
    assert any("tcpou:FB_Motor" in e.event_id for e in tevs)

    # 3. FreeFEM++ PDE/FEM (.edp, #894)
    edp = 'load "UMFPACK64"\nborder C(t=0, 2*pi){x=cos(t); y=sin(t);}\nfunc f = x^2 + y^2;\nproblem Poisson(u, v) = int2d(Th)(dx(u)*dx(v));\n'
    eevs = extract_skeleton(edp, "poisson.edp")
    _assert_disjoint_invariants(eevs, len(edp.splitlines()))
    assert any("edp:Poisson" in e.event_id for e in eevs)

    # 4. Blizzard WurstScript (.wurst, #895)
    ws = "package HeroSpells\nimport UnitObjEditing\npublic class Fireball\n  function cast() returns boolean\n    return true\n"
    wevs = extract_skeleton(ws, "Fireball.wurst")
    _assert_disjoint_invariants(wevs, len(ws.splitlines()))
    assert any("wurst:Fireball" in e.event_id for e in wevs) and any("wurst:cast" in e.event_id for e in wevs)

    # 5. GHC C-- (.cmm, #896)
    cmm = '#include "Cmm.h"\nINFO_TABLE(stg_BLACKHOLE, 0, 1)\n{ return; }\nstg_gc_enter_1 () {\n  jump stg_gc_noregs;\n}\n'
    cevs = extract_skeleton(cmm, "StgMiscClosures.cmm")
    _assert_disjoint_invariants(cevs, len(cmm.splitlines()))
    assert any("cmm:stg_BLACKHOLE" in e.event_id for e in cevs) and any("cmm:stg_gc_enter_1" in e.event_id for e in cevs)


def test_wave188_elixir_multiline_do_colon_ocaml_nested_struct_scala3_given_with() -> None:
    """Wave 188 triple real-OSS heal: Elixir `defp x,\n do:\n expr`, OCaml nested `module` w/ local `let..in`, Scala 3 `given X with`."""
    ex = (
        "defmodule Xema.SchemaValidator do\n"
        "  defp schema,\n"
        "    do:\n"
        "      struct(Xema,\n"
        "        refs: %{a: 1}\n"
        "      )\n"
        "  def validate!(data) do\n"
        "    data\n"
        "  end\n"
        "end\n"
    )
    xevs = extract_skeleton(ex, "schema_validator.ex")
    _assert_disjoint_invariants(xevs, len(ex.splitlines()))
    sc = [e for e in xevs if e.event_id.endswith(".schema")]
    assert sc and sc[0].end_line == 6, sc

    ml = (
        "module Make (M : S) = struct\n"
        "  module Encoder = struct\n"
        "    let i8 = 8\n"
        "    let make_var ctx =\n"
        "      let a = 1 in\n"
        "      let b = 2 in\n"
        "      let c = 3 in\n"
        "      a + b + c\n"
        "    module Bool_impl = struct\n"
        "      let true_ = true\n"
        "      let false_ = false\n"
        "    end\n"
        "  end\n"
        "end\n"
    )
    mevs = extract_skeleton(ml, "mappings.ml")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    mids = [e.event_id for e in mevs]
    assert any("Encoder.Bool_impl" in i for i in mids), mids
    assert any("Encoder.Bool_impl.true_" in i for i in mids), mids

    sc3 = (
        "package demo\n"
        "given SVAApi with\n"
        "  def posedge(c: Int): Int =\n"
        "    c + 1\n"
        "  def negedge(c: Int): Int =\n"
        "    c - 1\n"
    )
    sevs = extract_skeleton(sc3, "SVAApi.scala")
    _assert_disjoint_invariants(sevs, len(sc3.splitlines()))
    sids = [e.event_id for e in sevs]
    assert any("SVAApi.posedge" in i for i in sids), sids
    assert any("SVAApi.negedge" in i for i in sids), sids


def test_tier183_extractors() -> None:
    """Tier-183 (#897-#901 -> HISTORIC 901 UNIVERSAL LANGUAGES!!, Prism v23.0)."""
    # 1. GUIDO Music Notation & Chiptune MML (.gmn/.famistudio, #897)
    gmn = '{\n[ \\title<"Prelude"> \\clef<"g"> c/4 d e f ],\n[ \\clef<"f"> c1/2 g0 ]\n}\n'
    gevs = extract_skeleton(gmn, "bach.gmn")
    _assert_disjoint_invariants(gevs, len(gmn.splitlines()))
    assert any("gmn:voice_1" in e.event_id for e in gevs)

    # 2. ASTRON LOFAR Radio Astronomy (.parset/.skymodel, #898)
    ps = "msin = L12345.MS\nsteps = [preflagger, gaincal]\ngaincal.caltype = diagonal\n"
    pevs = extract_skeleton(ps, "dp3.parset")
    _assert_disjoint_invariants(pevs, len(ps.splitlines()))
    assert any("parset:gaincal" in e.event_id for e in pevs)

    # 3. MODFLOW-6 Groundwater Hydrology (.mfsim/.tdis, #899)
    mf = "BEGIN OPTIONS\n  MEMORY_PRINT_OPTION ALL\nEND OPTIONS\nBEGIN TIMING\n  TDIS6 sim.tdis\nEND TIMING\n"
    mevs = extract_skeleton(mf, "sim.mfsim")
    _assert_disjoint_invariants(mevs, len(mf.splitlines()))
    assert any("mfsim:TIMING" in e.event_id for e in mevs)

    # 4. FreeRADIUS & Enterprise Telecom (.raddict, #900)
    rd = "$INCLUDE dictionary.rfc2865\nVENDOR Example 9999\nATTRIBUTE Example-Role 1 string\n"
    revs = extract_skeleton(rd, "dict.raddict")
    _assert_disjoint_invariants(revs, len(rd.splitlines()))
    assert any("raddict:vendor_Example" in e.event_id for e in revs)

    # 5. ArnoldC & KUKA/MELFA Robotics (.arnoldc/.kfd, #901)
    ar = "LISTEN TO ME VERY CAREFULLY greet\n  TALK TO THE HAND \"hi\"\nHASTA LA VISTA, BABY\nIT'S SHOWTIME\n  DO IT NOW greet\nYOU HAVE BEEN TERMINATED\n"
    aevs = extract_skeleton(ar, "hello.arnoldc")
    _assert_disjoint_invariants(aevs, len(ar.splitlines()))
    assert any("arnoldc:greet" in e.event_id for e in aevs)


def test_julia_multiline_paren_macro_block() -> None:
    """Wave 189 real-OSS heal (decapodes_jl): top-level/module multi-line `@macro(\n ... \n)` calls."""
    jl = (
        "module Physics\n"
        "using DiagrammaticEquations\n"
        '@docapode("Ficks Law"\n'
        '  ,"url"\n'
        "  ,ficks_law\n"
        "  ,begin\n"
        "    C::Form0\n"
        "  end\n"
        ")\n"
        "end\n"
    )
    evs = extract_skeleton(jl, "Physics.jl")
    _assert_disjoint_invariants(evs, len(jl.splitlines()))
    mac = [e for e in evs if "@docapode" in e.event_id]
    assert mac and mac[0].start_line == 3 and mac[0].end_line == 9, evs


def test_tier184_extractors() -> None:
    """Tier-184 (#902-#906 -> 906 Universal Languages, Prism v23.1)."""
    # 1. Catala Legal PL & Accord Concerto (.catala_en/.cto, #902)
    cat = "# Income Tax\ndeclaration scope TaxCalc:\n  input income content money\nscope TaxCalc:\n  definition tax equals income\n"
    cevs = extract_skeleton(cat, "tax.catala_en")
    _assert_disjoint_invariants(cevs, len(cat.splitlines()))
    assert any("catala_en:TaxCalc" in e.event_id for e in cevs)

    cto = "namespace org.accordproject.demo\nimport org.accordproject.time.Duration\nconcept Address {\n  o String city\n}\n"
    ctevs = extract_skeleton(cto, "model.cto")
    _assert_disjoint_invariants(ctevs, len(cto.splitlines()))
    assert any("cto:Address" in e.event_id for e in ctevs)

    # 2. openEHR Archetype ADL (.adl, #903)
    adl = "archetype (adl_version=1.4)\n  openEHR-EHR-OBSERVATION.blood_pressure.v2\ndefinition\n  OBSERVATION[at0000] matches { * }\nontology\n  term_definitions = <*>\n"
    aevs = extract_skeleton(adl, "bp.adl")
    _assert_disjoint_invariants(aevs, len(adl.splitlines()))
    assert any("adl:definition" in e.event_id for e in aevs)

    # 3. Qlik Sense Load Script (.qvs, #904)
    qvs = "///$tab Main\nSET ThousandSep=',';\nSUB LoadSales(pYear)\nSales:\nLOAD * FROM sales.qvd;\nEND SUB\n"
    qevs = extract_skeleton(qvs, "load.qvs")
    _assert_disjoint_invariants(qevs, len(qvs.splitlines()))
    assert any("qvs:LoadSales" in e.event_id for e in qevs)

    # 4. TI XDCtools (.xs, #905)
    xs = 'var BIOS = xdc.useModule("ti.sysbios.BIOS");\nfunction module$use() {\n  BIOS.heapSize = 4096;\n}\n'
    xevs = extract_skeleton(xs, "cfg.xs")
    _assert_disjoint_invariants(xevs, len(xs.splitlines()))
    assert any("xs:module_use" in e.event_id for e in xevs)

    # 5. Interactive Fiction Dialog (.dg, #906)
    dg = "#hallway\n(name *) dark hallway\n(intro)\n  Welcome to the manor.\n"
    devs = extract_skeleton(dg, "game.dg")
    _assert_disjoint_invariants(devs, len(dg.splitlines()))
    assert any("dg:hallway" in e.event_id for e in devs)


def test_tier185_extractors() -> None:
    """Tier-185 (#907-#911 -> 911 Universal Languages, Prism v23.2)."""
    # 1. Blackmagic Fusion Macro (.setting, #907)
    fs = "{\n  Tools = ordered() {\n    GlowMacro = MacroOperator {\n      Inputs = ordered() {}\n    }\n  }\n}\n"
    fevs = extract_skeleton(fs, "fx.setting")
    _assert_disjoint_invariants(fevs, len(fs.splitlines()))
    assert any("setting:GlowMacro" in e.event_id for e in fevs)

    # 2. Bebop RPC & PL/pgSQL (.bop/.plpgsql, #908)
    bop = 'import "common.bop"\nstruct Vec3 {\n  float32 x;\n}\n'
    bevs = extract_skeleton(bop, "msg.bop")
    _assert_disjoint_invariants(bevs, len(bop.splitlines()))
    assert any("bop:Vec3" in e.event_id for e in bevs)

    # 3. CMake CTest (.ctest, #909)
    ct = "include(CTest)\nfunction(run_suite name)\n  ctest_test()\nendfunction()\n"
    cevs = extract_skeleton(ct, "run.ctest")
    _assert_disjoint_invariants(cevs, len(ct.splitlines()))
    assert any("ctest:run_suite" in e.event_id for e in cevs)

    # 4. Screenplay Markdown & FIGlet (.spmd/.flf, #910)
    sp = "# Act I\nINT. LAB - NIGHT\nThe oscilloscope glows.\n"
    sevs = extract_skeleton(sp, "s.spmd")
    _assert_disjoint_invariants(sevs, len(sp.splitlines()))
    assert any("spmd:Act_I" in e.event_id for e in sevs)

    # 5. KUKA Industrial Robot .src (#911)
    kk = "&ACCESS RVP\nGLOBAL DEF WeldPath()\n  ;FOLD INI\n  PTP HOME\n  ;ENDFOLD\nEND\n"
    kevs = extract_skeleton(kk, "weld.src")
    _assert_disjoint_invariants(kevs, len(kk.splitlines()))
    assert any("src:WeldPath" in e.event_id for e in kevs)


def test_tier186_extractors() -> None:
    """Tier-186 (#912-#916 -> 916 Universal Languages, Prism v23.3)."""
    # 1. 1C:Enterprise / OneScript BSL (.bsl, #912)
    bsl = "#Region Public\nProcedure HandleEvent(Args) Export\n  Return;\nEndProcedure\n#EndRegion\n"
    bevs = extract_skeleton(bsl, "mod.bsl")
    _assert_disjoint_invariants(bevs, len(bsl.splitlines()))
    assert any("bsl:HandleEvent" in e.event_id for e in bevs)

    # 2. Wenyan Classical Chinese PL (.wy, #913)
    wy = "吾有一術。名之曰「斐」。\n  乃得一。\n是謂「斐」之術也。\n"
    wevs = extract_skeleton(wy, "fib.wy")
    _assert_disjoint_invariants(wevs, len(wy.splitlines()))
    assert any("wy:decl_L1" in e.event_id for e in wevs)

    # 3. Cornell Calyx Hardware Accelerator IR (.futil, #914)
    ft = 'import "primitives/core.futil";\ncomponent main() -> () {\n  cells { r = std_reg(32); }\n  wires {}\n  control {}\n}\n'
    fevs = extract_skeleton(ft, "alu.futil")
    _assert_disjoint_invariants(fevs, len(ft.splitlines()))
    assert any("futil:main" in e.event_id for e in fevs)

    # 4. Hyperscript (._hs, #915)
    hs = "behavior Draggable\n  on pointerdown\n    add .dragging to me\nend\n"
    hevs = extract_skeleton(hs, "ui._hs")
    _assert_disjoint_invariants(hevs, len(hs.splitlines()))
    assert any("_hs:Draggable" in e.event_id for e in hevs)

    # 5. Quantum ESPRESSO (.pwi, #916)
    pw = "&CONTROL\n  calculation = 'scf'\n/\n&SYSTEM\n  nat = 2\n/\nATOMIC_SPECIES\n  Si 28.086 Si.UPF\n"
    pevs = extract_skeleton(pw, "si.pwi")
    _assert_disjoint_invariants(pevs, len(pw.splitlines()))
    assert any("pwi:CONTROL" in e.event_id for e in pevs)


def test_wave192_elixir_ash_dsl_and_julia_triple_quoted_assign() -> None:
    """Wave 192 double real-OSS heal: Elixir Ash/Spark 0-arg DSL `do ... end` blocks & Julia `x = \"\"\"...\"\"\"`."""
    ex = (
        "defmodule Radiator.Accounts.User do\n"
        "  use Ash.Resource, domain: Radiator.Accounts\n"
        "  authentication do\n"
        "    tokens do\n"
        "      enabled? true\n"
        "    end\n"
        "  end\n"
        "  attributes do\n"
        "    uuid_primary_key :id\n"
        "  end\n"
        "end\n"
    )
    xevs = extract_skeleton(ex, "user.ex")
    _assert_disjoint_invariants(xevs, len(ex.splitlines()))
    xids = [e.event_id for e in xevs]
    assert any("User.authentication" in i for i in xids), xids
    assert any("User.attributes" in i for i in xids), xids

    jl = (
        "function helper(x)\n"
        "    x + 1\n"
        "end\n"
        'byrow_docs_text = """\n'
        "line 1\n"
        "line 2\n"
        '"""\n'
    )
    jevs = extract_skeleton(jl, "doc.jl")
    _assert_disjoint_invariants(jevs, len(jl.splitlines()))
    doc_ev = [e for e in jevs if e.event_id.endswith("::byrow_docs_text")]
    assert doc_ev and doc_ev[0].start_line == 4 and doc_ev[0].end_line == 7, jevs


def test_tier187_extractors() -> None:
    """Tier-187 (#917-#921 -> 921 Universal Languages, Prism v23.4)."""
    # 1. Nmap NSE / NASL / Aggressor (.nse, #917)
    nse = 'local http = require "http"\ndescription = [[Gets title]]\nportrule = shortport.http\naction = function(host, port)\n  return "ok"\nend\n'
    nevs = extract_skeleton(nse, "http-title.nse")
    _assert_disjoint_invariants(nevs, len(nse.splitlines()))
    assert any("action" in e.event_id for e in nevs), nevs

    # 2. Miller Data DSL / Oils / Xonsh (.mlr, #918)
    mlr = "begin {\n  @sum = 0;\n}\nfunc add(a, b) {\n  return a + b;\n}\n"
    mevs = extract_skeleton(mlr, "stats.mlr")
    _assert_disjoint_invariants(mevs, len(mlr.splitlines()))
    assert any("add" in e.event_id for e in mevs), mevs

    # 3. Drools DSLR / MVEL / Flora-2 (.dslr, #919)
    dslr = 'package com.acme\nexpander order.dsl\nrule "Big Order"\nwhen\n  Total > 100\nthen\n  approve();\nend\n'
    devs = extract_skeleton(dslr, "order.dslr")
    _assert_disjoint_invariants(devs, len(dslr.splitlines()))
    assert any("Big_Order" in e.event_id or "rule" in e.event_id for e in devs), devs

    # 4. SparkSQL / Impala / FQL (.sparksql, #920)
    sq = "CREATE TABLE events (id INT);\nSELECT id FROM events;\n"
    sevs = extract_skeleton(sq, "etl.sparksql")
    _assert_disjoint_invariants(sevs, len(sq.splitlines()))
    assert len(sevs) >= 1

    # 5. NoteWorthy Composer / Synth Patch (.nwctxt, #921)
    nw = '!NoteWorthyComposer(2.75)\n|SongInfo|Title:"Aria"\n|AddStaff|Name:"Soprano"\n|Clef|Type:Treble\n'
    wvs = extract_skeleton(nw, "song.nwctxt")
    _assert_disjoint_invariants(wvs, len(nw.splitlines()))
    assert len(wvs) >= 2


def test_wave193_swift_computed_property_and_php_define() -> None:
    """Wave 193 double real-OSS heal: Swift computed `var body: some View { ... }` as method & PHP `define()` constants."""
    sw = (
        "struct LaunchpadView: View {\n"
        "    let title: String = \"Home\"\n"
        "    var body: some View {\n"
        "        VStack {\n"
        "            Text(title)\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    sevs = extract_skeleton(sw, "LaunchpadView.swift")
    _assert_disjoint_invariants(sevs, len(sw.splitlines()))
    body_evs = [e for e in sevs if e.event_id.endswith("::LaunchpadView.body")]
    assert body_evs and body_evs[0].kind == "method", sevs
    title_evs = [e for e in sevs if e.event_id.endswith("::LaunchpadView.title")]
    assert title_evs and title_evs[0].kind == "const", sevs

    php = (
        "<?php\n"
        "/** Database name */\n"
        "define( 'DB_NAME', 'wordpress' );\n"
        "if ( ! defined( 'ABSPATH' ) ) {\n"
        "    define( 'ABSPATH', __DIR__ . '/' );\n"
        "}\n"
    )
    pevs = extract_skeleton(php, "wp-config.php")
    _assert_disjoint_invariants(pevs, len(php.splitlines()))
    pids = [e.event_id for e in pevs]
    assert any(i.endswith("::DB_NAME") for i in pids), pids
    assert any(i.endswith("::ABSPATH") for i in pids), pids


def test_tier188_extractors() -> None:
    """Tier-188 (#922-#926 -> 926 Universal Languages, Prism v23.5)."""
    # 1. Esterel / Rebeca / NASA JPF (.strl / .jpf, #922)
    st = "module ABRO:\ninput A, B, R;\noutput O;\nloop\n  [ await A || await B ];\n  emit O\neach R\nend module\n"
    sevs = extract_skeleton(st, "abro.strl")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert any("strl:module_ABRO" in e.event_id for e in sevs), sevs

    # 2. EPICS SNL / IOC Substitutions (.snl, #923)
    sn = "program motor_ctrl\nss mover {\n  state idle {\n    when (pos > 0) { } state moving\n  }\n}\n"
    nevs = extract_skeleton(sn, "motor.snl")
    _assert_disjoint_invariants(nevs, len(sn.splitlines()))
    assert any("snl:program_motor_ctrl" in e.event_id for e in nevs), nevs

    # 3. AMBER / VMD / ChimeraX MD (.cpptraj, #924)
    md = "parm system.prmtop\ntrajin md.nc 1 100\nautoimage\nrun\n"
    mevs = extract_skeleton(md, "traj.cpptraj")
    _assert_disjoint_invariants(mevs, len(md.splitlines()))
    assert len(mevs) >= 2

    # 4. QLC+ DMX Stage Lighting (.qxf, #925)
    qx = '<FixtureDefinition>\n <Channel Name="Dimmer"/>\n <Mode Name="16ch"/>\n</FixtureDefinition>\n'
    qevs = extract_skeleton(qx, "spot.qxf")
    _assert_disjoint_invariants(qevs, len(qx.splitlines()))
    assert any("qxf:mode_16ch" in e.event_id for e in qevs), qevs

    # 5. Langium / Pollen / Lout (.langium, #926)
    lg = 'grammar Arith\nentry Module:\n  (defs+=Def)*;\ninterface Def {\n  name: string;\n}\n'
    levs = extract_skeleton(lg, "arith.langium")
    _assert_disjoint_invariants(levs, len(lg.splitlines()))
    assert any("langium:grammar_Arith" in e.event_id for e in levs), levs


def test_tier189_extractors() -> None:
    """Tier-189 (#927-#931 -> 931 Universal Languages, Prism v23.6)."""
    # 1. Asterisk AEL (.ael, #927)
    ael = "globals {\n  CONSOLE = Console/dsp;\n}\nmacro stdexten(ext, dev) {\n  Dial(${dev},20);\n}\ncontext default {\n  100 => { &stdexten(100,SIP/100); }\n}\n"
    aevs = extract_skeleton(ael, "extensions.ael")
    _assert_disjoint_invariants(aevs, len(ael.splitlines()))
    assert any("ael:macro_stdexten" in e.event_id for e in aevs), aevs

    # 2. Clarion 4GL (.clw, #928)
    clw = "PROGRAM\nMAP\n  CalcTotal(LONG),REAL\nEND\nInvoiceClass CLASS,TYPE\nInit PROCEDURE()\nEND\nCalcTotal PROCEDURE(LONG id)\nCODE\n  RETURN id * 1.1\n"
    cevs = extract_skeleton(clw, "invoice.clw")
    _assert_disjoint_invariants(cevs, len(clw.splitlines()))
    assert any("clw:procedure_CalcTotal" in e.event_id for e in cevs), cevs

    # 3. TorqueScript / vJass (.tscript, #929)
    tq = "datablock PlayerData(DefaultPlayerData) {\n  mass = 90;\n};\nfunction Player::onDamage(%this, %delta) {\n  echo(%delta);\n}\n"
    tevs = extract_skeleton(tq, "player.tscript")
    _assert_disjoint_invariants(tevs, len(tq.splitlines()))
    assert any("tscript:function_Player_onDamage" in e.event_id for e in tevs), tevs

    # 4. Murex / RawTherapee (.pp3, #930)
    pp3 = "[Exposure]\nAuto=false\nCompensation=0.35\n[ColorToning]\nEnabled=true\n"
    pevs = extract_skeleton(pp3, "film.pp3")
    _assert_disjoint_invariants(pevs, len(pp3.splitlines()))
    assert any("pp3:sec_Exposure" in e.event_id for e in pevs), pevs

    # 5. ParaView State / OpenVMS (.pvsm, #931)
    pv = '<ServerManagerState version="5.11">\n  <ProxyCollection name="sources">\n    <Proxy group="sources" type="SphereSource" id="100"/>\n  </ProxyCollection>\n</ServerManagerState>\n'
    pvevs = extract_skeleton(pv, "scene.pvsm")
    _assert_disjoint_invariants(pvevs, len(pv.splitlines()))
    assert any("pvsm:proxy_sources" in e.event_id for e in pvevs), pvevs


def test_wave195_elixir_protobuf_fields_and_ocaml_ppx_include() -> None:
    """Wave 195 double real-OSS heal: Elixir multi-line `use` + `field` runs & OCaml `include [%js: ...]`."""
    ex = (
        "defmodule Extreme.Messages.Op do\n"
        "  use Protobuf,\n"
        "    enum: true,\n"
        "    syntax: :proto2\n"
        "  field :success, 0\n"
        "  field :timeout, 1\n"
        "end\n"
    )
    xevs = extract_skeleton(ex, "op.pb.ex")
    _assert_disjoint_invariants(xevs, len(ex.splitlines()))
    imp_ev = [e for e in xevs if e.kind == "imports"]
    fld_ev = [e for e in xevs if e.event_id.endswith(".fields")]
    assert imp_ev and imp_ev[0].end_line == 4, xevs
    assert fld_ev and fld_ev[0].start_line == 5 and fld_ev[0].end_line == 6, xevs

    ml = (
        "module CommonApi = struct\n"
        "  include\n"
        "    [%js:\n"
        "    type t = Ojs.t\n"
        "    val bubbles : Ojs.t -> bool [@@js.get \"bubbles\"]]\n"
        "end\n"
    )
    mevs = extract_skeleton(ml, "event.ml")
    _assert_disjoint_invariants(mevs, len(ml.splitlines()))
    mimp = [e for e in mevs if e.kind == "imports"]
    assert mimp and mimp[0].start_line == 2 and mimp[0].end_line == 5, mevs


def test_tier190_extractors() -> None:
    """Tier-190 (#932-#936 -> 936 Universal Languages, Prism v23.7)."""
    # 1. KLayout Silicon PDK DRC/LVS (.lydrc, #932)
    kl = 'report("DRC", "out.lyrdb")\nmet1 = input(68, 20)\ndef check_width(layer)\n  layer.width(0.14).output("m1.1")\nend\n'
    kevs = extract_skeleton(kl, "sky130.lydrc")
    _assert_disjoint_invariants(kevs, len(kl.splitlines()))
    assert any("lydrc:def_check_width" in e.event_id for e in kevs), kevs

    # 2. Verilator Lint Config (.vlt, #933)
    vl = '`verilator_config\nlint_off -rule UNUSED -file "*/core.sv"\nlint_off -rule WIDTH -module "alu"\n'
    vevs = extract_skeleton(vl, "waiver.vlt")
    _assert_disjoint_invariants(vevs, len(vl.splitlines()))
    assert any("vlt:lint_off_UNUSED" in e.event_id for e in vevs), vevs

    # 3. Valgrind Suppressions (.supp, #934)
    sp = "{\n   dl_init_leak\n   Memcheck:Leak\n   fun:_dl_init\n}\n{\n   pthread_alloc\n   Memcheck:Leak\n   fun:allocate_dtv\n}\n"
    sevs = extract_skeleton(sp, "glibc.supp")
    _assert_disjoint_invariants(sevs, len(sp.splitlines()))
    assert any("supp:dl_init_leak" in e.event_id for e in sevs), sevs

    # 4. NeuroMorpho SWC & Prover9 (.swc, #935)
    sw = "# SWC\n1 1 0.0 0.0 0.0 5.0 -1\n2 2 1.0 0.0 0.0 1.2 1\n"
    wevs = extract_skeleton(sw, "neuron.swc")
    _assert_disjoint_invariants(wevs, len(sw.splitlines()))
    assert any("swc:soma_1" in e.event_id for e in wevs), wevs

    # 5. Tracktion DAW Edit (.tracktionedit, #936)
    tr = '<EDIT appVersion="11.0">\n  <TRACK id="1001" name="Drums"/>\n  <TRACK id="1002" name="Bass"/>\n</EDIT>\n'
    tevs = extract_skeleton(tr, "song.tracktionedit")
    _assert_disjoint_invariants(tevs, len(tr.splitlines()))
    assert any("tracktionedit:track_1001" in e.event_id for e in tevs), tevs


def test_tier191_extractors() -> None:
    """Tier-191 (#937-#941 -> 941 Universal Languages, Prism v23.8)."""
    # 1. RetroArch Shader Preset (.slangp, #937)
    ra = '#reference "base.slangp"\nshaders = 2\nshader0 = shaders/linearize.slang\nshader1 = shaders/blur.slang\n'
    revs = extract_skeleton(ra, "crt.slangp")
    _assert_disjoint_invariants(revs, len(ra.splitlines()))
    assert any("slangp:shader0_linearize.slang" in e.event_id for e in revs), revs

    # 2. GZDoom ZMAPINFO (.zmapinfo, #938)
    zm = 'gameinfo {\n  titlepage = "TITLEPIC"\n}\nmap MAP01 "Entryway" {\n  next = "MAP02"\n}\n'
    zevs = extract_skeleton(zm, "maps.zmapinfo")
    _assert_disjoint_invariants(zevs, len(zm.splitlines()))
    assert any("zmapinfo:map_MAP01" in e.event_id for e in zevs), zevs

    # 3. NASA GMAT Aerospace (.gmat, #939)
    gm = "Create Spacecraft Sat;\nBeginMissionSequence;\nPropagate Prop(Sat) {Sat.ElapsedSecs = 12000.0};\n"
    gevs = extract_skeleton(gm, "orbit.gmat")
    _assert_disjoint_invariants(gevs, len(gm.splitlines()))
    assert any("gmat:create_Sat" in e.event_id for e in gevs), gevs

    # 4. WRF WPS & NJOY (.wps, #940)
    wp = "&share\n wrf_core = 'ARW',\n/\n&geogrid\n parent_id = 1,\n/\n"
    wevs = extract_skeleton(wp, "namelist.wps")
    _assert_disjoint_invariants(wevs, len(wp.splitlines()))
    assert any("wps:namelist_geogrid" in e.event_id for e in wevs), wevs

    # 5. Firejail Linux Sandbox (.firejail, #941)
    fj = "include globals.local\nblacklist ${HOME}/.ssh\ncaps.drop all\nseccomp\n"
    fevs = extract_skeleton(fj, "firefox.firejail")
    _assert_disjoint_invariants(fevs, len(fj.splitlines()))
    assert any("firejail:include_globals.local" in e.event_id for e in fevs), fevs


def test_wave197_php_class_properties() -> None:
    """Wave 197 real-OSS heal: PHP class properties (`public static $paths = [...]`, typed/nullable props)."""
    php = (
        "<?php\n"
        "class Svg {\n"
        "    /** Available SVG icons */\n"
        "    public static $paths = [\n"
        "        'key' => '<path/>',\n"
        "    ];\n"
        "    private readonly ?string $tag = 'svg';\n"
        "    public function render() { return ''; }\n"
        "}\n"
    )
    pevs = extract_skeleton(php, "Svg.php")
    _assert_disjoint_invariants(pevs, len(php.splitlines()))
    pids = [e.event_id for e in pevs]
    assert any(i.endswith("::Svg.paths") for i in pids), pids
    assert any(i.endswith("::Svg.tag") for i in pids), pids
    assert any(i.endswith("::Svg.render") for i in pids), pids


def test_tier192_extractors() -> None:
    """Tier-192 (#942-#946 -> 946 Universal Languages, Prism v23.9)."""
    # 1. SEGGER Embedded Studio (.emproject, #942)
    em = '<solution Name="ble_app">\n  <project Name="nrf52840">\n    <configuration Name="Debug"/>\n  </project>\n</solution>\n'
    eevs = extract_skeleton(em, "ble_app.emproject")
    _assert_disjoint_invariants(eevs, len(em.splitlines()))
    assert any("emproject:project_nrf52840" in e.event_id for e in eevs), eevs

    # 2. OPC-UA NodeSet (.uanodeset, #943)
    op = '<UANodeSet>\n  <UAObject NodeId="ns=1;i=1001" BrowseName="1:Pump"/>\n  <UAMethod NodeId="ns=1;i=1002" BrowseName="1:Start"/>\n</UANodeSet>\n'
    oevs = extract_skeleton(op, "opc.uanodeset")
    _assert_disjoint_invariants(oevs, len(op.splitlines()))
    assert any("uanodeset:uamethod_" in e.event_id for e in oevs), oevs

    # 3. OSF/Motif UIL (.uil, #944)
    ui = "module hello\ninclude file 'XmAppl.uil';\nprocedure quit_cb();\nobject main_win : XmMainWindow {\n};\nend module;\n"
    uevs = extract_skeleton(ui, "dialog.uil")
    _assert_disjoint_invariants(uevs, len(ui.splitlines()))
    assert any("uil:object_main_win" in e.event_id for e in uevs), uevs

    # 4. InstallShield (.rul) & AIMMS (.ams, #945)
    rl = '#include "ifx.h"\nprototype BOOL CheckPrereqs();\nfunction BOOL CheckPrereqs()\nbegin\n  return TRUE;\nend;\n'
    revs = extract_skeleton(rl, "setup.rul")
    _assert_disjoint_invariants(revs, len(rl.splitlines()))
    assert any("rul:function_CheckPrereqs" in e.event_id for e in revs), revs

    # 5. Miranda Functional Language (.mira, #946)
    mr = "%export qsort\nqsort :: [*] -> [*]\nqsort [] = []\n"
    mevs = extract_skeleton(mr, "qsort.mira")
    _assert_disjoint_invariants(mevs, len(mr.splitlines()))
    assert any("mira:sig_qsort" in e.event_id for e in mevs), mevs


def test_wave198_elixir_multiline_module_macro_call() -> None:
    """Wave 198 real-OSS heal: Elixir multi-line module-body macro calls (`matcher(:modules, [...])`)."""
    ex = (
        "defmodule Phone.Countries do\n"
        "  use Helper.Country\n"
        "  matcher(:modules, [\n"
        "    Phone.AD,\n"
        "    Phone.AE,\n"
        "  ])\n"
        "end\n"
    )
    evs = extract_skeleton(ex, "countries.ex")
    _assert_disjoint_invariants(evs, len(ex.splitlines()))
    m_ev = [e for e in evs if e.event_id.endswith("::Phone.Countries.matcher")]
    assert m_ev and m_ev[0].start_line == 3 and m_ev[0].end_line == 6, evs


def test_tier193_extractors() -> None:
    """Tier-193 (#947-#951 -> HISTORIC 951 Universal Languages, Prism v24.0)."""
    # 1. FreeBSD UCL & Illumos IPS .mog (#947)
    uc = '.include "base.ucl"\nrepository {\n  url = "pkg+http://pkg.FreeBSD.org";\n}\n'
    uevs = extract_skeleton(uc, "pkg.ucl")
    _assert_disjoint_invariants(uevs, len(uc.splitlines()))
    assert any("ucl:sec_repository" in e.event_id for e in uevs), uevs

    # 2. BGP/IRR RPSL (.rpsl, #948)
    rp = "aut-num: AS64500\nimport: from AS64501 accept ANY\nroute: 192.0.2.0/24\norigin: AS64500\n"
    revs = extract_skeleton(rp, "as64500.rpsl")
    _assert_disjoint_invariants(revs, len(rp.splitlines()))
    assert any("rpsl:aut-num_AS64500" in e.event_id for e in revs), revs

    # 3. TASVideos .fm2 (#949)
    fm = "version 3\nemuVersion 22020\n|0|........|........||\n|0|R.......|........||\n"
    fevs = extract_skeleton(fm, "run.fm2")
    _assert_disjoint_invariants(fevs, len(fm.splitlines()))
    assert any("fm2:frames_L3" in e.event_id for e in fevs), fevs

    # 4. VESTA Crystallography (.vesta, #950)
    vs = "#VESTA_FORMAT_VERSION 3.5.4\nCRYSTAL\nCELLP\n  5.43 5.43 5.43 90 90 90\nSTRUC\n  1 Si Si1 1.0 0 0 0\n"
    vevs = extract_skeleton(vs, "si.vesta")
    _assert_disjoint_invariants(vevs, len(vs.splitlines()))
    assert any("vesta:sec_STRUC" in e.event_id for e in vevs), vevs

    # 5. PgBouncer / NeoMutt / SSSD (.pgbouncer, #951)
    pg = "[databases]\napp = host=127.0.0.1 port=5432\n[pgbouncer]\npool_mode = transaction\n"
    pevs = extract_skeleton(pg, "db.pgbouncer")
    _assert_disjoint_invariants(pevs, len(pg.splitlines()))
    assert any("pgbouncer:sec_pgbouncer" in e.event_id for e in pevs), pevs


def test_tier194_extractors() -> None:
    """Tier-194 (#952-#956 -> 956 Universal Languages, Prism v24.1 · HISTORIC WAVE 200)."""
    # 1. PulseAudio Daemon Script (.pa, #952)
    pa = ".ifexists module-udev-detect.so\nload-module module-udev-detect\n.endif\nset-default-sink alsa_output\n"
    pevs = extract_skeleton(pa, "default.pa")
    _assert_disjoint_invariants(pevs, len(pa.splitlines()))
    assert any("pa:load-module_module-udev-detect" in e.event_id for e in pevs), pevs

    # 2. Gerris CFD (.gfs, #953)
    gf = "1 0 GfsSimulation GfsBox GfsGEdge {} {\n  Time { end = 10 }\n  Refine 6\n  OutputPPM { step = 0.1 } out.ppm\n}\n"
    gevs = extract_skeleton(gf, "vortex.gfs")
    _assert_disjoint_invariants(gevs, len(gf.splitlines()))
    assert any("gfs:Time_L2" in e.event_id for e in gevs), gevs

    # 3. MSBuild VS Project Filters (.filters, #954)
    fl = '<Project ToolsVersion="4.0">\n  <ItemGroup>\n    <Filter Include="Source Files"/>\n  </ItemGroup>\n</Project>\n'
    fevs = extract_skeleton(fl, "app.filters")
    _assert_disjoint_invariants(fevs, len(fl.splitlines()))
    assert any("filters:filter_Source_Files" in e.event_id for e in fevs), fevs

    # 4. ARPA N-Gram Language Model (.arpa, #955)
    ar = "\\data\\\nngram 1=3\n\\1-grams:\n-1.2 hello\n\\2-grams:\n-0.5 hello world\n\\end\\\n"
    aevs = extract_skeleton(ar, "lm.arpa")
    _assert_disjoint_invariants(aevs, len(ar.splitlines()))
    assert any("arpa:sec_1-grams" in e.event_id for e in aevs), aevs

    # 5. CVRPLIB Vehicle Routing (.vrp, #956)
    vr = "NAME : A-n32-k5\nDIMENSION : 32\nNODE_COORD_SECTION\n1 82 76\nDEMAND_SECTION\n1 0\nDEPOT_SECTION\n1\nEOF\n"
    vevs = extract_skeleton(vr, "route.vrp")
    _assert_disjoint_invariants(vevs, len(vr.splitlines()))
    assert any("vrp:sec_node_coord_section" in e.event_id for e in vevs), vevs


def test_wave200_scala_ctor_blocks_and_php_obj_call_chain() -> None:
    """Wave 200 core heals: Scala primary-constructor imperative blocks & PHP top-level $obj->method(...) chains."""
    sc = (
        "class TileBlock(x: Int, y: Int) extends BlockTrait {\n"
        "  val io = new IO()\n"
        "  for (j <- 0 until y) {\n"
        "    for (i <- 0 until x) {\n"
        "      connect(i, j)\n"
        "    }\n"
        "  }\n"
        "}\n"
    )
    sevs = extract_skeleton(sc, "TileBlock.scala")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    assert any(e.kind == "block" and "TileBlock.init_L3" in e.event_id for e in sevs), sevs

    ph = (
        "<?php declare(strict_types=1);\n"
        "$config = new Config;\n"
        "$config->setFinder($finder)\n"
        "    ->setRules([\n"
        "        'array_syntax' => ['syntax' => 'short'],\n"
        "    ]);\n"
    )
    pevs = extract_skeleton(ph, ".php-cs-fixer.dist.php")
    _assert_disjoint_invariants(pevs, len(ph.splitlines()))
    assert any(e.kind == "block" and "config.setFinder" in e.event_id and e.end_line == 6 for e in pevs), pevs


def test_tier195_extractors() -> None:
    """Tier-195 (#957-#961 -> 961 Universal Languages, Prism v24.2)."""
    # 1. Altera AHDL (.tdf, #957)
    td = 'INCLUDE "lpm_add_sub.inc";\nSUBDESIGN adder (a[7..0], b[7..0] : INPUT; q[7..0] : OUTPUT;)\nBEGIN\n  q[] = a[] + b[];\nEND;\n'
    tevs = extract_skeleton(td, "adder.tdf")
    _assert_disjoint_invariants(tevs, len(td.splitlines()))
    assert any("tdf:subdesign_adder" in e.event_id for e in tevs), tevs

    # 2. Xilinx EDK (.mhs, #958)
    mh = "BEGIN microblaze\n PARAMETER INSTANCE = mb_0\nEND\nBEGIN axi_uartlite\n PARAMETER INSTANCE = uart_0\nEND\n"
    mevs = extract_skeleton(mh, "system.mhs")
    _assert_disjoint_invariants(mevs, len(mh.splitlines()))
    assert any("mhs:ip_microblaze" in e.event_id for e in mevs), mevs

    # 3. Calibre SVRF (.svrf, #959)
    sv = "LAYER M1 10\nM1.W.1 {\n  @ Min width 0.14\n  INT M1 < 0.14\n}\n"
    sevs = extract_skeleton(sv, "drc.svrf")
    _assert_disjoint_invariants(sevs, len(sv.splitlines()))
    assert any("svrf:rule_M1.W.1" in e.event_id for e in sevs), sevs

    # 4. Unity InputActions + Blockdiag (.inputactions/.diag, #960)
    ia = '{\n  "name": "PlayerControls",\n  "maps": [\n    {\n      "name": "Gameplay",\n      "actions": []\n    }\n  ],\n  "controlSchemes": []\n}\n'
    ievs = extract_skeleton(ia, "player.inputactions")
    _assert_disjoint_invariants(ievs, len(ia.splitlines()))
    assert any("inputactions:maps_name" in e.event_id for e in ievs), ievs
    dg = "blockdiag {\n  A -> B;\n  group web {\n    C -> D;\n  }\n}\n"
    devs = extract_skeleton(dg, "arch.diag")
    _assert_disjoint_invariants(devs, len(dg.splitlines()))
    assert any("diag:group_web" in e.event_id for e in devs), devs

    # 5. Monit Process Supervisor (.monitrc, #961)
    mo = 'set daemon 30\ncheck process nginx with pidfile /run/nginx.pid\n  start program = "/etc/init.d/nginx start"\ninclude /etc/monit.d/*\n'
    moevs = extract_skeleton(mo, "services.monitrc")
    _assert_disjoint_invariants(moevs, len(mo.splitlines()))
    assert any("monitrc:check_process_nginx" in e.event_id for e in moevs), moevs


def test_wave201_ts_indented_export_and_elixir_heredoc_attr() -> None:
    """Wave 201 core heals: TS indented top-level `export` declarations & Elixir plain `@attr \"\"\"...\"\"\"` heredocs."""
    ts = (
        "export const A = { x: 1 } as const;\n\n"
        "  export const B = {\n"
        "    items: ['one', 'two'],\n"
        "  };\n"
    )
    tevs = extract_skeleton(ts, "defs.ts")
    _assert_disjoint_invariants(tevs, len(ts.splitlines()))
    assert any("defs.ts::B" == e.event_id and e.end_line == 5 for e in tevs), tevs

    ex = (
        "defmodule Demo.New do\n"
        '  @mix_template """\n'
        "  defmodule Inner do\n"
        "  end\n"
        '  """\n'
        "  def run, do: @mix_template\n"
        "end\n"
    )
    eevs = extract_skeleton(ex, "new.ex")
    _assert_disjoint_invariants(eevs, len(ex.splitlines()))
    assert any("Demo.New.mix_template" in e.event_id and e.end_line == 5 for e in eevs), eevs


def test_tier196_extractors() -> None:
    """Tier-196 (#962-#966 -> 966 Universal Languages, Prism v24.3)."""
    # 1. PHP Regression Test Spec (.phpt, #962)
    pt = "--TEST--\nTest array_sum\n--FILE--\n<?php var_dump(array_sum([1, 2])); ?>\n--EXPECT--\nint(3)\n"
    pevs = extract_skeleton(pt, "array_sum.phpt")
    _assert_disjoint_invariants(pevs, len(pt.splitlines()))
    assert any("phpt:sec_file" in e.event_id for e in pevs), pevs

    # 2. Swift GYB Template (.gyb, #963)
    gy = "% for bits in [8, 16]:\npublic struct Int${bits} {\n  public func add() {}\n}\n% end\n"
    gevs = extract_skeleton(gy, "Int.swift.gyb")
    _assert_disjoint_invariants(gevs, len(gy.splitlines()))
    assert any("gyb:struct_Int_bits" in e.event_id for e in gevs), gevs

    # 3. R Documentation (.rd, #964)
    rd = "\\name{lm}\n\\title{Linear Models}\n\\usage{\nlm(formula, data)\n}\n\\examples{\nlm(y ~ x)\n}\n"
    revs = extract_skeleton(rd, "lm.rd")
    _assert_disjoint_invariants(revs, len(rd.splitlines()))
    assert any("rd:usage" in e.event_id for e in revs), revs

    # 4. Ruby Jbuilder (.jbuilder, #965)
    jb = "json.user do\n  json.id @user.id\nend\n"
    jevs = extract_skeleton(jb, "show.json.jbuilder")
    _assert_disjoint_invariants(jevs, len(jb.splitlines()))
    assert any("jbuilder:json.user_do" in e.event_id for e in jevs), jevs

    # 5. Perl PSGI (.psgi, #966)
    ps = "use Plack::Builder;\nsub app { return [200, [], ['ok']]; }\nbuilder {\n  mount '/' => \\&app;\n};\n"
    psevs = extract_skeleton(ps, "app.psgi")
    _assert_disjoint_invariants(psevs, len(ps.splitlines()))
    assert any("psgi:sub_app" in e.event_id for e in psevs), psevs


def test_wave202_haskell_multiline_foreign_import() -> None:
    """Wave 202 core heal: Haskell multi-line `foreign import` / `foreign export` FFI declarations."""
    hs = (
        "module Graphics.X11.Xlib.Context where\n\n"
        '-- | interface to XSetArcMode\n'
        'foreign import ccall unsafe "HsXlib.h XSetArcMode"\n'
        "        setArcMode :: Display -> GC -> ArcMode -> IO ()\n\n"
        'foreign import ccall unsafe "HsXlib.h XSetLineAttributes"\n'
        "        setLineAttributes :: Display -> GC -> CInt ->\n"
        "                             CapStyle -> IO ()\n"
    )
    evs = extract_skeleton(hs, "Context.hs")
    _assert_disjoint_invariants(evs, len(hs.splitlines()))
    assert any(e.kind == "func" and e.event_id == "Context.hs::setArcMode" and e.start_line == 3 and e.end_line == 5 for e in evs), evs
    assert any(e.kind == "func" and e.event_id == "Context.hs::setLineAttributes" and e.end_line == 9 for e in evs), evs


def test_tier197_extractors() -> None:
    """Tier-197 (#967-#971 -> 971 Universal Languages, Prism v24.4 · HISTORIC 19,000 REPOS!)."""
    # 1. MUGEN Fighting Game (.cns, #967)
    cn = "[Data]\nlife = 1000\n[Statedef 200]\ntype = S\n[State 200, 1]\ntype = HitDef\n"
    cevs = extract_skeleton(cn, "ryu.cns")
    _assert_disjoint_invariants(cevs, len(cn.splitlines()))
    assert any("cns:sec_Statedef_200" in e.event_id for e in cevs), cevs

    # 2. LCOV Coverage Trace (.lcov, #968)
    lc = "TN:\nSF:src/core.c\nDA:1,5\nend_of_record\nSF:src/net.c\nDA:1,2\nend_of_record\n"
    levs = extract_skeleton(lc, "cov.lcov")
    _assert_disjoint_invariants(levs, len(lc.splitlines()))
    assert any("lcov:sf_core.c" in e.event_id for e in levs), levs

    # 3. ANSYS Fluent Journal (.jou, #969)
    jo = "/file/read-case airfoil.cas\n/define/models/viscous/kw-sst yes\n/solve/iterate 500\n"
    jevs = extract_skeleton(jo, "sim.jou")
    _assert_disjoint_invariants(jevs, len(jo.splitlines()))
    assert any("jou:cmd_solve_iterate" in e.event_id for e in jevs), jevs

    # 4. OpenBVE 3D Train Model (.b3d, #970)
    b3 = "[MeshBuilder]\nVertex 0,0,0\n[Texture]\nLoad body.png\n"
    bevs = extract_skeleton(b3, "car.b3d")
    _assert_disjoint_invariants(bevs, len(b3.splitlines()))
    assert any("b3d:meshbuilder_L1" in e.event_id for e in bevs), bevs

    # 5. Vifm RC (.vifmrc, #971)
    vf = "set vicmd=vim\ncommand! df df -h %m 2> /dev/null\nfiletype *.pdf zathura %c &\n"
    vevs = extract_skeleton(vf, "config.vifmrc")
    _assert_disjoint_invariants(vevs, len(vf.splitlines()))
    assert any("vifmrc:filetype_pdf" in e.event_id for e in vevs), vevs


def test_wave203_rust_multiline_cfg_attr_and_elixir_phoenix_attr_slot() -> None:
    """Wave 203 core heals: Rust multi-line `#[cfg(...)]` attributes & Elixir Phoenix `attr`/`set`/`slot`."""
    rs = (
        "#[cfg(any(\n"
        '    target_os = "linux",\n'
        '    target_os = "android"\n'
        "))]\n"
        "pub use libc::rlimit64 as rlimit;\n"
    )
    revs = extract_skeleton(rs, "bindings.rs")
    _assert_disjoint_invariants(revs, len(rs.splitlines()))
    assert any(e.kind == "imports" and e.start_line == 1 and e.end_line == 5 for e in revs), revs

    ex = (
        "defmodule Cinder.Next do\n"
        "  use Phoenix.Component\n"
        "  attr :id, :string, required: true\n"
        "  attr :query, :any\n"
        "  slot :field,\n"
        "    required: true do\n"
        "    attr :name, :string\n"
        "  end\n"
        "end\n"
    )
    eevs = extract_skeleton(ex, "next.ex")
    _assert_disjoint_invariants(eevs, len(ex.splitlines()))
    assert any("Cinder.Next.fields" in e.event_id for e in eevs), eevs
    assert any("Cinder.Next.slot_field" in e.event_id and e.end_line == 8 for e in eevs), eevs


def test_tier198_extractors() -> None:
    """Tier-198 (#972-#976 -> 976 Universal Languages, Prism v24.5)."""
    # 1. TPTP Theorem Proving (.p, #972)
    tp = "include('Axioms/SET001.ax').\nfof(ax1, axiom, ![X]: p(X)).\nfof(goal, conjecture, ?[X]: p(X)).\n"
    tevs = extract_skeleton(tp, "pelletier.p")
    _assert_disjoint_invariants(tevs, len(tp.splitlines()))
    assert any("p:fof_ax1" in e.event_id for e in tevs), tevs

    # 2. textX Grammar (.tx, #973)
    tx = "Program:\n  'begin' commands*=Command 'end';\nCommand:\n  InitialCommand | MoveCommand;\n"
    xevs = extract_skeleton(tx, "robot.tx")
    _assert_disjoint_invariants(xevs, len(tx.splitlines()))
    assert any("tx:rule_Program" in e.event_id for e in xevs), xevs

    # 3. Ruby Capistrano (.cap, #974)
    cp = "namespace :deploy do\n  task :restart do\n    on roles(:app) { execute :touch }\n  end\nend\n"
    cevs = extract_skeleton(cp, "deploy.cap")
    _assert_disjoint_invariants(cevs, len(cp.splitlines()))
    assert any("cap:task_restart" in e.event_id for e in cevs), cevs

    # 4. X11 xbindkeysrc (.xbindkeysrc, #975)
    xb = '"xterm"\n  Control+Shift + q\n"amixer set Master 5%+"\n  XF86AudioRaiseVolume\n'
    bevs = extract_skeleton(xb, "keys.xbindkeysrc")
    _assert_disjoint_invariants(bevs, len(xb.splitlines()))
    assert any("xbindkeysrc:bind_xterm" in e.event_id for e in bevs), bevs

    # 5. SNMP SMIv2 (.smiv2, #976)
    sm = 'IF-MIB DEFINITIONS ::= BEGIN\nifMIB MODULE-IDENTITY\n  LAST-UPDATED "200006140000Z"\nifNumber OBJECT-TYPE\n  SYNTAX Integer32\nEND\n'
    sevs = extract_skeleton(sm, "if.smiv2")
    _assert_disjoint_invariants(sevs, len(sm.splitlines()))
    assert any("smiv2:definitions_IF-MIB" in e.event_id for e in sevs), sevs


def test_tier199_extractors() -> None:
    """Tier-199 (#977-#981 -> 981 Universal Languages, Prism v24.6)."""
    # 1. Metamath Zero (.mm0, #977)
    mm = "sort wff;\nterm imp (ph ps: wff): wff;\naxiom ax1 (a b: wff): $ a -> b -> a $;\ntheorem id (a: wff): $ a -> a $;\n"
    mevs = extract_skeleton(mm, "peano.mm0")
    _assert_disjoint_invariants(mevs, len(mm.splitlines()))
    assert any("mm0:theorem_id" in e.event_id for e in mevs), mevs

    # 2. OCaml Eliom (.eliom, #978)
    el = "[%%shared\n  open Eliom_content\n]\nmodule App = Eliom_registration.App(struct end)\n"
    eevs = extract_skeleton(el, "app.eliom")
    _assert_disjoint_invariants(eevs, len(el.splitlines()))
    assert any("eliom:sec_shared_L1" in e.event_id for e in eevs), eevs

    # 3. Fortran Fypp (.fypp, #979)
    fy = "#:def kinds()\n#:enddef\nmodule linalg_mod\ncontains\n  subroutine gemm_kern(a, b)\n  end subroutine\nend module\n"
    fevs = extract_skeleton(fy, "linalg.fypp")
    _assert_disjoint_invariants(fevs, len(fy.splitlines()))
    assert any("fypp:subroutine_gemm_kern" in e.event_id for e in fevs), fevs

    # 4. Ruby Builder XML (.builder, #980)
    bl = "xml.instruct! :xml\nxml.rss version: '2.0' do\n  xml.channel do\n    xml.title 'Feed'\n  end\nend\n"
    bevs = extract_skeleton(bl, "feed.xml.builder")
    _assert_disjoint_invariants(bevs, len(bl.splitlines()))
    assert any("builder:xml.rss_L2" in e.event_id for e in bevs), bevs

    # 5. Erlang Escript (.escript, #981)
    es = '#!/usr/bin/env escript\n-mode(compile).\nmain(Args) ->\n    io:format("~p~n", [Args]).\n'
    sevs = extract_skeleton(es, "cli.escript")
    _assert_disjoint_invariants(sevs, len(es.splitlines()))
    assert any("escript:fn_main" in e.event_id for e in sevs), sevs

    # Wave 205 core heals:
    # (a) Elixir escaped `\"""` inside `@moduledoc """..."""` must not terminate heredoc early
    ex_doc = (
        "defmodule SEO.LLMs do\n"
        '  @moduledoc """\n'
        "  Example:\n"
        '      \\"""\n'
        "      body\n"
        '      \\"""\n'
        '  """\n'
        "  def render(x), do: x\n"
        "end\n"
    )
    ex_evs = extract_skeleton(ex_doc, "llms.ex")
    _assert_disjoint_invariants(ex_evs, len(ex_doc.splitlines()))
    doc_ev = next(e for e in ex_evs if e.kind == "doc")
    assert doc_ev.start_line == 2 and doc_ev.end_line == 7, ex_evs
    assert any(e.kind == "method" and "render" in e.event_id for e in ex_evs), ex_evs

    # (b) Ruby namespaced multi-line constant hash (`Net::HTTP::STATUS_CODES = { ... }`)
    rb_src = (
        "require_relative '../http'\n"
        "Net::HTTP::STATUS_CODES = {\n"
        "  200 => 'OK',\n"
        "  404 => 'Not Found',\n"
        "}\n"
    )
    rb_evs = extract_skeleton(rb_src, "status.rb")
    _assert_disjoint_invariants(rb_evs, len(rb_src.splitlines()))
    c_ev = next(e for e in rb_evs if "Net::HTTP::STATUS_CODES" in e.event_id)
    assert c_ev.start_line == 2 and c_ev.end_line == 5, rb_evs


def test_tier200_extractors() -> None:
    """Tier-200 (#982-#986 -> 986 Universal Languages, Prism v24.7)."""
    # 1. CVC / CVC4 SMT (.cvc, #982)
    cvc = "x, y: INT;\nASSERT x + y = 10;\nQUERY x > 0;\n"
    cevs = extract_skeleton(cvc, "arith.cvc")
    _assert_disjoint_invariants(cevs, len(cvc.splitlines()))
    assert len(cevs) >= 2, cevs

    # 2. Smalltalk STON (.ston, #983)
    st = "OrderedCollection [\n  Point { #x : 1, #y : 2 },\n  Point { #x : 3, #y : 4 }\n]\n"
    sevs = extract_skeleton(st, "points.ston")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert len(sevs) >= 1, sevs

    # 3. Groovy .gvy (#984)
    gv = "package demo\nclass Greeter {\n  def hello(name) { println name }\n}\n"
    gevs = extract_skeleton(gv, "greeter.gvy")
    _assert_disjoint_invariants(gevs, len(gv.splitlines()))
    assert len(gevs) >= 1, gevs

    # 4. YAP Prolog (.yap, #985)
    yp = ":- module(lists, [append/3]).\nappend([], L, L).\nappend([H|T], L, [H|R]) :- append(T, L, R).\n"
    yevs = extract_skeleton(yp, "lists.yap")
    _assert_disjoint_invariants(yevs, len(yp.splitlines()))
    assert len(yevs) >= 2, yevs

    # 5. MetaImage / NRRD (.mhd, #986)
    mh = "ObjectType = Image\nNDims = 3\nDimSize = 128 128 64\nElementType = MET_SHORT\nElementDataFile = vol.raw\n"
    mevs = extract_skeleton(mh, "scan.mhd")
    _assert_disjoint_invariants(mevs, len(mh.splitlines()))
    assert len(mevs) >= 2, mevs

    # Wave 206 core heal: Haskell multi-line QuasiQuote (`[r| ... |]`) containing col-0 lines
    hs_qq = (
        "{-# LANGUAGE QuasiQuotes #-}\n"
        "module Html where\n"
        "heading :: String\n"
        "heading =\n"
        "  [r|\n"
        "<!doctype html>\n"
        "<html></html>\n"
        "|]\n"
        "footer :: String\n"
        'footer = "ok"\n'
    )
    h_evs = extract_skeleton(hs_qq, "Html.hs")
    _assert_disjoint_invariants(h_evs, len(hs_qq.splitlines()))
    hd_ev = next(e for e in h_evs if "heading" in e.event_id)
    assert hd_ev.start_line == 3 and hd_ev.end_line == 8, h_evs
    assert any("footer" in e.event_id for e in h_evs), h_evs


def test_tier201_extractors() -> None:
    """Tier-201 (#987-#991 -> 991 Universal Languages, Prism v24.8)."""
    # 1. Tera / Askama (.tera, #987)
    tr = "{% extends 'base.html' %}\n{% block content %}\n<h1>{{ title }}</h1>\n{% endblock %}\n"
    tevs = extract_skeleton(tr, "page.tera")
    _assert_disjoint_invariants(tevs, len(tr.splitlines()))
    assert len(tevs) >= 1, tevs

    # 2. Autoconf/Make (.make, #988)
    mk = "CC = gcc\nall: build\n\t$(CC) main.c -o app\nclean:\n\trm -f app\n"
    mevs = extract_skeleton(mk, "rules.make")
    _assert_disjoint_invariants(mevs, len(mk.splitlines()))
    assert len(mevs) >= 2, mevs

    # 3. gEDA PCB (.pcb, #989)
    pcb = 'PCB["board" 600000 500000]\nGrid[1000.0 0 0 0]\nLayer(1 "top")\n(\n  Line[0 0 100 100 10 20 "clearline"]\n)\n'
    pevs = extract_skeleton(pcb, "board.pcb")
    _assert_disjoint_invariants(pevs, len(pcb.splitlines()))
    assert len(pevs) >= 2, pevs

    # 4. RScript (.rscript, #990)
    rs = "#!/usr/bin/env Rscript\nlibrary(stats)\ncompute <- function(x) {\n  mean(x)\n}\n"
    revs = extract_skeleton(rs, "fit.rscript")
    _assert_disjoint_invariants(revs, len(rs.splitlines()))
    assert len(revs) >= 2, revs

    # 5. XBEL Bookmarks (.xbel, #991)
    xb = '<?xml version="1.0"?>\n<xbel version="1.0">\n  <folder id="f1">\n    <title>Docs</title>\n    <bookmark href="https://example.org"><title>Ex</title></bookmark>\n  </folder>\n</xbel>\n'
    xevs = extract_skeleton(xb, "marks.xbel")
    _assert_disjoint_invariants(xevs, len(xb.splitlines()))
    assert len(xevs) >= 1, xevs

    # Wave 207 core heals:
    # (a) Swift 5.9+ `#Preview(...) { ... }` freestanding macro blocks
    sw_src = (
        "import SwiftUI\n"
        '#Preview("Default") {\n'
        "    Text(\"Hello\")\n"
        "}\n"
        '#Preview("Dark") {\n'
        "    Text(\"World\")\n"
        "}\n"
    )
    sw_evs = extract_skeleton(sw_src, "View.swift")
    _assert_disjoint_invariants(sw_evs, len(sw_src.splitlines()))
    previews = [e for e in sw_evs if e.kind == "block" and "Preview" in e.event_id]
    assert len(previews) == 2 and previews[0].start_line == 2 and previews[1].end_line == 7, sw_evs

    # (b) Ruby class/module-body `do ... end` DSL blocks (Rails Engine initializer / RSpec)
    rb_dsl = (
        "module Spotlight\n"
        "  class Engine < ::Rails::Engine\n"
        "    initializer :yamlbuilder do\n"
        "      ActiveSupport.on_load :action_view do\n"
        "        register_handler\n"
        "      end\n"
        "    end\n"
        "  end\n"
        "end\n"
    )
    rb_evs = extract_skeleton(rb_dsl, "engine.rb")
    _assert_disjoint_invariants(rb_evs, len(rb_dsl.splitlines()))
    init_ev = next(e for e in rb_evs if e.kind == "block" and "initializer" in e.event_id)
    assert init_ev.start_line == 3 and init_ev.end_line == 7, rb_evs


def test_tier202_extractors() -> None:
    """Tier-202 (#992-#996 -> 996 Universal Languages, Prism v24.9)."""
    # 1. CSON (.cson, #992)
    cs = "scopeName: 'source.python'\nname: 'Python'\npatterns:\n  [\n    include: '#strings'\n  ]\n"
    cevs = extract_skeleton(cs, "python.cson")
    _assert_disjoint_invariants(cevs, len(cs.splitlines()))
    assert len(cevs) >= 2, cevs

    # 2. JST Templates (.jst, #993)
    jt = "<% if (user) { %>\n  <h1><%= user.name %></h1>\n<% } %>\n"
    jevs = extract_skeleton(jt, "card.jst")
    _assert_disjoint_invariants(jevs, len(jt.splitlines()))
    assert len(jevs) >= 1, jevs

    # 3. Ada GNAT .adc (#994)
    ad = "pragma Restrictions (No_Tasking);\npragma Profile (Ravenscar);\n"
    aevs = extract_skeleton(ad, "gnat.adc")
    _assert_disjoint_invariants(aevs, len(ad.splitlines()))
    assert len(aevs) >= 2, aevs

    # 4. Procmail (.procmail, #995)
    pm = "MAILDIR=$HOME/Mail\n:0:\n* ^Subject:.*PATCH\npatches/\n"
    pevs = extract_skeleton(pm, "rules.procmail")
    _assert_disjoint_invariants(pevs, len(pm.splitlines()))
    assert len(pevs) >= 2, pevs

    # 5. Radare2 (.radare2, #996)
    r2 = "aaa\ns main\npdf @ main\n"
    revs = extract_skeleton(r2, "analyze.radare2")
    _assert_disjoint_invariants(revs, len(r2.splitlines()))
    assert len(revs) >= 1, revs

    # Wave 208 core heals:
    # (a) Haskell GHC MagicHash (`#`) identifiers (`anyAsciiDecimalWord#`)
    hs_mh = (
        "{-# LANGUAGE UnboxedTuples, MagicHash #-}\n"
        "module Numbers where\n"
        "anyAsciiDecimalWord# :: Addr# -> Word#\n"
        "anyAsciiDecimalWord# s = 0##\n"
    )
    mh_evs = extract_skeleton(hs_mh, "Numbers.hs")
    _assert_disjoint_invariants(mh_evs, len(hs_mh.splitlines()))
    assert any("anyAsciiDecimalWord#" in e.event_id for e in mh_evs), mh_evs

    # (b) OCaml / HOL Light uppercase `let THEOREM = prove ...` bindings
    ml_hol = (
        "open Parser\n"
        "let REAL_OF_NUM_LT = prove\n"
        " (`!m n. &m < &n <=> m < n`,\n"
        "  REWRITE_TAC[]);;\n"
    )
    ml_evs = extract_skeleton(ml_hol, "real.ml")
    _assert_disjoint_invariants(ml_evs, len(ml_hol.splitlines()))
    assert any("REAL_OF_NUM_LT" in e.event_id for e in ml_evs), ml_evs


def test_tier203_extractors() -> None:
    """HISTORIC Tier-203 (#997-#1001 -> 1,001 UNIVERSAL LANGUAGES!! Prism v25.0)."""
    # 1. Checksum Manifests (.sha256, #997)
    sh = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  release.tar.gz\n"
    sevs = extract_skeleton(sh, "SHA256SUMS.sha256")
    _assert_disjoint_invariants(sevs, len(sh.splitlines()))
    assert len(sevs) >= 1, sevs

    # 2. Shotcut MLT Project (.shotcut, #998)
    sc = '<mlt>\n  <producer id="p0"><property name="resource">clip.mp4</property></producer>\n  <playlist id="pl0"><entry producer="p0"/></playlist>\n</mlt>\n'
    cevs = extract_skeleton(sc, "edit.shotcut")
    _assert_disjoint_invariants(cevs, len(sc.splitlines()))
    assert len(cevs) >= 1, cevs

    # 3. CloudFormation (.cfn, #999)
    cf = "AWSTemplateFormatVersion: '2010-09-09'\nResources:\n  MyBucket:\n    Type: AWS::S3::Bucket\nOutputs:\n  Name:\n    Value: !Ref MyBucket\n"
    fevs = extract_skeleton(cf, "stack.cfn")
    _assert_disjoint_invariants(fevs, len(cf.splitlines()))
    assert len(fevs) >= 2, fevs

    # 4. CNC EIA Toolpath (.eia, #1000)
    ei = "%\nO0001 (FACING)\nG90 G54 G00 X0.0 Y0.0\nG01 Z-1.0 F200\nM30\n%\n"
    eevs = extract_skeleton(ei, "part.eia")
    _assert_disjoint_invariants(eevs, len(ei.splitlines()))
    assert len(eevs) >= 1, eevs

    # 5. Explicit-Extension Compute Kernel (.opencl, #1001!)
    cl = "__kernel void vec_add(__global const float* a, __global float* b) {\n  int i = get_global_id(0);\n  b[i] += a[i];\n}\n"
    kevs = extract_skeleton(cl, "vec_add.opencl")
    _assert_disjoint_invariants(kevs, len(cl.splitlines()))
    assert len(kevs) >= 1, kevs

    # Wave 209 core heal: Rust `impl` associated `const` items (`rust_rrule_rs`)
    rs_impl = (
        "pub struct Tz;\n"
        "impl Tz {\n"
        "    pub fn name(&self) -> &str { \"UTC\" }\n"
        "    #[allow(non_upper_case_globals)]\n"
        "    pub const LOCAL: Self = Self;\n"
        "    pub const UTC: Self = Self;\n"
        "}\n"
    )
    revs = extract_skeleton(rs_impl, "timezone.rs")
    _assert_disjoint_invariants(revs, len(rs_impl.splitlines()))
    assert any("LOCAL" in e.event_id for e in revs), revs


def test_tier204_extractors() -> None:
    """Tier-204 (#1002-#1006 -> 1,006 Universal Languages, Prism v25.1)."""
    # 1. Netpbm ASCII (.ppm, #1002)
    pm = "P3\n# sample\n2 2\n255\n255 0 0 0 255 0\n"
    pevs = extract_skeleton(pm, "img.ppm")
    _assert_disjoint_invariants(pevs, len(pm.splitlines()))
    assert len(pevs) >= 1, pevs

    # 2. GNU Patch Rejects (.rej, #1003)
    rj = "--- a/foo.c\n+++ b/foo.c\n@@ -1,3 +1,3 @@\n-old\n+new\n"
    revs = extract_skeleton(rj, "foo.rej")
    _assert_disjoint_invariants(revs, len(rj.splitlines()))
    assert len(revs) >= 2, revs

    # 3. Linker Version / libabigail (.ver, #1004)
    vr = "LIBFOO_1.0 {\n  global:\n    foo_init;\n  local:\n    *;\n};\n"
    vevs = extract_skeleton(vr, "libfoo.ver")
    _assert_disjoint_invariants(vevs, len(vr.splitlines()))
    assert len(vevs) >= 2, vevs

    # 4. ARM Scatter Linker (.scat, #1005)
    sc = "LR_IROM1 0x08000000 0x00080000 {\n  ER_IROM1 0x08000000 {\n    *.o (RESET)\n  }\n}\n"
    sevs = extract_skeleton(sc, "mem.scat")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    assert len(sevs) >= 2, sevs

    # 5. VASP / QE Electronic Structure (.bands, #1006)
    bd = "&BANDS\n  prefix = 'si'\n/\nk-point 1 : 0.0 0.0 0.0\n  -5.2 1.1\n"
    bevs = extract_skeleton(bd, "si.bands")
    _assert_disjoint_invariants(bevs, len(bd.splitlines()))
    assert len(bevs) >= 2, bevs


def test_tier205_extractors() -> None:
    """Tier-205 (#1007-#1011 -> 1,011 Universal Languages, Prism v25.2)."""
    # 1. Cron (.cron, #1007)
    cr = "MAILTO=ops@example.org\n@daily /usr/local/bin/backup.sh\n0 3 * * 0 root /usr/sbin/prune\n"
    cevs = extract_skeleton(cr, "backup.cron")
    _assert_disjoint_invariants(cevs, len(cr.splitlines()))
    assert len(cevs) >= 2, cevs

    # 2. GHC Heap Profile (.hp, #1008)
    hp = 'JOB "prog"\nBEGIN_SAMPLE 0.0\n  Main 1024\nEND_SAMPLE 0.0\n'
    hevs = extract_skeleton(hp, "prog.hp")
    _assert_disjoint_invariants(hevs, len(hp.splitlines()))
    assert len(hevs) >= 2, hevs

    # 3. Bioinformatics GVF/BLAST (.blast, #1009)
    bl = "##gff-version 3\nQuery= seq1\n>ref_hit1\n  Score = 100\n"
    bevs = extract_skeleton(bl, "hits.blast")
    _assert_disjoint_invariants(bevs, len(bl.splitlines()))
    assert len(bevs) >= 2, bevs

    # 4. CIL/ILASM & LLVM (.ilasm, #1010)
    il = ".assembly Demo {}\n.class public Foo {\n  .method static void Main() {\n    ret\n  }\n}\n"
    ievs = extract_skeleton(il, "mod.ilasm")
    _assert_disjoint_invariants(ievs, len(il.splitlines()))
    assert len(ievs) >= 2, ievs

    # 5. Nix Narinfo (.narinfo, #1011)
    nr = "StorePath: /nix/store/abc-foo\nURL: nar/abc.nar.xz\nNarSize: 4096\n"
    nevs = extract_skeleton(nr, "pkg.narinfo")
    _assert_disjoint_invariants(nevs, len(nr.splitlines()))
    assert len(nevs) >= 2, nevs


def test_tier206_extractors() -> None:
    """Tier-206 (#1012-#1016 -> 1,016 Universal Languages, Prism v25.3)."""
    # 1. QBF / AIGER (.aiger, #1012)
    ag = "aag 3 2 0 1 1\n2\n4\n6\n6 2 4\ni0 x\no0 y\n"
    aevs = extract_skeleton(ag, "prob.aiger")
    _assert_disjoint_invariants(aevs, len(ag.splitlines()))
    assert len(aevs) >= 2, aevs

    # 2. GIS World Files (.jgw, #1013)
    jg = "0.5\n0.0\n0.0\n-0.5\n100.0\n200.0\n"
    jevs = extract_skeleton(jg, "map.jgw")
    _assert_disjoint_invariants(jevs, len(jg.splitlines()))
    assert len(jevs) == 6, jevs

    # 3. Source Extractor Convolution (.conv, #1014)
    cv = "CONV NORM\n# 3x3 Gaussian\n1 2 1\n2 4 2\n1 2 1\n"
    cevs = extract_skeleton(cv, "gauss.conv")
    _assert_disjoint_invariants(cevs, len(cv.splitlines()))
    assert len(cevs) >= 2, cevs

    # 4. Gaussian 98/03 (.g03, #1015)
    g3 = "%chk=h2o.chk\n#P B3LYP/6-31G* Opt\n\nWater\n\n0 1\nO 0 0 0\n"
    gevs = extract_skeleton(g3, "h2o.g03")
    _assert_disjoint_invariants(gevs, len(g3.splitlines()))
    assert len(gevs) >= 2, gevs

    # 5. Terragrunt / Paket (.terragrunt, #1016)
    tg = 'include "root" {\n  path = find_in_parent_folders()\n}\ninputs = {\n  region = "us-west-2"\n}\n'
    tevs = extract_skeleton(tg, "env.terragrunt")
    _assert_disjoint_invariants(tevs, len(tg.splitlines()))
    assert len(tevs) >= 2, tevs


def test_tier207_extractors() -> None:
    """Tier-207 (#1017-#1021 -> 1,021 Universal Languages, Prism v25.4)."""
    # 1. IEC 61131-3 PLC (.iec, #1017)
    ic = "PROGRAM Main\nVAR_INPUT\n  Start : BOOL;\nEND_VAR\nEND_PROGRAM\n"
    ievs = extract_skeleton(ic, "ctrl.iec")
    _assert_disjoint_invariants(ievs, len(ic.splitlines()))
    assert len(ievs) >= 2, ievs

    # 2. Csound Spec (.csound, #1018)
    cs = "<CsInstruments>\ninstr 1\n  a1 oscili 0.5, 440\n  out a1\nendin\n</CsInstruments>\n"
    cevs = extract_skeleton(cs, "pad.csound")
    _assert_disjoint_invariants(cevs, len(cs.splitlines()))
    assert len(cevs) >= 2, cevs

    # 3. NASDAQ ITCH/OUCH (.itch, #1019)
    it = "message AddOrder {\n  uint64 ref;\n}\nmessage ExecOrder {\n  uint64 ref;\n}\n"
    it_evs = extract_skeleton(it, "feed.itch")
    _assert_disjoint_invariants(it_evs, len(it.splitlines()))
    assert len(it_evs) >= 2, it_evs

    # 4. Elixir Mix / SwiftPM (.mix, #1020)
    mx = "defmodule MyApp.MixProject do\n  def project do\n    [app: :my_app]\n  end\nend\n"
    mevs = extract_skeleton(mx, "proj.mix")
    _assert_disjoint_invariants(mevs, len(mx.splitlines()))
    assert len(mevs) >= 2, mevs

    # 5. Perl Header (.ph, #1021)
    ph = "require '_h2ph_pre.ph';\nsub EPERM () { 1; }\nsub ENOENT () { 2; }\n"
    pevs = extract_skeleton(ph, "errno.ph")
    _assert_disjoint_invariants(pevs, len(ph.splitlines()))
    assert len(pevs) >= 3, pevs


def test_scala_anon_class_val_area_recursion() -> None:
    """Wave 213 heal: large Scala `val x = ... new Area/Trait { ... }` recurses cleanly without GIANT_CONST."""
    inner_lines = [f"    val sig_{k} = {k}" for k in range(65)]
    src = (
        "package demo\n"
        "class CpuPlugin {\n"
        "  val small = new Area {\n"
        "    val a = 1\n"
        "  }\n"
        "  val logic = during setup new Area {\n"
        + "\n".join(inner_lines)
        + "\n"
        "    def step(): Int = sig_0\n"
        "  }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "CpuPlugin.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert by_id["CpuPlugin.small"].kind == "block"
    assert by_id["CpuPlugin.logic"].kind == "class"
    assert "CpuPlugin.logic.step" in by_id
    max_const = max((e.end_line - e.start_line + 1 for e in evs if e.kind == "const"), default=0)
    assert max_const <= 5, max_const


def test_tier208_extractors() -> None:
    """Tier-208 (#1022-#1026 -> 1,026 Universal Languages, Prism v25.5)."""
    # 1. Fortran 2018 / Fixed-form (.f18/.ftn, #1022)
    ft = "module solver\ncontains\nsubroutine step(x)\n  real :: x\nend subroutine\nend module\n"
    fevs = extract_skeleton(ft, "solve.f18")
    _assert_disjoint_invariants(fevs, len(ft.splitlines()))
    assert len(fevs) >= 2, fevs

    # 2. C# Script / VB.NET (.csx/.vbnet, #1023)
    cx = '#r "nuget: Newtonsoft.Json, 13.0.3"\nclass Runner {\n  public int Run() { return 1; }\n}\n'
    cevs = extract_skeleton(cx, "run.csx")
    _assert_disjoint_invariants(cevs, len(cx.splitlines()))
    assert len(cevs) >= 3, cevs

    # 3. Racket Load/Datum & Lisp-Py (.rktl/.rktd/.lpy, #1024)
    rk = "(require racket/base)\n(define (add a b)\n  (+ a b))\n"
    revs = extract_skeleton(rk, "cfg.rktl")
    _assert_disjoint_invariants(revs, len(rk.splitlines()))
    assert len(revs) >= 2, revs

    # 4. RISC-V / ARM64 / x64 ASM (.rv64/.arm64, #1025)
    rv = ".section .text\n.globl _start\n_start:\n  addi sp, sp, -16\n  ret\n"
    aevs = extract_skeleton(rv, "boot.rv64")
    _assert_disjoint_invariants(aevs, len(rv.splitlines()))
    assert len(aevs) >= 3, aevs

    # 5. CVC5 / BYacc (.cvc5/.byacc, #1026)
    cv = "(set-logic QF_LIA)\n(declare-const x Int)\n(assert (> x 0))\n(check-sat)\n"
    vevs = extract_skeleton(cv, "q.cvc5")
    _assert_disjoint_invariants(vevs, len(cv.splitlines()))
    assert len(vevs) >= 4, vevs


def test_tier209_extractors() -> None:
    """Tier-209 (#1027-#1031 -> 1,031 Universal Languages, Prism v25.6)."""
    # 1. JShell / Groovy DSL (.jsh/.gant, #1027)
    js = "import java.util.*;\nclass Helper {\n  void run() {}\n}\n"
    jevs = extract_skeleton(js, "init.jsh")
    _assert_disjoint_invariants(jevs, len(js.splitlines()))
    assert len(jevs) >= 3, jevs

    # 2. Pharo / Squeak (.pharo, #1028)
    ph = "Object subclass: #Point2D!\n!Point2D methodsFor: 'accessing'!\nx: val\n  x := val!\n"
    pevs = extract_skeleton(ph, "point.pharo")
    _assert_disjoint_invariants(pevs, len(ph.splitlines()))
    assert len(pevs) >= 3, pevs

    # 3. CNC Firmware Config (.klipper/.grbl, #1029)
    kl = "[stepper_x]\nstep_pin: PF0\n[extruder]\nnozzle_diameter: 0.4\n"
    kevs = extract_skeleton(kl, "printer.klipper")
    _assert_disjoint_invariants(kevs, len(kl.splitlines()))
    assert len(kevs) >= 2, kevs

    # 4. Thymeleaf / Kid / Rocker (.thymeleaf, #1030)
    th = '<div th:fragment="header">\n  <h1>Title</h1>\n</div>\n<section>\n  <p>Body</p>\n</section>\n'
    tevs = extract_skeleton(th, "view.thymeleaf")
    _assert_disjoint_invariants(tevs, len(th.splitlines()))
    assert len(tevs) >= 2, tevs

    # 5. OpenCL C++ / SYCL DPC++ (.clc, #1031)
    cl = "#include <sycl/sycl.hpp>\n__kernel void saxpy(float a, __global float* x) {\n  x[0] *= a;\n}\n"
    cevs = extract_skeleton(cl, "saxpy.clc")
    _assert_disjoint_invariants(cevs, len(cl.splitlines()))
    assert len(cevs) >= 2, cevs


def test_ocaml_functor_return_sig_before_struct() -> None:
    """Wave 215 heal: OCaml `module Make (U: sig ... end) : sig ... end = struct ... end` walks the `struct` body."""
    src = (
        "module Make\n"
        "  (O : Config)\n"
        "  (U : sig\n"
        "    val helper : int -> int\n"
        "  end)\n"
        "  :\n"
        "  sig\n"
        "    val run : int -> int\n"
        "  end\n"
        "  =\n"
        "struct\n"
        "  let step x = U.helper x + 1\n"
        "  let run x = step x\n"
        "end\n"
    )
    evs = extract_skeleton(src, "interpreter.ml")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = {e.event_id.split("::", 1)[1] for e in evs}
    assert "Make" in ids and "Make.step" in ids and "Make.run" in ids, ids


def test_tier210_extractors() -> None:
    """Tier-210 (#1032-#1036 -> 1,036 Universal Languages, Prism v25.7)."""
    # 1. C-- (.c--, #1032)
    cm = 'export fib;\nsection "data" {\n}\nfib(bits32 n) {\n  return (n);\n}\n'
    cevs = extract_skeleton(cm, "fib.c--")
    _assert_disjoint_invariants(cevs, len(cm.splitlines()))
    assert len(cevs) >= 3, cevs

    # 2. Maxima / Octave / Pluto (.pluto/.max, #1033)
    pl = "# ╔═╡ 11111111-2222-3333-4444-555555555555\nfunction f(x)\n  x + 1\nend\n"
    pevs = extract_skeleton(pl, "nb.pluto")
    _assert_disjoint_invariants(pevs, len(pl.splitlines()))
    assert len(pevs) >= 2, pevs

    # 3. LDAP / OID (.ldap, #1034)
    ld = "dn: dc=example,dc=org\nobjectclass ( 1.3.6.1.4.1 NAME 'myObj' )\n"
    levs = extract_skeleton(ld, "dir.ldap")
    _assert_disjoint_invariants(levs, len(ld.splitlines()))
    assert len(levs) >= 2, levs

    # 4. Salesforce Visualforce / PLSQL (.vfp, #1035)
    vf = '<apex:page controller="AcctCtrl">\n<apex:form>\n  <apex:pageBlock title="Details"/>\n</apex:form>\n</apex:page>\n'
    vevs = extract_skeleton(vf, "acct.vfp")
    _assert_disjoint_invariants(vevs, len(vf.splitlines()))
    assert len(vevs) >= 3, vevs

    # 5. Elixir / Wolfram Language Test (.wlt, #1036)
    wl = 'BeginTestSection["arith"]\nVerificationTest[1 + 1, 2]\nVerificationTest[2 * 3, 6]\n'
    wevs = extract_skeleton(wl, "math.wlt")
    _assert_disjoint_invariants(wevs, len(wl.splitlines()))
    assert len(wevs) >= 3, wevs


def test_ruby_const_class_new_do_end() -> None:
    """Wave 216 heal: Ruby `CONST = Class.new(...) do ... end` spans the full block and recurses cleanly."""
    src = (
        "module RDF\n"
        "  OWL = Class.new(RDF::StrictVocabulary) do\n"
        "    def self.label\n"
        "      'OWL'\n"
        "    end\n"
        "    term :Class\n"
        "  end\n"
        "end\n"
    )
    evs = extract_skeleton(src, "owl.rb")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert by_id["RDF.OWL"].kind == "class"
    assert by_id["RDF.OWL"].container_end_line == 7
    assert "RDF.OWL.self.label" in by_id, by_id


def test_tier211_extractors() -> None:
    """Tier-211 (#1037-#1041 -> 1,041 Universal Languages, Prism v25.8)."""
    # 1. Raku / Perl 6 (.pl6/.rakutest, #1037)
    rk = "use Test;\nclass Foo {\n  method bar() { 1 }\n}\nsub baz() { 2 }\n"
    revs = extract_skeleton(rk, "t.rakutest")
    _assert_disjoint_invariants(revs, len(rk.splitlines()))
    assert len(revs) >= 4, revs

    # 2. Puppet EPP / Salt / Ansible (.epp, #1038)
    ep = "<%- | $host | -%>\n<% if $host { %>\nserver <%= $host %>\n<% } %>\n"
    eevs = extract_skeleton(ep, "cfg.epp")
    _assert_disjoint_invariants(eevs, len(ep.splitlines()))
    assert len(eevs) >= 2, eevs

    # 3. Borgo / Myrddin / Chapel / SISAL (.borgo/.myr, #1039)
    bg = "use fmt\nstruct Node { val: int }\nfn run() { fmt.Println(1) }\n"
    bevs = extract_skeleton(bg, "main.borgo")
    _assert_disjoint_invariants(bevs, len(bg.splitlines()))
    assert len(bevs) >= 3, bevs

    # 4. Nim Config / Foreman / Systemd (.systemd, #1040)
    sd = "[Unit]\nDescription=Demo\n[Service]\nExecStart=/usr/bin/demo\n"
    sevs = extract_skeleton(sd, "app.systemd")
    _assert_disjoint_invariants(sevs, len(sd.splitlines()))
    assert len(sevs) >= 2, sevs

    # 5. VASP CONTCAR / Turbomole (.contcar, #1041)
    cc = "Si diamond\n1.0\n5.43 0 0\n0 5.43 0\n0 0 5.43\nSi\n2\nDirect\n0 0 0\n"
    cevs = extract_skeleton(cc, "si.contcar")
    _assert_disjoint_invariants(cevs, len(cc.splitlines()))
    assert len(cevs) >= 2, cevs


def test_julia_toplevel_macro_decl_coalescing() -> None:
    """Wave 217 heal: top-level Julia `@macro ...` decl runs coalesce into bounded <=80L blocks."""
    src = "\n".join(f"@non_differentiable f_{k}(::Any)" for k in range(100)) + "\n"
    evs = extract_skeleton(src, "nondiff.jl")
    _assert_disjoint_invariants(evs, 100)
    assert len(evs) == 2, evs
    assert all(e.end_line - e.start_line + 1 <= 80 for e in evs)
    assert sum(e.end_line - e.start_line + 1 for e in evs) == 100


def test_tier212_extractors() -> None:
    """Tier-212 (#1042-#1046 -> 1,046 Universal Languages, Prism v25.9)."""
    # 1. VHDL Instantiation Templates (.vhi, #1042)
    vh = "COMPONENT alu\n  PORT(a : IN std_logic);\nEND COMPONENT;\nInst_alu: alu PORT MAP(a => sig);\n"
    vevs = extract_skeleton(vh, "alu.vhi")
    _assert_disjoint_invariants(vevs, len(vh.splitlines()))
    assert len(vevs) >= 2, vevs

    # 2. Pfam Seed Alignments (.pfam, #1043)
    pf = "# STOCKHOLM 1.0\n#=GF ID Piwi\n#=GF AC PF02171\nSEQ1 ACDEF\n//\n"
    pevs = extract_skeleton(pf, "fam.pfam")
    _assert_disjoint_invariants(pevs, len(pf.splitlines()))
    assert len(pevs) >= 4, pevs

    # 3. GOLD / JFlex Grammars (.gold/.jf, #1044)
    gd = "Ident = {Letter}+\n<Expr> ::= <Expr> '+' Ident | Ident\n"
    gevs = extract_skeleton(gd, "expr.gold")
    _assert_disjoint_invariants(gevs, len(gd.splitlines()))
    assert len(gevs) >= 2, gevs

    # 4. GNU COBOL / Itk (.cobol, #1045)
    cb = "IDENTIFICATION DIVISION.\nPROGRAM-ID. PAY.\nPROCEDURE DIVISION.\n  STOP RUN.\n"
    cevs = extract_skeleton(cb, "pay.cobol")
    _assert_disjoint_invariants(cevs, len(cb.splitlines()))
    assert len(cevs) >= 2, cevs

    # 5. AAFigure / MetaPost / Changelog (.changelog, #1046)
    cl = "2026-01-01 v1.2.0\n  * Fixed bug\n2025-12-01 v1.1.0\n  * Added feature\n"
    levs = extract_skeleton(cl, "NEWS.changelog")
    _assert_disjoint_invariants(levs, len(cl.splitlines()))
    assert len(levs) >= 2, levs


def test_swift_leading_comma_and_bracket_extension() -> None:
    """Wave 218 double heal: Swift leading-comma conformance list & `extension [T]` shorthand."""
    src = (
        "class PrefsVC: NSWindowController\n"
        "    , NSTableViewDataSource, NSTableViewDelegate {\n"
        "    func reload() {}\n"
        "}\n"
        "extension [String] {\n"
        "    func trimmed() -> [String] { self }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "Prefs.swift")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = {e.event_id.split("::", 1)[1] for e in evs}
    assert "PrefsVC.reload" in ids and "[String].trimmed" in ids, ids


def test_tier213_extractors() -> None:
    """Tier-213 (#1047-#1051 -> 1,051 Universal Languages, Prism v26.0)."""
    # 1. Citation CFF / BibTeX (.cff, #1047)
    cf = "cff-version: 1.2.0\ntitle: Prism\nauthors:\n  - family-names: Grady\n"
    cevs = extract_skeleton(cf, "CITATION.cff")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert len(cevs) >= 3, cevs

    # 2. OpenAPI / Swagger / OSV (.openapi, #1048)
    oa = "openapi: 3.1.0\npaths:\n  /v1/health:\n    get:\n      summary: ok\n"
    oevs = extract_skeleton(oa, "api.openapi")
    _assert_disjoint_invariants(oevs, len(oa.splitlines()))
    assert len(oevs) >= 3, oevs

    # 3. Xyce / KiCad / PADS (.xyce, #1049)
    xy = ".SUBCKT inv in out\nM1 out in 0 0 NMOS\n.ENDS\n.TRAN 1n 100n\n"
    xevs = extract_skeleton(xy, "amp.xyce")
    _assert_disjoint_invariants(xevs, len(xy.splitlines()))
    assert len(xevs) >= 2, xevs

    # 4. Trelby / Highland / Shogi SFEN (.highland, #1050)
    hl = "# ACT I\nINT. LAB - NIGHT\nScreens glow.\nEXT. STREET - DAWN\nRain falls.\n"
    hevs = extract_skeleton(hl, "film.highland")
    _assert_disjoint_invariants(hevs, len(hl.splitlines()))
    assert len(hevs) >= 3, hevs

    # 5. LaTeX Aux / Index (.aux, #1051)
    ax = "\\newlabel{sec:intro}{{1}{1}}\n\\bibcite{knuth84}{1}\n"
    aevs = extract_skeleton(ax, "paper.aux")
    _assert_disjoint_invariants(aevs, len(ax.splitlines()))
    assert len(aevs) >= 2, aevs


def test_tier214_extractors() -> None:
    """Tier-214 (#1052-#1056 -> 1,056 Universal Languages, Prism v26.1)."""
    # 1. JAXB Binding / Alt Java (.xjc, #1052)
    xj = '<jxb:bindings version="3.0">\n  <jxb:globalBindings/>\n</jxb:bindings>\n'
    xevs = extract_skeleton(xj, "bind.xjc")
    _assert_disjoint_invariants(xevs, len(xj.splitlines()))
    assert len(xevs) >= 2, xevs

    # 2. OpenMP / OpenACC / Kokkos / RAJA (.omp, #1053)
    om = "#pragma omp parallel for\nvoid gemm(float *a) {\n  a[0] = 1.0f;\n}\n"
    oevs = extract_skeleton(om, "gemm.omp")
    _assert_disjoint_invariants(oevs, len(om.splitlines()))
    assert len(oevs) >= 2, oevs

    # 3. Taichi / Triton Accelerator Kernel (.triton, #1054)
    tt = "@triton.jit\ndef add_kernel(x, y):\n  return x + y\n"
    tevs = extract_skeleton(tt, "add.triton")
    _assert_disjoint_invariants(tevs, len(tt.splitlines()))
    assert len(tevs) >= 2, tevs

    # 4. Kea DHCP / Notmuch Config (.notmuch, #1055)
    nm = "[database]\npath=/mail\n[user]\nname=Demo\n"
    nevs = extract_skeleton(nm, "mail.notmuch")
    _assert_disjoint_invariants(nevs, len(nm.splitlines()))
    assert len(nevs) >= 2, nevs

    # 5. StyleX / Play / RATS Econometrics (.rats, #1056)
    rt = "calendar(q) 1990:1\nprocedure run_var\n  linreg y\nend\n"
    revs = extract_skeleton(rt, "var.rats")
    _assert_disjoint_invariants(revs, len(rt.splitlines()))
    assert len(revs) >= 3, revs


def test_ts_method_object_literal_heal() -> None:
    """Wave 220 real-OSS heal (neoread_ts): large `export const api = { ... }` unpacks method props."""
    body_lines = ["export const api = {"]
    for idx in range(1, 21):
        body_lines.extend([
            f"  fetchItem{idx}: async (id: string): Promise<string> => {{",
            f"    const url = `/api/items/${{id}}/{idx}`;",
            f"    return url;",
            "  },",
        ])
    body_lines.append("};")
    src = "\n".join(body_lines) + "\n"
    evs = extract_skeleton(src, "api.ts")
    _assert_disjoint_invariants(evs, len(body_lines))
    assert evs[0].kind == "class" and evs[0].event_id.endswith("::api"), evs[:3]
    fn_ids = [e.event_id.split("::")[-1] for e in evs if e.kind in ("func", "async_func")]
    assert len(fn_ids) == 20 and "api.fetchItem1" in fn_ids and "api.fetchItem20" in fn_ids, fn_ids
    max_span = max(e.end_line - e.start_line + 1 for e in evs)
    assert max_span <= 10, max_span


def test_tier215_extractors() -> None:
    """Tier-215 (#1057-#1061 -> 1,061 Universal Languages, Prism v26.2)."""
    # 1. Unix Manpages Sec 4/6/9 (.9, #1057)
    mn = ".Dd Jan 1, 2026\n.Dt KMUTEX 9\n.Sh NAME\n.Nm kmutex\n.Sh SYNOPSIS\n.Fn mutex_enter mtx\n"
    mevs = extract_skeleton(mn, "kmutex.9")
    _assert_disjoint_invariants(mevs, len(mn.splitlines()))
    assert len(mevs) >= 4, mevs

    # 2. RakuDoc / Pod6 / Doxy / YARD (.pod6, #1058)
    pd = "=begin pod\n=head1 SYNOPSIS\nuse Foo;\n=head1 DESCRIPTION\nDetails.\n=end pod\n"
    pevs = extract_skeleton(pd, "guide.pod6")
    _assert_disjoint_invariants(pevs, len(pd.splitlines()))
    assert len(pevs) >= 3, pevs

    # 3. FlameGraph / objdump / readelf / Perf (.objdump, #1059)
    od = "Disassembly of section .text:\n0000000000001000 <main>:\n  1000: ret\n"
    oevs = extract_skeleton(od, "kern.objdump")
    _assert_disjoint_invariants(oevs, len(od.splitlines()))
    assert len(oevs) >= 2, oevs

    # 4. HTML Help Project/TOC/Index (.hhp, #1060)
    hh = "[OPTIONS]\nTitle=App\n[FILES]\nindex.html\n"
    hevs = extract_skeleton(hh, "help.hhp")
    _assert_disjoint_invariants(hevs, len(hh.splitlines()))
    assert len(hevs) >= 2, hevs

    # 5. I18n / L10n / BIO / PSV (.i18n, #1061)
    i1 = "[common]\nhello = Hello\n[errors]\nnot_found = Missing\n"
    ievs = extract_skeleton(i1, "en.i18n")
    _assert_disjoint_invariants(ievs, len(i1.splitlines()))
    assert len(ievs) >= 2, ievs


def test_tier216_extractors() -> None:
    """Tier-216 (#1062-#1066 -> 1,066 Universal Languages, Prism v26.3)."""
    # 1. Desktop Theme / Cursor Config (.theme, #1062)
    th = "[Icon Theme]\nName=Adwaita\n[48x48/apps]\nSize=48\n"
    tevs = extract_skeleton(th, "index.theme")
    _assert_disjoint_invariants(tevs, len(th.splitlines()))
    assert len(tevs) >= 2, tevs

    # 2. wxWidgets / Altium / OrCAD / Allegro EDA (.wx, #1063)
    wx = '<object class="wxFrame" name="MainFrame">\n  <title>App</title>\n</object>\n'
    wevs = extract_skeleton(wx, "ui.wx")
    _assert_disjoint_invariants(wevs, len(wx.splitlines()))
    assert len(wevs) >= 1, wevs

    # 3. OAI-PMH / MARC / TeX Acronym (.marc, #1064)
    mc = "=LDR  00500nam  2200157Ia 4500\n=245  10$aCompiler Design\n"
    mevs = extract_skeleton(mc, "cat.marc")
    _assert_disjoint_invariants(mevs, len(mc.splitlines()))
    assert len(mevs) >= 2, mevs

    # 4. Fixed-Width / Interactive Fiction (.adv, #1065)
    ad = "ROOM Entrance\n  desc: Dark cave.\nITEM Lantern\n  desc: Brass lamp.\n"
    aevs = extract_skeleton(ad, "cave.adv")
    _assert_disjoint_invariants(aevs, len(ad.splitlines()))
    assert len(aevs) >= 2, aevs

    # 5. Prolog Alt / GNU At / Simulink (.at, #1066)
    at = "AT_SETUP([lexer basics])\nAT_CHECK([run_lex], [0])\nAT_CLEANUP\nAT_SETUP([parser basics])\nAT_CLEANUP\n"
    atevs = extract_skeleton(at, "suite.at")
    _assert_disjoint_invariants(atevs, len(at.splitlines()))
    assert len(atevs) >= 2, atevs


def test_haskell_haddock_blank_and_inlinable_pragma_heal() -> None:
    """Wave 222 real-OSS heal (parsec_hs): attach blank-separated `-- |` Haddock & merge across `{-# INLINABLE #-}`."""
    src = (
        "module Demo where\n\n"
        "-- | Parses any character in @cs@.\n"
        "--\n"
        "-- > vowel = oneOf \"aeiou\"\n\n"
        "oneOf :: [Char] -> Char\n"
        "{-# INLINABLE oneOf #-}\n"
        "oneOf cs = head cs\n"
    )
    evs = extract_skeleton(src, "Demo.hs")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    fn_evs = [e for e in evs if e.kind == "func"]
    assert len(fn_evs) == 1, fn_evs
    assert fn_evs[0].event_id.endswith("::oneOf")
    assert fn_evs[0].start_line == 3 and fn_evs[0].end_line == 9, fn_evs[0]


def test_tier217_extractors() -> None:
    """Tier-217 (#1067-#1071 -> 1,071 Universal Languages, Prism v26.4)."""
    # 1. Noir ZK / Reach / EVM LLL (.noir, #1067)
    nr = "struct Proof { x: Field }\nfn main(x: Field) {\n  assert(x != 0);\n}\n"
    nevs = extract_skeleton(nr, "zk.noir")
    _assert_disjoint_invariants(nevs, len(nr.splitlines()))
    assert len(nevs) >= 2, nevs

    # 2. Probabilistic Programming (.webppl, #1068)
    wp = "var model = function() {\n  var p = beta(1, 1);\n  return flip(p);\n};\n"
    wevs = extract_skeleton(wp, "coin.webppl")
    _assert_disjoint_invariants(wevs, len(wp.splitlines()))
    assert len(wevs) >= 1, wevs

    # 3. CafeOBJ / Mozart (.cafeobj, #1069)
    co = "mod! NAT {\n  op 0 : -> Nat\n  eq s(0) = 1 .\n}\n"
    cevs = extract_skeleton(co, "nat.cafeobj")
    _assert_disjoint_invariants(cevs, len(co.splitlines()))
    assert len(cevs) >= 3, cevs

    # 4. Linux Kernel Module Symvers / AMPL NL (.symvers, #1070)
    sv = "0x12345678\tprintk\tvmlinux\tEXPORT_SYMBOL\n0x87654321\tkmalloc\tvmlinux\tEXPORT_SYMBOL\n"
    sevs = extract_skeleton(sv, "Module.symvers")
    _assert_disjoint_invariants(sevs, len(sv.splitlines()))
    assert len(sevs) >= 2, sevs

    # 5. Full-Name Alt Source (.pascal, #1071)
    ps = "program Sort;\nprocedure QuickSort(n: Integer);\nbegin\nend;\n"
    pevs = extract_skeleton(ps, "sort.pascal")
    _assert_disjoint_invariants(pevs, len(ps.splitlines()))
    assert len(pevs) >= 2, pevs


def test_cpp20_export_module_class_heal() -> None:
    """Wave 223 real-OSS heal (peredvizhnikov_engine_cpp): C++20 `export template<...> class` descends into methods."""
    src = (
        "export module demo;\n"
        "export namespace pe {\n"
        "export\n"
        "template <typename T>\n"
        "class TracedAtomic {\n"
        "public:\n"
        "  T load() const { return val_; }\n"
        "  void store(T v) { val_ = v; }\n"
        "private:\n"
        "  T val_;\n"
        "};\n"
        "}\n"
    )
    evs = extract_skeleton(src, "atomic_trace.cpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id.split("::")[-1] for e in evs]
    assert "pe.TracedAtomic" in ids, ids
    assert "pe.TracedAtomic.load" in ids and "pe.TracedAtomic.store" in ids, ids
    assert not any(e.kind == "const" and e.event_id.endswith("TracedAtomic") for e in evs), evs


def test_tier218_extractors() -> None:
    """Tier-218 (#1072-#1076 -> 1,076 Universal Languages, Prism v26.5)."""
    # 1. Econometrics & SEM (.mplus, #1072)
    mp = "TITLE: CFA;\nDATA: FILE = d.dat;\nMODEL:\n  f1 BY y1-y3;\n"
    mevs = extract_skeleton(mp, "cfa.mplus")
    _assert_disjoint_invariants(mevs, len(mp.splitlines()))
    assert len(mevs) >= 3, mevs

    # 2. Unix ed / Coarray Fortran / Boron (.ed, #1073)
    ed = "1,3s/foo/bar/g\nw\nq\n"
    eevs = extract_skeleton(ed, "patch.ed")
    _assert_disjoint_invariants(eevs, len(ed.splitlines()))
    assert len(eevs) >= 1, eevs

    # 3. Babashka / TVM / PyMC / Turing (.babashka, #1074)
    bb = "(ns demo.cli)\n(defn run [args]\n  (println args))\n"
    bevs = extract_skeleton(bb, "cli.babashka")
    _assert_disjoint_invariants(bevs, len(bb.splitlines()))
    assert len(bevs) >= 2, bevs

    # 4. Dataflow / Functional Array (.id, #1075)
    id_src = "def dot a b =\n  a + b;\nfunction norm x =\n  x * x;\n"
    ievs = extract_skeleton(id_src, "vec.id")
    _assert_disjoint_invariants(ievs, len(id_src.splitlines()))
    assert len(ievs) >= 2, ievs

    # 5. ACPI AML / Verilog-VV / EFT (.aml, #1076)
    am = 'DefinitionBlock ("dsdt.aml", "DSDT", 2, "OEM", "ID", 1) {\n  Method (_INI, 0) { Return (0) }\n}\n'
    aevs = extract_skeleton(am, "dsdt.aml")
    _assert_disjoint_invariants(aevs, len(am.splitlines()))
    assert len(aevs) >= 2, aevs


def test_tier219_extractors() -> None:
    """Tier-219 (#1077-#1081 -> 1,081 Universal Languages, Prism v26.6)."""
    # 1. Alternative Unix Shells (.elvish, #1077)
    sh = "fn greet {|name|\n  echo $name\n}\nfn main {\n  greet hi\n}\n"
    sevs = extract_skeleton(sh, "init.elvish")
    _assert_disjoint_invariants(sevs, len(sh.splitlines()))
    assert len(sevs) >= 2, sevs

    # 2. Meson WrapDB / LaTeXmk (.wrap, #1078)
    wr = "[wrap-file]\ndirectory = zlib-1.3\n[provide]\nzlib = zlib_dep\n"
    wevs = extract_skeleton(wr, "zlib.wrap")
    _assert_disjoint_invariants(wevs, len(wr.splitlines()))
    assert len(wevs) >= 2, wevs

    # 3. CoCoA-5 / Giac CAS (.cocoa5, #1079)
    ca = "Package $demo\nDefine Groebner(I)\n  Return GBasis(I);\nEndDefine;\n"
    cevs = extract_skeleton(ca, "ideal.cocoa5")
    _assert_disjoint_invariants(cevs, len(ca.splitlines()))
    assert len(cevs) >= 2, cevs

    # 4. Veusz / Gnuplot Alt (.vsz, #1080)
    vz = "Add('page', name='page1')\nTo('page1')\nAdd('graph', name='g1')\n"
    vevs = extract_skeleton(vz, "fig1.vsz")
    _assert_disjoint_invariants(vevs, len(vz.splitlines()))
    assert len(vevs) >= 3, vevs

    # 5. Wannier90 / VASP Electronic (.wannier, #1081)
    wn = "num_wann = 4\nbegin projections\n  Si:sp3\nend projections\n"
    wnevs = extract_skeleton(wn, "si.wannier")
    _assert_disjoint_invariants(wnevs, len(wn.splitlines()))
    assert len(wnevs) >= 2, wnevs


def test_ts_wrapper_factory_method_object_heal() -> None:
    """Wave 225 real-OSS heal (openclaw_office_ts): `create<S>()(immer((set) => ({ ... })))` unpacks actions."""
    body_lines = [
        "export const useOfficeStore = create<OfficeStore>()(",
        "  immer((set) => ({",
        "    agents: new Map(),",
    ]
    for idx in range(1, 21):
        body_lines.extend([
            f"    action{idx}: (id: string) => {{",
            f"      set((s) => {{ s.agents.set(id, {idx}); }});",
            "    },",
            "",
        ])
    body_lines.extend(["  }))", ");"])
    src = "\n".join(body_lines) + "\n"
    evs = extract_skeleton(src, "office-store.ts")
    _assert_disjoint_invariants(evs, len(body_lines))
    assert evs[0].kind == "class" and evs[0].event_id.endswith("::useOfficeStore"), evs[:3]
    fn_ids = [e.event_id.split("::")[-1] for e in evs if e.kind in ("func", "async_func")]
    assert len(fn_ids) == 20 and "useOfficeStore.action1" in fn_ids and "useOfficeStore.action20" in fn_ids, fn_ids


def test_tier220_extractors() -> None:
    """Tier-220 (#1082-#1086 -> 1,086 Universal Languages, Prism v26.7)."""
    # 1. PCB IDF Mechanical & HyperLynx SI (.emn/.hyp, #1082)
    emn = ".HEADER\nBOARD_FILE 3.0\n.BOARD_OUTLINE\n0 0 10\n.PLACEMENT\nU1 1 2 0 TOP\n"
    eevs = extract_skeleton(emn, "board.emn")
    _assert_disjoint_invariants(eevs, len(emn.splitlines()))
    assert len(eevs) >= 3, eevs

    # 2. x86/AMD64 Arch Assembly & Test Vectors (.amd64/.vec, #1083)
    asm = ".globl _start\n_start:\n  mov %rax, %rbx\n  ret\n"
    aevs = extract_skeleton(asm, "entry.amd64")
    _assert_disjoint_invariants(aevs, len(asm.splitlines()))
    assert len(aevs) >= 2, aevs

    # 3. Libtool Object Metadata & Autoinstall (.lo/.autoinstall, #1084)
    lo = "# mod.lo - libtool object\npic_object='.libs/mod.o'\nnon_pic_object='mod.o'\n"
    levs = extract_skeleton(lo, "mod.lo")
    _assert_disjoint_invariants(levs, len(lo.splitlines()))
    assert len(levs) >= 2, levs

    # 4. Quantum Chemistry NBO & VASP Density (.nbo/.elfcar, #1085)
    nbo = "$GENNBO NATOMS=3 $END\n$COORD\nO 0.0 0.0 0.0\n$END\n"
    nevs = extract_skeleton(nbo, "h2o.nbo")
    _assert_disjoint_invariants(nevs, len(nbo.splitlines()))
    assert len(nevs) >= 2, nevs

    # 5. Formatter & Linter RC Specs (.rustfmt/.ruff, #1086)
    rc = "[lint]\nselect = [\"E\", \"F\"]\nline-length = 100\n"
    revs = extract_skeleton(rc, "project.ruff")
    _assert_disjoint_invariants(revs, len(rc.splitlines()))
    assert len(revs) >= 2, revs


def test_cpp_ctor_preproc_init_list_heal() -> None:
    """Wave 226 real-OSS heal (sws_cpp/sws_wnd.cpp): `#ifdef`/`#else`/`#endif` inside ctor member initializer list."""
    src = (
        "SWS_ListView::SWS_ListView(int a)\n"
        ": m_a(a),\n"
        "#ifndef _WIN32\n"
        "  m_unix(0)\n"
        "#else\n"
        "  m_win1(0), m_win2(false)\n"
        "#endif\n"
        "{\n"
        "  init();\n"
        "}\n"
        "\n"
        "void SWS_ListView::Update() {\n"
        "  redraw();\n"
        "}\n"
    )
    evs = extract_skeleton(src, "sws_wnd.cpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id.split("::")[-1]: e for e in evs}
    assert "SWS_ListView.SWS_ListView" in by_id and by_id["SWS_ListView.SWS_ListView"].kind == "func", evs
    assert "SWS_ListView.Update" in by_id and by_id["SWS_ListView.Update"].kind == "func", evs


def test_zig_quoted_ident_fn_heal() -> None:
    """Wave 226 real-OSS heal (ziggy_zig/src/cli/lsp.zig): Zig `@\"...\"` quoted-identifier functions & methods."""
    src = (
        'pub fn @"textDocument/didOpen"(\n'
        "    self: *Handler,\n"
        ") !void {\n"
        "    _ = self;\n"
        "}\n"
        "\n"
        'pub const @"lsp-server" = struct {\n'
        '    pub fn @"textDocument/completion"(self: *@This()) error{OOM}!void {\n'
        "        _ = self;\n"
        "    }\n"
        "};\n"
    )
    evs = extract_skeleton(src, "src/cli/lsp.zig")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = {e.event_id.split("::")[-1]: e.kind for e in evs}
    assert ids.get("textDocument_didOpen") == "func", ids
    assert ids.get("lsp_server") == "class", ids
    assert ids.get("lsp_server.textDocument_completion") == "method", ids


def test_tier221_extractors() -> None:
    """Tier-221 (#1087-#1091 -> 1,091 Universal Languages, Prism v26.8)."""
    # 1. Zephyr ASDL (.asdl, #1087)
    asdl = "module Python\n{\n  mod = Module(stmt* body)\n  stmt = Return(expr? value)\n}\n"
    aevs = extract_skeleton(asdl, "Python.asdl")
    _assert_disjoint_invariants(aevs, len(asdl.splitlines()))
    assert len(aevs) >= 3, aevs

    # 2. AutoHotkey v2 / KiXtart (.ah2/.kix, #1088)
    ah2 = "class App {\n  Run() {\n    return 1\n  }\n}\nMain() {\n  return 0\n}\n"
    hevs = extract_skeleton(ah2, "app.ah2")
    _assert_disjoint_invariants(hevs, len(ah2.splitlines()))
    assert len(hevs) >= 3, hevs

    # 3. Specialized Unix Manpages (.3ssl/.3pm, #1089)
    man = ".TH SSL_NEW 3SSL\n.SH NAME\nSSL_new\n.SH SYNOPSIS\nSSL *SSL_new(void);\n"
    mevs = extract_skeleton(man, "SSL_new.3ssl")
    _assert_disjoint_invariants(mevs, len(man.splitlines()))
    assert len(mevs) >= 3, mevs

    # 4. Quantum Chemistry Basis/ORCA/GROMOS96 (.hess/.basis, #1090)
    hess = "$orca_hessian_file\n$hessian\n9\n$vibrational_frequencies\n9\n"
    qevs = extract_skeleton(hess, "h2o.hess")
    _assert_disjoint_invariants(qevs, len(hess.splitlines()))
    assert len(qevs) >= 3, qevs

    # 5. GSEA Gene-Set & Phylogenetics (.gmt/.gct, #1091)
    gmt = "HALLMARK_HYPOXIA\thttp://x\tLDHA\tVEGFA\nHALLMARK_MYC\thttp://y\tMYC\n"
    gevs = extract_skeleton(gmt, "hallmark.gmt")
    _assert_disjoint_invariants(gevs, len(gmt.splitlines()))
    assert len(gevs) >= 2, gevs


def test_scala_ctor_fluent_stmt_heal() -> None:
    """Wave 227 real-OSS heal (codepropertygraph_scala): braceless multi-line primary-ctor fluent DSL statements."""
    src = (
        "object Dominators {\n"
        "  class Schema(builder: SchemaBuilder) {\n"
        "    val dominate = builder.addEdgeType(\"DOMINATE\")\n"
        "    method\n"
        "      .addOutEdge(edge = dominate, inNode = callNode)\n"
        "      .addOutEdge(edge = dominate, inNode = identifier)\n"
        "      .addOutEdge(edge = dominate, inNode = literal)\n"
        "      .addOutEdge(edge = dominate, inNode = block)\n"
        "  }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "Dominators.scala")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = {e.event_id.split("::")[-1]: e.kind for e in evs}
    assert "Dominators.Schema.dominate" in ids, ids
    assert any(k.startswith("Dominators.Schema.init_L") and v == "block" for k, v in ids.items()), ids


def test_tier222_extractors() -> None:
    """Tier-222 (#1092-#1096 -> 1,096 Universal Languages, Prism v26.9)."""
    # 1. PowerShell CliXML / AIP (.clixml/.aip, #1092)
    cx = '<Objs Version="1.1.0.1">\n  <Obj RefId="0"><S>ok</S></Obj>\n</Objs>\n'
    cevs = extract_skeleton(cx, "out.clixml")
    _assert_disjoint_invariants(cevs, len(cx.splitlines()))
    assert len(cevs) >= 2, cevs

    # 2. Dreamweaver Template/Library & Entity Developer (.dwt/.lbi/.edml, #1093)
    dwt = '<!-- TemplateBeginEditable name="head" -->\n<title>x</title>\n<!-- TemplateBeginEditable name="body" -->\n'
    devs = extract_skeleton(dwt, "page.dwt")
    _assert_disjoint_invariants(devs, len(dwt.splitlines()))
    assert len(devs) >= 2, devs

    # 3. LaTeX Glossaries/Backref & Libtool Installed (.glg/.brf/.lai, #1094)
    brf = "\\backcite {knuth84}{{1}{1}{section.1}}\n\\backcite {lamport94}{{2}{2}{section.2}}\n"
    bevs = extract_skeleton(brf, "paper.brf")
    _assert_disjoint_invariants(bevs, len(brf.splitlines()))
    assert len(bevs) >= 2, bevs

    # 4. Chemical Canonical SMILES & InChIKey (.can/.inchikey, #1095)
    can = "CCO ethanol\nc1ccccc1 benzene\n"
    mevs = extract_skeleton(can, "mols.can")
    _assert_disjoint_invariants(mevs, len(can.splitlines()))
    assert len(mevs) >= 2, mevs

    # 5. ASP.NET HTTP Handlers & Sea-Bird CNV (.axd/.legend/.cnv, #1096)
    cnv = "* Sea-Bird SBE 9 Data File:\n* NAME = cast01\n*END*\n1.0 2.0\n"
    oevs = extract_skeleton(cnv, "cast.cnv")
    _assert_disjoint_invariants(oevs, len(cnv.splitlines()))
    assert len(oevs) >= 2, oevs


def test_julia_triple_quote_const_and_atdoc_heal() -> None:
    """Wave 228 real-OSS heal (staticcompiler_jl + quantecon_jl): `const X = \"\"\"...\"\"\"` & `@doc doc\"\"\"...\"\"\"`."""
    src = (
        'const LLVM_IR = raw"""\n'
        "define i32 @foo() {\n"
        "  ret i32 0\n"
        "}\n"
        '"""\n'
        "\n"
        '@doc doc"""\n'
        "    solve(x)\n"
        "Solve the robust LQ problem.\n"
        '"""\n'
        "function solve(x)\n"
        "    return x + 1\n"
        "end\n"
    )
    evs = extract_skeleton(src, "robustlq.jl")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    by_id = {e.event_id.split("::")[-1]: e for e in evs}
    assert by_id["LLVM_IR"].start_line == 1 and by_id["LLVM_IR"].end_line == 5, evs
    assert by_id["solve"].start_line == 7 and by_id["solve"].end_line == 13, evs
    assert not any("@doc_L" in k for k in by_id), by_id


def test_tier223_extractors() -> None:
    """Tier-223 (#1097-#1101 -> 1,101 Universal Languages, Prism v27.0!)."""
    # 1. Sanitizer Suppression & Valgrind Memcheck (.tsan/.asan, #1097)
    san = "race:my_cache_lookup\ndeadlock:legacy_lock\n"
    sevs = extract_skeleton(san, "app.tsan")
    _assert_disjoint_invariants(sevs, len(san.splitlines()))
    assert len(sevs) >= 2, sevs

    # 2. SysV & illumos Manpage Sections (.1m/.3c/.7d, #1098)
    man = ".TH ZPOOL 1M\n.SH NAME\nzpool\n.SH DESCRIPTION\nManages pools.\n"
    mevs = extract_skeleton(man, "zpool.1m")
    _assert_disjoint_invariants(mevs, len(man.splitlines()))
    assert len(mevs) >= 3, mevs

    # 3. Debian Packaging Aux & RC Filter Specs (.hgrc/.dirs, #1099)
    rc = "[ui]\nusername = dev\n[extensions]\nrebase =\n"
    revs = extract_skeleton(rc, "pkg.hgrc")
    _assert_disjoint_invariants(revs, len(rc.splitlines()))
    assert len(revs) >= 3, revs

    # 4. Miranda, Hope, INTERCAL & Unlambda (.ick/.hope, #1100)
    ick = "PLEASE DO ,1 <- #13\nDO (1000) NEXT\n"
    ievs = extract_skeleton(ick, "hello.ick")
    _assert_disjoint_invariants(ievs, len(ick.splitlines()))
    assert len(ievs) >= 2, ievs

    # 5. Xindy, FireHOL IPSet, Bootloader & GtkSourceView Lang (.lang/.xdy, #1101)
    gl = '<language id="rust" name="Rust">\n  <context id="comment"/>\n</language>\n'
    gevs = extract_skeleton(gl, "rust.lang")
    _assert_disjoint_invariants(gevs, len(gl.splitlines()))
    assert len(gevs) >= 2, gevs


def test_laravel_blade_php_double_suffix_heal() -> None:
    """Wave 229 real-OSS heal (spatie_be_php): `.blade.php` dispatches to Blade extractor instead of PHP."""
    src = (
        "@extends('layouts.app')\n"
        "<x-page title=\"Packages\">\n"
        "  @php\n"
        "    $items = [1, 2, 3];\n"
        "  @endphp\n"
        "  @foreach ($items as $item)\n"
        "    <x-oss-link-card :item=\"$item\" />\n"
        "  @endforeach\n"
        "</x-page>\n"
    )
    evs = extract_skeleton(src, "resources/views/packages.blade.php")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id.split("::")[-1] for e in evs]
    assert any("blade:extends" in x for x in ids) and any("blade:x-page" in x for x in ids), ids


def test_tier224_extractors() -> None:
    """Tier-224 (#1102-#1106 -> 1,106 Universal Languages, Prism v27.1)."""
    # 1. FLTK Fluid GUI & FORM CAS (.fl/.form/.sp2, #1102)
    fl = "Function {make_window()} {open}\n  Fl_Window main_win {open}\n  }\n}\n"
    fevs = extract_skeleton(fl, "ui.fl")
    _assert_disjoint_invariants(fevs, len(fl.splitlines()))
    assert len(fevs) >= 2, fevs

    # 2. Linux TC, BGP/OSPF & Cloud-Init (.tc/.bgp/.ospf, #1103)
    bgp = "router bgp 65001\n  neighbor 10.0.0.1 remote-as 65002\n"
    bevs = extract_skeleton(bgp, "core.bgp")
    _assert_disjoint_invariants(bevs, len(bgp.splitlines()))
    assert len(bevs) >= 2, bevs

    # 3. Clangd, Ghidra, IDAPython & WMI (.clangd/.wmi, #1104)
    cd = "CompileFlags:\n  Add: [-Wall]\nDiagnostics:\n  UnusedIncludes: Strict\n"
    cevs = extract_skeleton(cd, "proj.clangd")
    _assert_disjoint_invariants(cevs, len(cd.splitlines()))
    assert len(cevs) >= 2, cevs

    # 4. Resource Menu, Header & Parslet (.rh/.mnu/.parslet, #1105)
    rh = "#define ID_OPEN 101\n#define ID_SAVE 102\n"
    revs = extract_skeleton(rh, "app.rh")
    _assert_disjoint_invariants(revs, len(rh.splitlines()))
    assert len(revs) >= 2, revs
    # Strided tail anchors past cap 45 prevent degenerate multi-part splitting on large .rh headers
    big_rh = "\n".join(f"#define VK_ITEM_{k} 0x{k:02X}" for k in range(1, 350)) + "\n"
    brevs = extract_skeleton(big_rh, "winuser.rh")
    _assert_disjoint_invariants(brevs, len(big_rh.splitlines()))
    assert all("part" not in e.event_id for e in brevs), [e.event_id for e in brevs if "part" in e.event_id]
    assert max(e.end_line - e.start_line + 1 for e in brevs) <= 130

    # 5. Python Packaging & Env Specs (.pip/.conda/.uv, #1106)
    pip = "numpy==1.26.4\nscipy>=1.13.0\n"
    pevs = extract_skeleton(pip, "reqs.pip")
    _assert_disjoint_invariants(pevs, len(pip.splitlines()))
    assert len(pevs) >= 2, pevs


def test_tier225_extractors() -> None:
    """Tier-225 (#1107-#1111 -> 1,111 Universal Languages, Prism v27.2)."""
    # 1. Rofi/Dunst/Picom & WM Configs (.rasi/.dunstrc, #1107)
    rasi = "* {\n  bg: #1e1e2e;\n}\nwindow {\n  width: 50%;\n}\n"
    revs = extract_skeleton(rasi, "theme.rasi")
    _assert_disjoint_invariants(revs, len(rasi.splitlines()))
    assert len(revs) >= 2, revs

    # 2. Harwell-Boeing Sparse Matrix & Medit Mesh (.medit/.hb, #1108)
    med = "MeshVersionFormatted 2\nDimension 3\nVertices\n8\nEnd\n"
    mevs = extract_skeleton(med, "cube.medit")
    _assert_disjoint_invariants(mevs, len(med.splitlines()))
    assert len(mevs) >= 3, mevs

    # 3. Color Grading LUT & SXML/Bencode (.lut/.sxml, #1109)
    lut = 'TITLE "Kodak"\nLUT_3D_SIZE 17\n0.0 0.0 0.0\n'
    levs = extract_skeleton(lut, "film.lut")
    _assert_disjoint_invariants(levs, len(lut.splitlines()))
    assert len(levs) >= 2, levs

    # 4. Tinker XYZ / HyperChem HIN / QChem Out (.hin/.txyz, #1110)
    hin = "forcefield amber\nmol 1\natom 1 - O ** - 0.0\nendmol 1\n"
    hevs = extract_skeleton(hin, "water.hin")
    _assert_disjoint_invariants(hevs, len(hin.splitlines()))
    assert len(hevs) >= 3, hevs

    # 5. Web Archive CDXJ/SURT & Unix Mail/IRC/Rsyncd (.rsyncd/.cdxj, #1111)
    rs = "[backup]\npath = /srv/backup\n[mirror]\npath = /srv/mirror\n"
    cevs = extract_skeleton(rs, "rsync.rsyncd")
    _assert_disjoint_invariants(cevs, len(rs.splitlines()))
    assert len(cevs) >= 2, cevs


def test_cpp_trailing_attr_macro_and_ts_multiline_ns_assign() -> None:
    """Core Heals #16 & #17: C++ post-param attr macros with args & TS multi-line ns property arrows."""
    cpp = (
        "namespace detail {\n"
        "static void ICCComputeMD5(const int* data, int sum[16])\n"
        '    JPEGLI_NO_SANITIZE("unsigned-integer-overflow") {\n'
        "  sum[0] = data[0];\n"
        "}\n"
        "static void NextHelper(int x)\n"
        "    ABSL_EXCLUSIVE_LOCKS_REQUIRED(mu_) const {\n"
        "  (void)x;\n"
        "}\n"
        "}  // namespace detail\n"
    )
    cevs = extract_skeleton(cpp, "cms_internal.h")
    _assert_disjoint_invariants(cevs, len(cpp.splitlines()))
    funcs = {e.event_id.split("::", 1)[1]: e for e in cevs if e.kind == "func"}
    assert "detail.ICCComputeMD5" in funcs, funcs
    assert "detail.NextHelper" in funcs, funcs
    assert funcs["detail.ICCComputeMD5"].end_line == 5

    ts = (
        "export function assert(ctx: string) {\n"
        "  return ctx;\n"
        "}\n"
        "assert.arrayLength =\n"
        "  (array: any[], min: number, max = min) =>\n"
        "  (context: string) => {\n"
        "    if (array.length < min || array.length > max) {\n"
        "      throw new Error(context);\n"
        "    }\n"
        "  };\n"
        "assert.asyncCheck =\n"
        "  async (val: string) => {\n"
        "    return val.length;\n"
        "  };\n"
    )
    tevs = extract_skeleton(ts, "assert.ts")
    _assert_disjoint_invariants(tevs, len(ts.splitlines()))
    by_name = {e.event_id.split("::", 1)[1]: e for e in tevs}
    assert "assert.arrayLength" in by_name and by_name["assert.arrayLength"].kind == "func", by_name
    assert "assert.asyncCheck" in by_name and by_name["assert.asyncCheck"].kind == "async_func", by_name
    assert by_name["assert.arrayLength"].start_line == 4 and by_name["assert.arrayLength"].end_line == 10


def test_tier226_extractors() -> None:
    """Tier-226 (#1112-#1116 -> 1,116 Universal Languages, Prism v27.3)."""
    # 1. Bazel/Puppet/Initramfs (.build/.workspace/.puppet, #1112)
    bzl = 'cc_library(\n    name = "core",\n)\ncc_test(\n    name = "core_test",\n)\n'
    bevs = extract_skeleton(bzl, "core.build")
    _assert_disjoint_invariants(bevs, len(bzl.splitlines()))
    assert len(bevs) >= 2, bevs

    # 2. Unix Services/Protocols & Desktop (.services/.abook, #1113)
    svc = "http 80/tcp\nhttps 443/tcp\nssh 22/tcp\n"
    sevs = extract_skeleton(svc, "net.services")
    _assert_disjoint_invariants(sevs, len(svc.splitlines()))
    assert len(sevs) >= 2, sevs

    # 3. Bibliography ISI/CIW & VCal (.isi/.vcal/.htgroups, #1114)
    isi = "PT J\nAU Smith, J.\nTI Fast Prism\nER\nPT J\nAU Doe, A.\nER\n"
    ievs = extract_skeleton(isi, "refs.isi")
    _assert_disjoint_invariants(ievs, len(isi.splitlines()))
    assert len(ievs) >= 2, ievs

    # 4. Hardware ISCAS/AIG/TekHex & RINEX (.iscas/.aig/.rinex3, #1115)
    isc = "INPUT(a)\nINPUT(b)\nOUTPUT(z)\nz = AND(a, b)\n"
    aevs = extract_skeleton(isc, "and2.iscas")
    _assert_disjoint_invariants(aevs, len(isc.splitlines()))
    assert len(aevs) >= 3, aevs
    aig = "aag 3 2 0 1 1\n2\n4\n6\n6 2 4\n"
    aig_evs = extract_skeleton(aig, "and2.aig")
    _assert_disjoint_invariants(aig_evs, len(aig.splitlines()))
    assert len(aig_evs) >= 1, aig_evs

    # 5. FontForge PE & Grammar/Esoteric (.pe/.earley, #1116)
    pe = 'Open($1)\nGenerate("out.ttf")\nClose()\n'
    pevs = extract_skeleton(pe, "build.pe")
    _assert_disjoint_invariants(pevs, len(pe.splitlines()))
    assert len(pevs) >= 2, pevs


def test_php_guarded_define_config_core_heal() -> None:
    """Core Heal #18: PHP guarded `defined('X') or define('X', ...)` config constants."""
    php = (
        "<?php\n"
        "// Site name\n"
        "defined('SITE_NAME') or define('SITE_NAME', 'Gazelle');\n"
        "defined('SITE_HOST') || define('SITE_HOST', 'localhost');\n"
        "!defined('PG_DSN') && define(\n"
        "    'PG_DSN',\n"
        "    'pgsql:host=localhost'\n"
        ");\n"
    )
    evs = extract_skeleton(php, "config.php")
    _assert_disjoint_invariants(evs, len(php.splitlines()))
    names = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert "SITE_NAME" in names and names["SITE_NAME"].start_line == 2 and names["SITE_NAME"].end_line == 3, names
    assert "SITE_HOST" in names and names["SITE_HOST"].start_line == 4 and names["SITE_HOST"].end_line == 4, names
    assert "PG_DSN" in names and names["PG_DSN"].start_line == 5 and names["PG_DSN"].end_line == 8, names


def test_tier227_extractors() -> None:
    """Tier-227 (#1117-#1121 -> 1,121 Universal Languages, Prism v27.4)."""
    # 1. Knuth WEB/CWEB (.w/.web/.cweb, #1117)
    cweb = "@* Introduction.\n@<Global vars@>=\nint x = 0;\n@c\nint main() { return x; }\n"
    wevs = extract_skeleton(cweb, "prog.w")
    _assert_disjoint_invariants(wevs, len(cweb.splitlines()))
    assert len(wevs) >= 2, wevs

    # 2. Cubical/HoTT (.redtt/.cooltt/.arend, #1118)
    ctt = "def id (A : type) (x : A) : A = x\ndata bool = | tt | ff\n"
    cevs = extract_skeleton(ctt, "core.redtt")
    _assert_disjoint_invariants(cevs, len(ctt.splitlines()))
    assert len(cevs) >= 2, cevs

    # 3. Kbuild/Pkg-Plist/Quilt (.kbuild/.distinfo/.series, #1119)
    kb = "obj-y += core.o\nccflags-y := -Wall\n"
    kevs = extract_skeleton(kb, "drv.kbuild")
    _assert_disjoint_invariants(kevs, len(kb.splitlines()))
    assert len(kevs) >= 2, kevs

    # 4. AMBER/NAMD MD (.parm7/.mdout, #1120)
    prm = "%VERSION VERSION_STAMP = V0001\n%FLAG TITLE\n%FLAG POINTERS\n10 2\n"
    aevs = extract_skeleton(prm, "mol.parm7")
    _assert_disjoint_invariants(aevs, len(prm.splitlines()))
    assert len(aevs) >= 2, aevs

    # 5. Crystallography/XRD/SHELX (.shelx/.pcr, #1121)
    shx = "TITL quartz\nCELL 0.71073 4.91 4.91 5.40 90 90 120\nSFAC Si O\nEND\n"
    xevs = extract_skeleton(shx, "quartz.shelx")
    _assert_disjoint_invariants(xevs, len(shx.splitlines()))
    assert len(xevs) >= 2, xevs


def test_csharp14_extension_blocks_core_heal() -> None:
    """Core Heal #19: C# 14 `extension(...)` blocks and nested extension methods/properties."""
    cs = (
        "static class GeometryUtil\n"
        "{\n"
        "    extension(double n)\n"
        "    {\n"
        "        public double ToRadians() => n * (3.14 / 180.0);\n"
        "    }\n"
        "    extension(ref Transform t)\n"
        "    {\n"
        "        public Vector3d GetColumn3d(int col)\n"
        "        {\n"
        "            return new(t[0, col], t[1, col], t[2, col]);\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    evs = extract_skeleton(cs, "GeometryUtil.cs")
    _assert_disjoint_invariants(evs, len(cs.splitlines()))
    by_name = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert "GeometryUtil.extension_double.ToRadians" in by_name, by_name
    assert "GeometryUtil.extension_Transform.GetColumn3d" in by_name, by_name
    assert by_name["GeometryUtil.extension_Transform.GetColumn3d"].kind == "method"


def test_tier228_extractors() -> None:
    """Tier-228 (#1122-#1126 -> 1,126 Universal Languages, Prism v27.5)."""
    # 1. ASIC STA & Magic VLSI Tech (.tech/.aocv, #1122)
    tech = "tech\n  format 32\n  sky130A\nend\nplanes\n  well\nend\n"
    tevs = extract_skeleton(tech, "sky130.tech")
    _assert_disjoint_invariants(tevs, len(tech.splitlines()))
    assert len(tevs) >= 2, tevs

    # 2. Seismology IRIS RESP/PZ (.resp/.pz, #1123)
    resp = "B050F03     Station:     ANMO\nB052F04     Channel:     BHZ\nB053F03     Transfer:    A\n"
    revs = extract_skeleton(resp, "ANMO.resp")
    _assert_disjoint_invariants(revs, len(resp.splitlines()))
    assert len(revs) >= 2, revs

    # 3. HSPICE Measurement Tables (.mt0/.lis, #1124)
    mt0 = "$DATA1 SOURCE='HSPICE'\n.TITLE sar_adc\n delay_rise power_avg alter#\n 1.2e-9 3.4e-4 1\n"
    mevs = extract_skeleton(mt0, "adc.mt0")
    _assert_disjoint_invariants(mevs, len(mt0.splitlines()))
    assert len(mevs) >= 2, mevs

    # 4. DokuWiki/Trac/Weave (.doku/.trac, #1125)
    dk = "====== Main Title ======\nIntro text.\n===== Section Two =====\nBody.\n"
    devs = extract_skeleton(dk, "guide.doku")
    _assert_disjoint_invariants(devs, len(dk.splitlines()))
    assert len(devs) >= 2, devs

    # 5. JMeter JTL/F4M/ABIDiff (.jtl/.abidiff, #1126)
    jtl = '<testResults version="1.2">\n<httpSample t="12" lb="Login"/>\n<httpSample t="8" lb="Checkout"/>\n</testResults>\n'
    jevs = extract_skeleton(jtl, "load.jtl")
    _assert_disjoint_invariants(jevs, len(jtl.splitlines()))
    assert len(jevs) >= 2, jevs


def test_ts_multiline_generic_return_arrow_core_heal() -> None:
    """Core Heal #20: TS arrow consts with multi-line generic return type closing at column-0 `> =>`."""
    ts = (
        'import { Effect } from "effect";\n'
        "const maybePrompt = (\n"
        "  ok: boolean,\n"
        "): Effect.Effect<\n"
        "  { readonly cancelled: boolean },\n"
        "  never,\n"
        '  import("./Vscode").Vscode\n'
        "> =>\n"
        "  Effect.gen(function* () {\n"
        "    return { cancelled: !ok } as const;\n"
        "  });\n"
    )
    evs = extract_skeleton(ts, "handlers.ts")
    _assert_disjoint_invariants(evs, len(ts.splitlines()))
    by_name = {e.event_id.split("::", 1)[1]: e for e in evs}
    assert "maybePrompt" in by_name, by_name
    assert by_name["maybePrompt"].kind == "func"
    assert by_name["maybePrompt"].start_line == 2 and by_name["maybePrompt"].end_line == 11


def test_tier229_extractors() -> None:
    """Tier-229 (#1127-#1131 -> 1,131 Universal Languages, Prism v27.6)."""
    # 1. Yocto Wic & Groff Macro (.wks/.tmac, #1127)
    wks = "part /boot --fstype=vfat\npart / --fstype=ext4\nbootloader --ptable gpt\n"
    wevs = extract_skeleton(wks, "sd.wks")
    _assert_disjoint_invariants(wevs, len(wks.splitlines()))
    assert len(wevs) >= 2, wevs

    # 2. Octo CHIP-8 & Retro ASM (.8o/.8080, #1128)
    octo = ":const W 64\n:macro clr R { R := 0 }\n: main\n  v0 := 1\n"
    oevs = extract_skeleton(octo, "game.8o")
    _assert_disjoint_invariants(oevs, len(octo.splitlines()))
    assert len(oevs) >= 2, oevs

    # 3. Bio FOFN & Pileup (.fofn/.pileup, #1129)
    fofn = "/data/a.bam\n/data/b.bam\n/data/c.fastq.gz\n"
    fevs = extract_skeleton(fofn, "reads.fofn")
    _assert_disjoint_invariants(fevs, len(fofn.splitlines()))
    assert len(fevs) >= 2, fevs

    # 4. LuaMetaTeX/Glyph/Music (.lmt/.agl, #1130)
    lmt = "local function a(x)\n  return x\nend\nfunction b(y)\n  return y\nend\n"
    levs = extract_skeleton(lmt, "font.lmt")
    _assert_disjoint_invariants(levs, len(lmt.splitlines()))
    assert len(levs) >= 2, levs

    # 5. Emacs Data / Readline / Ghostty (.ghostty/.eld, #1131)
    gh = "font-family = JetBrains Mono\ntheme = catppuccin\nkeybind = ctrl+c=copy\n"
    gevs = extract_skeleton(gh, "config.ghostty")
    _assert_disjoint_invariants(gevs, len(gh.splitlines()))
    assert len(gevs) >= 2, gevs


def test_tier230_extractors() -> None:
    """Tier-230 (#1132-#1136 -> 1,136 Universal Languages, Prism v27.7)."""
    # 1. Zope DTML & Thymeleaf (.dtml/.thyme, #1132)
    dtml = "<dtml-var header>\n<dtml-in items>\n  <dtml-var id>\n</dtml-in>\n"
    devs = extract_skeleton(dtml, "main.dtml")
    _assert_disjoint_invariants(devs, len(dtml.splitlines()))
    assert len(devs) >= 2, devs

    # 2. PRISM/Storm & CafeOBJ (.cafe/.lab, #1133)
    cafe = "mod! NAT {\n  op 0 : -> Nat\n  eq 0 = 0 .\n}\n"
    cevs = extract_skeleton(cafe, "nat.cafe")
    _assert_disjoint_invariants(cevs, len(cafe.splitlines()))
    assert len(cevs) >= 2, cevs

    # 3. CFX CCL & Nastran F06 (.ccl/.f06, #1134)
    ccl = "FLOW: Pump\n  DOMAIN: Fluid\n    BOUNDARY: Inlet\n  END\n"
    fevs = extract_skeleton(ccl, "pump.ccl")
    _assert_disjoint_invariants(fevs, len(ccl.splitlines()))
    assert len(fevs) >= 2, fevs

    # 4. Compiler IR Text (.lir/.sir/.vir, #1135)
    ir = "func @add(a, b) {\nentry:\n  ret a\n}\nfunc @sub(a, b) {\n  ret b\n}\n"
    ievs = extract_skeleton(ir, "opt.lir")
    _assert_disjoint_invariants(ievs, len(ir.splitlines()))
    assert len(ievs) >= 2, ievs

    # 5. Altera AHDL & Netplan/Bake (.ahdl/.bake, #1136)
    bk = 'group "default" {\n  targets = ["app"]\n}\ntarget "app" {\n  dockerfile = "Dockerfile"\n}\n'
    bevs = extract_skeleton(bk, "docker.bake")
    _assert_disjoint_invariants(bevs, len(bk.splitlines()))
    assert len(bevs) >= 2, bevs


def test_tier231_extractors() -> None:
    """Tier-231 (#1137-#1141 -> 1,141 Universal Languages, Prism v27.8)."""
    # 1. Debian Init/Substvars/Logcheck (.init/.substvars, #1137)
    init = "### BEGIN INIT INFO\n# Provides: demo\n### END INIT INFO\nstart() {\n  echo ok\n}\n"
    ievs = extract_skeleton(init, "svc.init")
    _assert_disjoint_invariants(ievs, len(init.splitlines()))
    assert len(ievs) >= 2, ievs

    # 2. Coverage & Test Reports (.cover/.junit, #1138)
    cov = "mode: set\npkg/a.go:10.1,12.2 1 1\npkg/b.go:20.1,25.2 2 0\n"
    cevs = extract_skeleton(cov, "profile.cover")
    _assert_disjoint_invariants(cevs, len(cov.splitlines()))
    assert len(cevs) >= 2, cevs

    # 3. SQLFluff & ASDF (.sqlfluff/.asdf, #1139)
    sf = "[sqlfluff]\ndialect = postgres\n[sqlfluff:rules]\nmax_line_length = 120\n"
    sevs = extract_skeleton(sf, "proj.sqlfluff")
    _assert_disjoint_invariants(sevs, len(sf.splitlines()))
    assert len(sevs) >= 2, sevs

    # 4. Component Pascal / Modula-2 / CLU (.cp/.mod2, #1140)
    cp = "MODULE Math;\nIMPORT Log;\nPROCEDURE Add(a, b: INTEGER): INTEGER;\nBEGIN RETURN a + b END Add;\nEND Math.\n"
    pevs = extract_skeleton(cp, "Math.cp")
    _assert_disjoint_invariants(pevs, len(cp.splitlines()))
    assert len(pevs) >= 2, pevs

    # 5. IBM S/370 HLASM & ISPF (.s370/.pan, #1141)
    pan = ")ATTR DEFAULT(%+_)\n)BODY\n%=== MENU ===\n)INIT\n  &ZCMD = ''\n)END\n"
    mevs = extract_skeleton(pan, "main.pan")
    _assert_disjoint_invariants(mevs, len(pan.splitlines()))
    assert len(mevs) >= 2, mevs


def test_tier232_extractors() -> None:
    """Tier-232 (#1142-#1146 -> 1,146 Universal Languages, Prism v27.9)."""
    # 1. Terminal Mux & Shell Config (.foot/.zellij/.screen, #1142)
    foot = "[main]\nfont=monospace:size=11\n[colors]\nbackground=1e1e2e\n"
    fevs = extract_skeleton(foot, "term.foot")
    _assert_disjoint_invariants(fevs, len(foot.splitlines()))
    assert len(fevs) >= 2, fevs

    # 2. NBO Archive & PySCF (.47/.pyscf, #1143)
    nbo = "$GENNBO NATOMS=3 NBAS=7 $END\n$COORD\nO 8 0.0 0.0 0.0\n$END\n$BASIS\n 1 2 3\n$END\n"
    nevs = extract_skeleton(nbo, "h2o.47")
    _assert_disjoint_invariants(nevs, len(nbo.splitlines()))
    assert len(nevs) >= 2, nevs

    # 3. Code-Golf & Esoteric Array/Logic (.rockstar/.vyxal, #1144)
    rock = "Midnight takes your heart and your soul\nWhile your heart is as high as your soul\nModulus takes x and y\nGive back x\n"
    revs = extract_skeleton(rock, "fizz.rockstar")
    _assert_disjoint_invariants(revs, len(rock.splitlines()))
    assert len(revs) >= 2, revs

    # 4. CI/CD & Frontend Tooling (.jenkins/.tekton/.eslint, #1145)
    jk = "pipeline {\n  agent any\n  stages {\n    stage('Build') {\n      steps { sh 'make' }\n    }\n    stage('Test') {\n      steps { sh 'pytest' }\n    }\n  }\n}\n"
    jevs = extract_skeleton(jk, "build.jenkins")
    _assert_disjoint_invariants(jevs, len(jk.splitlines()))
    assert len(jevs) >= 2, jevs

    # 5. NZB XML, SyncTeX & Mail/Security Policy (.nzb/.security, #1146)
    nzb = '<nzb xmlns="http://www.newzbin.com/DTD/2003/nzb">\n  <file subject="demo.part01">\n    <segments><segment>abc</segment></segments>\n  </file>\n</nzb>\n'
    zevs = extract_skeleton(nzb, "arch.nzb")
    _assert_disjoint_invariants(zevs, len(nzb.splitlines()))
    assert len(zevs) >= 2, zevs


def test_csharp_top_level_control_stmt_not_func() -> None:
    """Core Heal #21: C# top-level `if (cond) app.Foo();` must not masquerade as a func."""
    src = (
        "using Microsoft.AspNetCore.Builder;\n"
        "var builder = WebApplication.CreateSlimBuilder(args);\n"
        "var app = builder.Build();\n"
        "if (Directory.Exists(app.Environment.WebRootPath))\n"
        "    app.UseStaticFiles();\n"
        "app.MapGet(\"/\", () => \"ok\");\n"
        "await app.RunAsync();\n"
    )
    evs = extract_skeleton(src, "Program.cs")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    kinds = [(e.event_id.split("::", 1)[1], e.kind) for e in evs]
    assert not any(k == "func" for _, k in kinds), kinds
    assert any(name == "top_level" and k == "block" for name, k in kinds), kinds


def test_tier233_extractors() -> None:
    """Tier-233 (#1147-#1151 -> 1,151 Universal Languages, Prism v28.0)."""
    # 1. Rhythm-Game Chart & Stepfile Specs (.tja/.dwi/.pms, #1147)
    tja = "TITLE:Sample Track\nBPM:180\nCOURSE:Oni\n#START\n10201020,\n#END\n"
    tevs = extract_skeleton(tja, "song.tja")
    _assert_disjoint_invariants(tevs, len(tja.splitlines()))
    assert len(tevs) >= 2, tevs

    # 2. HomeBank, Peppol & BAI Financial Specs (.xhb/.peppol/.bai, #1148)
    xhb = '<homebank v="1.4">\n  <account key="1" name="Checking"/>\n  <cat key="1" name="Food"/>\n</homebank>\n'
    xevs = extract_skeleton(xhb, "budget.xhb")
    _assert_disjoint_invariants(xevs, len(xhb.splitlines()))
    assert len(xevs) >= 2, xevs

    # 3. Linux Blacklist, AutoFS & Boot Specs (.blacklist/.autofs/.boot, #1149)
    bl = "blacklist nouveau\noptions nouveau modeset=0\ninstall firewire-core /bin/true\n"
    bevs = extract_skeleton(bl, "gpu.blacklist")
    _assert_disjoint_invariants(bevs, len(bl.splitlines()))
    assert len(bevs) >= 2, bevs

    # 4. DNS Zone & Routing Daemon Configs (.dns/.bind9/.pdns, #1150)
    dns = "$TTL 3600\n@ IN SOA ns1.example.com. admin.example.com. (1 3600 600 86400 300)\nwww IN A 93.184.216.34\n"
    devs = extract_skeleton(dns, "example.dns")
    _assert_disjoint_invariants(devs, len(dns.splitlines()))
    assert len(devs) >= 2, devs

    # 5. SOAP Envelope & Physics Input Specs (.soap/.qespresso/.phonopy, #1151)
    soap = "<soap:Envelope>\n  <soap:Header/>\n  <soap:Body>\n    <GetPriceRequest/>\n  </soap:Body>\n</soap:Envelope>\n"
    sevs = extract_skeleton(soap, "req.soap")
    _assert_disjoint_invariants(sevs, len(soap.splitlines()))
    assert len(sevs) >= 2, sevs


def test_tier234_extractors() -> None:
    """Tier-234 (#1152-#1156 -> 1,156 Universal Languages, Prism v28.1)."""
    # 1. Line-Delimited JSON & Structured Logs (.ldjson/.log, #1152)
    ldj = '{"event":"boot","ts":1}\n{"event":"ready","ts":2}\n'
    levs = extract_skeleton(ldj, "events.ldjson")
    _assert_disjoint_invariants(levs, len(ldj.splitlines()))
    assert len(levs) >= 2, levs

    # 2. EDA ERC & SPICE3 Netlists (.erc/.spice3, #1153)
    sp = ".SUBCKT opamp in+ in- out\n.MODEL nmos NMOS\n.TRAN 1n 10u\n.ENDS\n"
    eevs = extract_skeleton(sp, "amp.spice3")
    _assert_disjoint_invariants(eevs, len(sp.splitlines()))
    assert len(eevs) >= 2, eevs

    # 3. JS/TS Bundler & Linter Configs (.webpack/.babel/.vite, #1154)
    wp = 'module.exports = {\n  entry: "./src/index.ts",\n  plugins: []\n}\n'
    wevs = extract_skeleton(wp, "app.webpack")
    _assert_disjoint_invariants(wevs, len(wp.splitlines()))
    assert len(wevs) >= 2, wevs

    # 4. Molecular & Electronic-Structure Decks (.octopus/.gromacs/.gaussian, #1155)
    oct_src = "CalculationMode = gs\n%Coordinates\n 'H' | 0 | 0 | 0\n%\nRadius = 5.0\n"
    oevs = extract_skeleton(oct_src, "inp.octopus")
    _assert_disjoint_invariants(oevs, len(oct_src.splitlines()))
    assert len(oevs) >= 2, oevs

    # 5. L-System, Packrat & FamiTracker Specs (.packrat/.famitracker, #1156)
    pk = "Expr <- Term ('+' Term)*\nTerm <- [0-9]+\n"
    pevs = extract_skeleton(pk, "expr.packrat")
    _assert_disjoint_invariants(pevs, len(pk.splitlines()))
    assert len(pevs) >= 2, pevs


def test_cpp20_template_braced_default_initializer() -> None:
    """Core Heal #22: C++20 `template<..., Cfg cfg = {}> requires ... class Camera` must parse class & methods."""
    src = (
        "namespace omath {\n"
        "template<class Mat, class Trait, Axes axes = {}, class Num = float>\n"
        "requires CameraConcept<Trait, Mat>\n"
        "class Camera final {\n"
        "public:\n"
        "    constexpr Camera() noexcept {}\n"
        "    constexpr float aspect() const noexcept { return 1.0f; }\n"
        "    void set_fov(float f) noexcept { m_fov = f; }\n"
        "private:\n"
        "    float m_fov = 90.0f;\n"
        "};\n"
        "}\n"
    )
    evs = extract_skeleton(src, "camera.hpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    names = [(e.event_id.split("::", 1)[1], e.kind) for e in evs]
    assert ("omath.Camera", "class") in names, names
    assert ("omath.Camera.aspect", "method") in names, names
    assert ("omath.Camera.set_fov", "method") in names, names


def test_tier235_extractors() -> None:
    """Tier-235 (#1157-#1161 -> 1,161 Universal Languages, Prism v28.2)."""
    # 1. KDE Konsole/Kate Config & Keytabs (.colorscheme/.keytab, #1157)
    kc = "[Background]\nColor=30,30,46\n[Foreground]\nColor=205,214,244\n"
    kevs = extract_skeleton(kc, "dark.colorscheme")
    _assert_disjoint_invariants(kevs, len(kc.splitlines()))
    assert len(kevs) >= 2, kevs

    # 2. .NET App/Web Config & Windows WPR (.config/.wprp, #1158)
    ac = '<configuration>\n  <appSettings>\n    <add key="env" value="prod"/>\n  </appSettings>\n  <runtime/>\n</configuration>\n'
    aevs = extract_skeleton(ac, "App.config")
    _assert_disjoint_invariants(aevs, len(ac.splitlines()))
    assert len(aevs) >= 2, aevs

    # 3. Sublime SBNF Grammar & B4 (.sbnf/.b4, #1159)
    sb = "NAME = 'Demo'\nmain : ident | number ;\nident : '[a-z]+' ;\n"
    sevs = extract_skeleton(sb, "lang.sbnf")
    _assert_disjoint_invariants(sevs, len(sb.splitlines()))
    assert len(sevs) >= 2, sevs

    # 4. Cito Transpiler & CoreImage Kernel (.ci, #1160)
    ci = "public class Math {\n  public static int Add(int a, int b) { return a + b; }\n  public static int Sub(int a, int b) { return a - b; }\n}\n"
    cevs = extract_skeleton(ci, "Math.ci")
    _assert_disjoint_invariants(cevs, len(ci.splitlines()))
    assert len(cevs) >= 2, cevs

    # 5. Modern Linter & TerraformIgnore Specs (.terraformignore/.codespellrc, #1161)
    ti = ".git/\n*.tfstate\nbuild/\n"
    tevs = extract_skeleton(ti, ".terraformignore")
    _assert_disjoint_invariants(tevs, len(ti.splitlines()))
    assert len(tevs) >= 2, tevs


def test_tier236_extractors() -> None:
    """Tier-236 (#1162-#1166 -> 1,166 Universal Languages, Prism v28.3)."""
    # 1. Formal Proof Assistant Project & Elpi (.elpi/.agda-lib, #1162)
    elpi = "pred append i:list A, i:list A, o:list A.\nappend [] L L.\nappend [X|XS] L [X|R] :- append XS L R.\n"
    eevs = extract_skeleton(elpi, "synth.elpi")
    _assert_disjoint_invariants(eevs, len(elpi.splitlines()))
    assert len(eevs) >= 2, eevs

    # 2. FP REPL & Formatter Configs (.ghci/.ocamlformat, #1163)
    fmt = "version = 0.26.1\nprofile = default\nmargin = 100\n"
    fevs = extract_skeleton(fmt, ".ocamlformat")
    _assert_disjoint_invariants(fevs, len(fmt.splitlines()))
    assert len(fevs) >= 2, fevs

    # 3. Prolog & Relational Logic Dialects (.swipl/.bprolog, #1164)
    pl = ":- module(graph, [path/2]).\nedge(a, b).\npath(X, Y) :- edge(X, Y).\n"
    pevs = extract_skeleton(pl, "graph.swipl")
    _assert_disjoint_invariants(pevs, len(pl.splitlines()))
    assert len(pevs) >= 2, pevs

    # 4. Ignore, Lint & Dev-Shell Policies (.trivyignore/.golangci, #1165)
    tr = "# accepted risk\nCVE-2024-12345\nGHSA-abcd-efgh-ijkl\n"
    tevs = extract_skeleton(tr, ".trivyignore")
    _assert_disjoint_invariants(tevs, len(tr.splitlines()))
    assert len(tevs) >= 2, tevs

    # 5. Nek5000 / CFD / DFT Input Decks (.usr/.par, #1166)
    nek = "[GENERAL]\nstopAt = endTime\nendTime = 1.0\n[PRESSURE]\nresidualTol = 1e-6\n"
    nevs = extract_skeleton(nek, "eddy.par")
    _assert_disjoint_invariants(nevs, len(nek.splitlines()))
    assert len(nevs) >= 2, nevs


def test_tier237_extractors() -> None:
    """Tier-237 (#1167-#1171 -> 1,171 Universal Languages, Prism v28.4)."""
    # 1. Graph & Semantic DB Query Languages (.surrealql/.tql, #1167)
    sql = "DEFINE NAMESPACE app;\nDEFINE TABLE user SCHEMAFULL;\nDEFINE FIELD email ON user TYPE string;\n"
    sevs = extract_skeleton(sql, "schema.surrealql")
    _assert_disjoint_invariants(sevs, len(sql.splitlines()))
    assert len(sevs) >= 2, sevs

    # 2. Privacy Proxy & Edge Server Configs (.torrc/.privoxy, #1168)
    tor = "Nickname FastRelay\nORPort 9001\nExitPolicy reject *:*\n"
    tevs = extract_skeleton(tor, "relay.torrc")
    _assert_disjoint_invariants(tevs, len(tor.splitlines()))
    assert len(tevs) >= 2, tevs

    # 3. CI Merge-Queue & Static-Quality Policies (.mergify/.bors, #1169)
    mg = "pull_request_rules:\n  - name: auto-merge\n    conditions: []\nqueue_rules:\n  - name: default\n"
    mevs = extract_skeleton(mg, "ci.mergify")
    _assert_disjoint_invariants(mevs, len(mg.splitlines()))
    assert len(mevs) >= 2, mevs

    # 4. Astronomy, Photometry & Scientific Plotting (.galfit/.pyxplot, #1170)
    gf = "A) img.fits\nB) out.fits\n0) sersic\n1) 50.0 50.0\n"
    gevs = extract_skeleton(gf, "disk.galfit")
    _assert_disjoint_invariants(gevs, len(gf.splitlines()))
    assert len(gevs) >= 2, gevs

    # 5. Tiling WM Keybinds & Protobuf/FAST Wire Specs (.sxhkdrc/.protobuf, #1171)
    pb = 'syntax = "proto3";\nmessage Req { string id = 1; }\nservice Api {\n  rpc Ping(Req) returns (Req);\n}\n'
    pevs = extract_skeleton(pb, "rpc.protobuf")
    _assert_disjoint_invariants(pevs, len(pb.splitlines()))
    assert len(pevs) >= 2, pevs


def test_tier238_extractors() -> None:
    """Tier-238 (#1172-#1176 -> 1,176 Universal Languages, Prism v28.5)."""
    # 1. Zephyr RTOS & ARM Scatter Linker (.scatter/.zephyr, #1172)
    sc = "LR_IROM1 0x08000000 0x00100000 {\n  ER_IROM1 0x08000000 0x00100000 {\n    *.o (RESET)\n  }\n}\n"
    sevs = extract_skeleton(sc, "link.scatter")
    _assert_disjoint_invariants(sevs, len(sc.splitlines()))
    assert len(sevs) >= 2, sevs

    # 2. Shell Login & Editor RC (.emacs/.bash_profile, #1173)
    em = "(require 'package)\n(use-package eglot :ensure t)\n(defun my-hook () (message \"hi\"))\n"
    eevs = extract_skeleton(em, ".emacs")
    _assert_disjoint_invariants(eevs, len(em.splitlines()))
    assert len(eevs) >= 2, eevs

    # 3. HPC Modulefile & Packaging (.modulefile/.pixi, #1174)
    mf = '#%Module1.0\nproc ModulesHelp { } { puts stderr "gcc" }\nprepend-path PATH /opt/gcc/bin\nsetenv CC gcc\n'
    mevs = extract_skeleton(mf, "gcc.modulefile")
    _assert_disjoint_invariants(mevs, len(mf.splitlines()))
    assert len(mevs) >= 2, mevs

    # 4. Please Build & Pure (.plz/.pure, #1175)
    pu = "using math;\nfib 0 = 0;\nfib 1 = 1;\nfact n = n;\n"
    uevs = extract_skeleton(pu, "fib.pure")
    _assert_disjoint_invariants(uevs, len(pu.splitlines()))
    assert len(uevs) >= 2, uevs

    # 5. Pegasus PDL, Muse & Scroll (.pdl/.muse, #1176)
    pdl = "namespace com.example\nrecord User {\n  id: long\n}\nenum Role { ADMIN, USER }\n"
    pevs = extract_skeleton(pdl, "user.pdl")
    _assert_disjoint_invariants(pevs, len(pdl.splitlines()))
    assert len(pevs) >= 2, pevs


def test_tier239_extractors() -> None:
    """Tier-239 (#1177-#1181 -> 1,181 Universal Languages, Prism v28.6)."""
    # 1. SLAM Pose-Graph Optimization (.g2o/.toro, #1177)
    g2o = "VERTEX_SE3:QUAT 0 0 0 0 0 0 0 1\nVERTEX_SE3:QUAT 1 1 0 0 0 0 0 1\nEDGE_SE3:QUAT 0 1 1 0 0 0 0 0 1\n"
    gevs = extract_skeleton(g2o, "sphere.g2o")
    _assert_disjoint_invariants(gevs, len(g2o.splitlines()))
    assert len(gevs) >= 2, gevs

    # 2. Kaldi ASR, Thrax FST & Darknet/YOLO (.thrax/.scp/.names, #1178)
    th = "import 'byte.far' as bytelib;\nfunc Strip[x] { return x; }\nexport MAIN = Strip['a'];\n"
    tevs = extract_skeleton(th, "num.thrax")
    _assert_disjoint_invariants(tevs, len(th.splitlines()))
    assert len(tevs) >= 2, tevs

    # 3. Infra Audit, Policy & OpenWRT/OpenOCD (.openocd/.aide/.goss, #1179)
    ocd = "source [find interface/stlink.cfg]\ntransport select hla_swd\nproc flash_fw { bin } {\n  program $bin verify\n}\n"
    oevs = extract_skeleton(ocd, "stm32.openocd")
    _assert_disjoint_invariants(oevs, len(ocd.splitlines()))
    assert len(oevs) >= 2, oevs

    # 4. Compiler Lowering IR, Lambda & ESSL (.cranelift/.essl, #1180)
    cl = "function %add(i32, i32) -> i32 {\nblock0(v0: i32, v1: i32):\n  v2 = iadd v0, v1\n  return v2\n}\n"
    cevs = extract_skeleton(cl, "add.cranelift")
    _assert_disjoint_invariants(cevs, len(cl.splitlines()))
    assert len(cevs) >= 2, cevs

    # 5. ZenScript, Xbase, Fantom, QEF & TMB (.zen/.xbase/.qef, #1181)
    zn = "import crafttweaker.item.IItemStack;\nval stick = <minecraft:stick>;\nfunction register() {}\n"
    zevs = extract_skeleton(zn, "craft.zen")
    _assert_disjoint_invariants(zevs, len(zn.splitlines()))
    assert len(zevs) >= 2, zevs


def test_tier240_extractors() -> None:
    # 1. Pedagogical & Classic ISA Assemblies (.ys/.lc3/.mmix, #1182)
    y86 = ".pos 0\nmain:\n  irmovq $10, %rax\nsum:\n  ret\n"
    yevs = extract_skeleton(y86, "sum.ys")
    _assert_disjoint_invariants(yevs, len(y86.splitlines()))
    assert len(yevs) >= 2, yevs

    # 2. Funge-98, SUBLEQ & MUMPS/INT Routines (.int/.funge/.sq, #1183)
    mumps = 'MAIN ; entry\n WRITE "HI",!\n QUIT\nHELPER(X)\n QUIT X+1\n'
    mevs = extract_skeleton(mumps, "util.int")
    _assert_disjoint_invariants(mevs, len(mumps.splitlines()))
    assert len(mevs) >= 2, mevs

    # 3. C-CDA Clinical XML, MISMO, EAST-ADL & Eclipse MXSD (.ccda/.mxsd, #1184)
    ccda = '<ClinicalDocument>\n  <component>\n    <section code="11450-4" displayName="Problems"/>\n  </component>\n</ClinicalDocument>\n'
    cevs = extract_skeleton(ccda, "patient.ccda")
    _assert_disjoint_invariants(cevs, len(ccda.splitlines()))
    assert len(cevs) >= 2, cevs

    # 4. DAGMan, Torque, Buck2 & Python Task-Runner Specs (.dagman/.buck2, #1185)
    dag = "JOB A prep.sub\nJOB B run.sub\nPARENT A CHILD B\n"
    devs = extract_skeleton(dag, "pipe.dagman")
    _assert_disjoint_invariants(devs, len(dag.splitlines()))
    assert len(devs) >= 2, devs

    # 5. Cartographic YSLD, PROJ.4 & MapInfo Interchange Specs (.ysld/.proj4, #1186)
    ysld = "title: Roads\nfeature-styles:\n- name: highway\n  rules:\n  - name: primary\n"
    sevs = extract_skeleton(ysld, "roads.ysld")
    _assert_disjoint_invariants(sevs, len(ysld.splitlines()))
    assert len(sevs) >= 2, sevs


def test_ts_bdd_cucumber_step_definitions_heal23() -> None:
    src = (
        "import { Given, When, Then } from './fixtures';\n\n"
        "Given('a profile {string}', async ({ world }, title: string) => {\n"
        "  world.profiles.push(title);\n"
        "});\n\n"
        "When('I switch to profile {string}', async ({ world }, title: string) => {\n"
        "  await world.switchTo(title);\n"
        "});\n\n"
        "Then('the header matches {string}', async ({ world }, val: string) => {\n"
        "  expect(world.header).toBe(val);\n"
        "});\n"
    )
    evs = extract_skeleton(src, "e2e/steps/steps.ts")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any("Given_a_profile_string" in i for i in ids), ids
    assert any("When_I_switch_to_profile_string" in i for i in ids), ids
    assert any("Then_the_header_matches_string" in i for i in ids), ids
    assert len(evs) == 4, evs


def test_tier241_extractors() -> None:
    # 1. Bioinformatics Phred Quality, FASTA-FSA & NCBI Sequin (.fsa/.qual, #1187)
    fsa = ">seq1 sample A\nACGTACGT\n>seq2 sample B\nTTAACCGG\n"
    fevs = extract_skeleton(fsa, "reads.fsa")
    _assert_disjoint_invariants(fevs, len(fsa.splitlines()))
    assert len(fevs) >= 2, fevs

    # 2. Software Supply-Chain Sigstore, DSSE, SWID & Minisig (.sigstore/.minisig, #1188)
    sig = '{\n  "mediaType": "application/vnd.dev.sigstore.bundle+json;version=0.2",\n  "verificationMaterial": {},\n  "messageSignature": {}\n}\n'
    sevs = extract_skeleton(sig, "release.sigstore")
    _assert_disjoint_invariants(sevs, len(sig.splitlines()))
    assert len(sevs) >= 2, sevs

    # 3. systemd Repart/Sysupdate/OOMD & POSIX RPC/Shells (.repart/.shells, #1189)
    rep = "[Partition]\nType=root\nFormat=ext4\n[Match]\nArchitecture=x86-64\n"
    revs = extract_skeleton(rep, "10-root.repart")
    _assert_disjoint_invariants(revs, len(rep.splitlines()))
    assert len(revs) >= 2, revs

    # 4. Hardware HLS Dahlia, PipelineC, PyMTL, ROHD & KiCad FP (.dahlia/.kicad_fp, #1190)
    dah = "decl a: bit<32>[16 bank 4];\ndef dot(x: bit<32>) = {\n  return x;\n}\n"
    devs = extract_skeleton(dah, "kernel.dahlia")
    _assert_disjoint_invariants(devs, len(dah.splitlines()))
    assert len(devs) >= 2, devs

    # 5. ASCII/ANSI Scene Art & Text Diagrams (.art/.xb, #1191)
    art = "TITLE: BANNER\n+--------+\n| PRISM  |\n+--------+\nSAUCE00\n"
    aevs = extract_skeleton(art, "logo.art")
    _assert_disjoint_invariants(aevs, len(art.splitlines()))
    assert len(aevs) >= 1, aevs


def test_tier242_extractors() -> None:
    # 1. Velociraptor VQL & Forensics/Query DSLs (.vql/.cvss, #1192)
    vql = "name: Windows.System.Pslist\nLET procs = SELECT Pid FROM pslist()\nSELECT * FROM procs\n"
    vevs = extract_skeleton(vql, "pslist.vql")
    _assert_disjoint_invariants(vevs, len(vql.splitlines()))
    assert len(vevs) >= 2, vevs

    # 2. idTech4 / Doom 3 Decl & Classic Adventure Scripts (.decl/.scumm, #1193)
    decl = 'entityDef monster_imp {\n  "health" "130"\n}\nmaterial textures/metal {\n  diffusemap m.tga\n}\n'
    devs = extract_skeleton(decl, "imp.decl")
    _assert_disjoint_invariants(devs, len(decl.splitlines()))
    assert len(devs) >= 2, devs

    # 3. BeamNG JBeam Vehicle Physics & Aviation Flight Plans (.jbeam/.fac, #1194)
    jb = '{\n"etk800_body": {\n  "slotType": "etk800_body",\n  "nodes": [],\n  "beams": []\n}\n}\n'
    jevs = extract_skeleton(jb, "etk.jbeam")
    _assert_disjoint_invariants(jevs, len(jb.splitlines()))
    assert len(jevs) >= 2, jevs

    # 4. Knitout, FOLD Origami & Seamly2D Craft Pattern DSLs (.knitout/.fold, #1195)
    kn = ";!knitout-2\n;;Carriers: 1 2\nin 1\nknit + f1 1\nout 1\n"
    kevs = extract_skeleton(kn, "swatch.knitout")
    _assert_disjoint_invariants(kevs, len(kn.splitlines()))
    assert len(kevs) >= 2, kevs

    # 5. Crossword, Sokoban & Board Game Notation DSLs (.xd/.ipuz/.xgid, #1196)
    xd = "Title: Sunday\nAuthor: Jane\nAcross:\nA1. Hi ~ HELLO\nDown:\nD1. World ~ EARTH\n"
    xevs = extract_skeleton(xd, "sun.xd")
    _assert_disjoint_invariants(xevs, len(xd.splitlines()))
    assert len(xevs) >= 2, xevs


def test_tier243_extractors_1200_milestone() -> None:
    # 1. ALAN v3 Interactive Fiction (.alan/.a3c, #1197)
    al = "IMPORT 'std.i'.\nTHE hall ISA LOCATION\nEND THE hall.\nVERB examine\nEND VERB.\nSTART AT hall.\n"
    aevs = extract_skeleton(al, "adv.alan")
    _assert_disjoint_invariants(aevs, len(al.splitlines()))
    assert len(aevs) >= 3, aevs

    # 2. MARC21 Mnemonic & USLM Legislative Markup (.mrk/.uslm, #1198)
    mrk = "=LDR  01234nam a2200301Ia 4500\n=001  ocn123456\n=245  10$aTAOCP\n"
    mevs = extract_skeleton(mrk, "bib.mrk")
    _assert_disjoint_invariants(mevs, len(mrk.splitlines()))
    assert len(mevs) >= 2, mevs

    # 3. MMANA-GAL Antenna & OSLO Optics (.maa/.oslo, #1199)
    maa = "Yagi 20m\n***Wires***\n3\n***Source***\n1, 1\n"
    kevs = extract_skeleton(maa, "yagi.maa")
    _assert_disjoint_invariants(kevs, len(maa.splitlines()))
    assert len(kevs) >= 2, kevs

    # 4. LinuxPTP / D-Bus & Network Appliance Configs (.ptp/.routeros, #1200)
    ptp = "[global]\nclockClass 248\n[eth0]\nnetwork_transport L2\n"
    pevs = extract_skeleton(ptp, "ptp4l.ptp")
    _assert_disjoint_invariants(pevs, len(ptp.splitlines()))
    assert len(pevs) >= 2, pevs

    # 5. Polyglot Linter & Workspace RC Manifests (.czrc dotfile + .zigmod, #1201!)
    cz = '{\n  "path": "cz-conventional-changelog",\n  "config": {}\n}\n'
    cevs = extract_skeleton(cz, ".czrc")
    _assert_disjoint_invariants(cevs, len(cz.splitlines()))
    assert len(cevs) >= 2, cevs


def test_tier244_extractors() -> None:
    # 1. Obsidian Canvas, Org-Archive & Wiki DSLs (.canvas/.wikitext, #1202)
    cnv = '{"nodes": [{"id": "n1"}], "edges": []}\n'
    cevs = extract_skeleton(cnv, "map.canvas")
    _assert_disjoint_invariants(cevs, len(cnv.splitlines()))
    assert len(cevs) >= 1, cevs

    # 2. cc65/6502 Linker & Retro Assembly Includes (.ld65/.i65, #1203)
    ld = "MEMORY {\n  ZP: start = $00, size = $100;\n}\nSEGMENTS {\n  CODE: load = ROM;\n}\n"
    levs = extract_skeleton(ld, "nes.ld65")
    _assert_disjoint_invariants(levs, len(ld.splitlines()))
    assert len(levs) >= 2, levs

    # 3. Streaming GeoJSONSeq & GPXX (.geojsonl/.gpxx, #1204)
    geo = '{"type": "Feature", "geometry": {"type": "Point"}}\n{"type": "Feature", "geometry": {"type": "LineString"}}\n'
    gevs = extract_skeleton(geo, "pts.geojsonl")
    _assert_disjoint_invariants(gevs, len(geo.splitlines()))
    assert len(gevs) >= 2, gevs

    # 4. CDISC ODM & Proto2/Yanger (.odm/.proto2, #1205)
    odm = '<ODM>\n  <Study OID="S1">\n    <FormDef OID="F1"/>\n  </Study>\n</ODM>\n'
    oevs = extract_skeleton(odm, "trial.odm")
    _assert_disjoint_invariants(oevs, len(odm.splitlines()))
    assert len(oevs) >= 2, oevs

    # 5. EsAC Ethnomusicology & Guitar Chord Sheets (.esac/.chord, #1206)
    es = "CUT[Folk 1]\nKEY[G 4/4]\nMEL[1 2 3 4]\n[Verse 1]\n"
    eevs = extract_skeleton(es, "folk.esac")
    _assert_disjoint_invariants(eevs, len(es.splitlines()))
    assert len(eevs) >= 2, eevs


def test_cpp_cli_ref_class_heal24() -> None:
    src = (
        "namespace Science {\n"
        "  public ref class XrayLib\n"
        "  {\n"
        "  public:\n"
        "    literal int VERSION = 4;\n"
        "    static double AtomicWeight(int Z);\n"
        "    static double LineEnergy(int Z, int line) {\n"
        "      return 1.0;\n"
        "    }\n"
        "  };\n"
        "}\n"
    )
    evs = extract_skeleton(src, "XrayLib.NET.h")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.kind == "class" and e.event_id.endswith("::Science.XrayLib") for e in evs), evs
    assert any(e.event_id.endswith("::Science.XrayLib.LineEnergy") for e in evs), evs
    assert max(((e.end_line - e.start_line + 1) for e in evs if e.kind == "const"), default=0) < 5, evs


def test_tier245_extractors() -> None:
    # 1. CUBIT/Aprepro FEM, QE Projwfc & SMARTS (.aprepro/.smarts, #1207)
    cub = "#{L = 10}\ncreate brick x {L}\nmesh volume 1\n&PROJWFC\n"
    cevs = extract_skeleton(cub, "mesh.aprepro")
    _assert_disjoint_invariants(cevs, len(cub.splitlines()))
    assert len(cevs) >= 3, cevs

    # 2. OpenSim Biomechanics & CHARMM (.osimx/.cor, #1208)
    osim = '<OpenSimDocument Version="40000">\n  <Model name="arm">\n    <BodySet/>\n  </Model>\n</OpenSimDocument>\n'
    oevs = extract_skeleton(osim, "arm.osimx")
    _assert_disjoint_invariants(oevs, len(osim.splitlines()))
    assert len(oevs) >= 2, oevs

    # 3. Monorepo Workspace Configs (.turbo/.lerna/.dub, #1209)
    tb = '{\n  "version": "2",\n  "tasks": {"build": {}}\n}\n'
    tevs = extract_skeleton(tb, "ws.turbo")
    _assert_disjoint_invariants(tevs, len(tb.splitlines()))
    assert len(tevs) >= 2, tevs

    # 4. LAMMPS Dump, EMBL-Extended & Dosage (.dump/.dosage, #1210)
    dmp = "ITEM: TIMESTEP\n0\nITEM: NUMBER OF ATOMS\n10\nITEM: ATOMS id x y z\n"
    devs = extract_skeleton(dmp, "traj.dump")
    _assert_disjoint_invariants(devs, len(dmp.splitlines()))
    assert len(devs) >= 3, devs

    # 5. Legacy JS Task Runners & Homebrew/Mamba (.brew/.mamba, #1211)
    brw = 'tap "homebrew/core"\nbrew "ripgrep"\ncask "firefox"\n'
    bevs = extract_skeleton(brw, "deps.brew")
    _assert_disjoint_invariants(bevs, len(brw.splitlines()))
    assert len(bevs) >= 2, bevs


def test_tier246_extractors() -> None:
    # 1. Minecraft Denizen dScript, MythicMobs & WoW WTF (.dscript/.wtf, #1212)
    ds = 'quest_world:\n  type: world\n  events:\n    on player joins:\nSET gxWindow "1"\n'
    devs = extract_skeleton(ds, "quest.dscript")
    _assert_disjoint_invariants(devs, len(ds.splitlines()))
    assert len(devs) >= 2, devs

    # 2. ISO 10303 STEP Part-21 AP203/AP214/AP242 (.ap214/.step21, #1213)
    st = "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nDATA;\n#10=CARTESIAN_POINT('',(0.,0.,0.));\n"
    sevs = extract_skeleton(st, "part.ap214")
    _assert_disjoint_invariants(sevs, len(st.splitlines()))
    assert len(sevs) >= 3, sevs

    # 3. NASA SPICE Leapseconds Kernel & IGS Bias-SINEX (.lsk/.bsx, #1214)
    lsk = "\\begindata\nDELTET/DELTA_T_A = 32.184\n\\begintext\n+BIAS/SOLUTION\n"
    levs = extract_skeleton(lsk, "naif0012.lsk")
    _assert_disjoint_invariants(levs, len(lsk.splitlines()))
    assert len(levs) >= 2, levs

    # 4. EU XRechnung/Factur-X, HL7v2 & SWIFT MT942 (.hl7v2/.mt942, #1215)
    hl7 = "MSH|^~\\&|LAB|HOSP|REC|HOSP|20261215||ORU^R01|1|P|2.5\nPID|1||12345\nOBX|1|NM|GLU||95|mg/dL\n"
    hevs = extract_skeleton(hl7, "msg.hl7v2")
    _assert_disjoint_invariants(hevs, len(hl7.splitlines()))
    assert len(hevs) >= 2, hevs

    # 5. MITRE CAPEC/CWE/CybOX & TUF/Notary Metadata (.tuf/.capec, #1216)
    tuf = '{\n  "signed": {\n    "_type": "root",\n    "roles": {}\n  },\n  "signatures": []\n}\n'
    tevs = extract_skeleton(tuf, "root.tuf")
    _assert_disjoint_invariants(tevs, len(tuf.splitlines()))
    assert len(tevs) >= 2, tevs


def test_ts_inline_comment_multiline_generic_fluent_const_heal25() -> None:
    src = (
        "/*% export %*/ enum Color { RED, BLUE }\n\n"
        "/*% export %*/ class Widget {\n"
        "  render() { return 1; }\n"
        "}\n\n"
        "const listItems: AsyncHandler<\n"
        "  '/v1/items',\n"
        "  'get'\n"
        "> = async (req, res) => {\n"
        "  return res.json([]);\n"
        "};\n\n"
        "const app = base\n"
        "  .openapi(listRoute, async (c) => {\n"
        "    return c.json([]);\n"
        "  })\n"
    )
    evs = extract_skeleton(src, "routes.ts")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any(i.endswith("::Color") for i in ids), ids
    assert any(i.endswith("::Widget") for i in ids), ids
    assert any(i.endswith("::listItems") for i in ids), ids
    assert any(i.endswith("::app") for i in ids), ids


def test_tier247_extractors() -> None:
    # 1. Foundry Nuke VFX Node-Graph & Premiere/DaVinci XML (.nuke/.prproj/.drp, #1217)
    nk = 'set cut_paste_input [stack 0]\nRead {\n file plate.exr\n}\nGrade {\n gain 1.2\n}\n'
    nevs = extract_skeleton(nk, "comp.nuke")
    _assert_disjoint_invariants(nevs, len(nk.splitlines()))
    assert len(nevs) >= 3, nevs

    # 2. EnSight Case, Parallel VTK ImageData & VTK.js (.encas/.pvti/.vtkjs, #1218)
    pv = '<VTKFile type="PImageData">\n  <PImageData WholeExtent="0 10 0 10 0 10">\n    <Piece Source="part0.vti"/>\n  </PImageData>\n</VTKFile>\n'
    pevs = extract_skeleton(pv, "grid.pvti")
    _assert_disjoint_invariants(pevs, len(pv.splitlines()))
    assert len(pevs) >= 2, pevs

    # 3. Polyglot Grammar & Parser-Combinator Specs (.textx/.javacc/.chumsky, #1219)
    tx = "Model:\n  entities+=Entity;\nEntity:\n  'entity' name=ID;\n"
    tevs = extract_skeleton(tx, "dsl.textx")
    _assert_disjoint_invariants(tevs, len(tx.splitlines()))
    assert len(tevs) >= 2, tevs

    # 4. Xilinx Vivado XCIX, Apple XCAssets & Snapcraft (.xcix/.xcassets/.snap, #1220)
    sn = 'exports[`Button renders 1`] = `\n<button>OK</button>\n`;\nexports[`Button disabled 1`] = `\n<button disabled />\n`;\n'
    sevs = extract_skeleton(sn, "Button.test.snap")
    _assert_disjoint_invariants(sevs, len(sn.splitlines()))
    assert len(sevs) >= 2, sevs

    # 5. NEURON Computational Neuroscience HOC, NeuroML2 & KEGG/TraML (.hoc/.nml2, #1221)
    hc = 'load_file("nrngui.hoc")\nbegintemplate PyramidalCell\npublic soma\ncreate soma\nproc init() {\n  soma L = 20\n}\nendtemplate PyramidalCell\n'
    hevs = extract_skeleton(hc, "cell.hoc")
    _assert_disjoint_invariants(hevs, len(hc.splitlines()))
    assert len(hevs) >= 3, hevs


def test_java_cs_static_brace_init_field_heal26() -> None:
    j_src = (
        "public class ExcelFormula {\n"
        "    public static String [] $Formulas = {\n"
        '        "ABS(",\n'
        '        "SUM("\n'
        "    };\n"
        "    public static void run() {}\n"
        "}\n"
    )
    jevs = extract_skeleton(j_src, "ExcelFormula.java")
    _assert_disjoint_invariants(jevs, len(j_src.splitlines()))
    jids = [e.event_id for e in jevs]
    assert any(i.endswith("::ExcelFormula.$Formulas") for i in jids), jids

    cs_src = (
        "public class Registry {\n"
        "    public static string[] Items = new[] {\n"
        '        "alpha",\n'
        '        "beta"\n'
        "    };\n"
        "    public static void Run() {}\n"
        "}\n"
    )
    cevs = extract_skeleton(cs_src, "Registry.cs")
    _assert_disjoint_invariants(cevs, len(cs_src.splitlines()))
    cids = [e.event_id for e in cevs]
    assert any(i.endswith("::Registry.Items") for i in cids), cids


def test_tier248_extractors() -> None:
    # 1. NEURON NMODL & PhysioNet WFDB (.nmodl/.hea/.wfdb, #1222)
    hea = "100 2 360 650000\n100.dat 212 200 11 1024 995 -22131 0 MLII\n100.dat 212 200 11 1024 1011 20052 0 V5\n"
    hevs = extract_skeleton(hea, "100.hea")
    _assert_disjoint_invariants(hevs, len(hea.splitlines()))
    assert len(hevs) >= 3, hevs

    # 2. SIL FieldWorks, LIFT Lexicon & SFM (.flextext/.lift/.sfm, #1223)
    sfm = "\\id DICT\n\\lx kasa\n\\ps n\n\\ge house\n"
    sevs = extract_skeleton(sfm, "dict.sfm")
    _assert_disjoint_invariants(sevs, len(sfm.splitlines()))
    assert len(sevs) >= 3, sevs

    # 3. Flight-Dynamics & Aerodynamics (.jsbsim/.yasim/.airfoil/.xfl, #1224)
    jsb = '<fdm_config name="c172">\n  <metrics><wingarea>174</wingarea></metrics>\n  <aerodynamics><axis name="LIFT"/></aerodynamics>\n</fdm_config>\n'
    jevs = extract_skeleton(jsb, "c172.jsbsim")
    _assert_disjoint_invariants(jevs, len(jsb.splitlines()))
    assert len(jevs) >= 2, jevs

    # 4. Seismology Global-CMT & Climate/Ocean Models (.ndk/.wrf/.roms, #1225)
    ndk = "PDEW 2020/01/01 00:00:00.0 -15.5 167.2 33.0 5.5 5.4 VANUATU\nC202001010000A B: 10 20 30 S: 12 24 36\n"
    nevs = extract_skeleton(ndk, "cmt.ndk")
    _assert_disjoint_invariants(nevs, len(ndk.splitlines()))
    assert len(nevs) >= 2, nevs

    # 5. Optical/EM, OpenRPC & Higher-Order Logic (.zemax/.openrpc/.nuprl, #1226)
    zmx = "VERS 140124\nMODE SEQ\nSURF 1\n  TYPE STANDARD\n  CURV 0.012\n"
    zevs = extract_skeleton(zmx, "lens.zemax")
    _assert_disjoint_invariants(zevs, len(zmx.splitlines()))
    assert len(zevs) >= 3, zevs


def test_tier249_extractors() -> None:
    # 1. SyGuS-IF Synthesis, SMT-LIB, XCSP3 & ASP-Core-2 (.sy/.smtlib/.xcsp3/.lp4, #1227)
    sy = "(set-logic LIA)\n(synth-fun max2 ((x Int) (y Int)) Int)\n(constraint (>= (max2 x y) x))\n(check-synth)\n"
    sevs = extract_skeleton(sy, "max2.sy")
    _assert_disjoint_invariants(sevs, len(sy.splitlines()))
    assert len(sevs) >= 3, sevs

    # 2. SystemRDL, CERN Cheby & Xilinx XNF (.systemrdl/.cheby/.xnf, #1228)
    rdl = "addrmap uart {\n  reg ctrl {\n    field en[0:0] = 0;\n  };\n};\n"
    revs = extract_skeleton(rdl, "uart.systemrdl")
    _assert_disjoint_invariants(revs, len(rdl.splitlines()))
    assert len(revs) >= 3, revs

    # 3. Nuclear PHITS/ENDF & APBS/Tinker (.phits/.apbs/.tinker, #1229)
    ph = "[ Title ]\nShield\n[ Parameters ]\n  maxcas = 100\n[ Material ]\n  mat[1] Fe 1.0\n"
    pevs = extract_skeleton(ph, "shield.phits")
    _assert_disjoint_invariants(pevs, len(ph.splitlines()))
    assert len(pevs) >= 3, pevs

    # 4. BioC Biomedical XML & PubTator (.bioc/.pubtator/.pdbx, #1230)
    bc = "<collection>\n  <document>\n    <passage><text>TP53</text></passage>\n  </document>\n</collection>\n"
    bevs = extract_skeleton(bc, "corpus.bioc")
    _assert_disjoint_invariants(bevs, len(bc.splitlines()))
    assert len(bevs) >= 2, bevs

    # 5. IGS GNSS Bias, IRR & MITRE MAEC (.bia/.irr/.maec, #1231)
    bia = "+FILE/REFERENCE\n DESCRIPTION IGS\n+BIAS/SOLUTION\n OSB G01 C1C 2026:001:00000 0.12\n"
    gevs = extract_skeleton(bia, "igs.bia")
    _assert_disjoint_invariants(gevs, len(bia.splitlines()))
    assert len(gevs) >= 2, gevs


def test_tier250_extractors() -> None:
    # 1. Quadratic Programming QPS, OSoL/OSrL & Gretl (.qps/.osol/.osrl/.gdt, #1232)
    qps = "NAME PORTFOLIO\nROWS\n N OBJ\nCOLUMNS\n X1 OBJ 1.0\nQUADOBJ\n X1 X1 2.0\nENDATA\n"
    qevs = extract_skeleton(qps, "portfolio.qps")
    _assert_disjoint_invariants(qevs, len(qps.splitlines()))
    assert len(qevs) >= 4, qevs

    # 2. Proteomics MS2 Tandem Spectra & QTAIM/VASP (.ms2/.aim/.sum/.chg, #1233)
    ms2 = "H\tCreationDate\t2026\nS\t101\t101\t524.28\nZ\t2\t1047.55\n120.1 500\nS\t102\t102\t612.40\n"
    mevs = extract_skeleton(ms2, "spec.ms2")
    _assert_disjoint_invariants(mevs, len(ms2.splitlines()))
    assert len(mevs) >= 3, mevs

    # 3. Baduk/Go GIB/NGF, Sudoku SDK/SDM & CrossFire (.gib/.sdk/.cfp, #1234)
    gib = "\\[HEADER]\n\\[GAMEBLACKNAME=Lee]\n\\[GAMEWHITENAME=Alpha]\nSTO 0 1 1 15 3\n"
    gevs2 = extract_skeleton(gib, "game.gib")
    _assert_disjoint_invariants(gevs2, len(gib.splitlines()))
    assert len(gevs2) >= 3, gevs2

    # 4. ASN.1 XER/OER, DWARF/Stabs & DIN 66025 CNC (.xer/.dwarf/.din, #1235)
    dw = "0x0000000b: DW_TAG_compile_unit\n0x0000002a: DW_TAG_subprogram\n0x00000048: DW_TAG_formal_parameter\n"
    devs = extract_skeleton(dw, "a.dwarf")
    _assert_disjoint_invariants(devs, len(dw.splitlines()))
    assert len(devs) >= 3, devs

    # 5. Stage/Lighting Cue Sheets, KNX ETS ESF & FamilyX (.show/.esf/.familyx, #1236)
    esf = "Lights.Ground.0/0/1\tLivingRoom\tEIS 1\tLow\nLights.Ground.0/0/2\tKitchen\tEIS 1\tLow\n"
    eevs = extract_skeleton(esf, "house.esf")
    _assert_disjoint_invariants(eevs, len(esf.splitlines()))
    assert len(eevs) >= 2, eevs


def test_cpp_bare_macro_before_const_fn_and_cs_readonly_brace_heal27() -> None:
    cpp_src = (
        'Q_LOGGING_CATEGORY(AppLog, "app.log", QtWarningMsg)\n\n'
        "const Foo &operator>>(const Foo &a, Bar &b)\n"
        "{\n"
        "    return a;\n"
        "}\n\n"
        "void Widget::init()\n"
        "{\n"
        "    setup();\n"
        "}\n"
    )
    cevs = extract_skeleton(cpp_src, "widget.cpp")
    _assert_disjoint_invariants(cevs, len(cpp_src.splitlines()))
    cids = [e.event_id for e in cevs]
    assert any("Q_LOGGING_CATEGORY" in i for i in cids), cids
    assert any("operator>>" in i for i in cids), cids
    assert any("Widget.init" in i for i in cids), cids

    cs_src = (
        "public class PluginTests {\n"
        "    private readonly IList<int> _cases = new List<int>\n"
        "    {\n"
        "        1,\n"
        "        2\n"
        "    };\n"
        "    public void Run() {}\n"
        "}\n"
    )
    sevs = extract_skeleton(cs_src, "PluginTests.cs")
    _assert_disjoint_invariants(sevs, len(cs_src.splitlines()))
    sids = [e.event_id for e in sevs]
    assert any(i.endswith("::PluginTests._cases") for i in sids), sids


def test_tier251_extractors() -> None:
    # 1. Radio Astronomy Pulsar Timing TEMPO2/PINT (.tim/.toa/.eph, #1237)
    tm = "FORMAT 1\nMODE 1\nobs01.ar 1408.000 55000.123456789 0.500 ao\nobs02.ar 1408.000 55001.223456789 0.450 ao\n"
    tevs = extract_skeleton(tm, "B1937+21.tim")
    _assert_disjoint_invariants(tevs, len(tm.splitlines()))
    assert len(tevs) >= 3, tevs

    # 2. Subsurface Reservoir GRDECL & Hydrology (.grdecl/.modflow/.hms, #1238)
    gr = "SPECGRID\n 24 25 15 1 F /\nPORO\n 9000*0.2 /\nPERMX\n 9000*100.0 /\n"
    gevs = extract_skeleton(gr, "spe9.grdecl")
    _assert_disjoint_invariants(gevs, len(gr.splitlines()))
    assert len(gevs) >= 3, gevs

    # 3. PCSX2 PS2 Patch DSL & BizHawk RAM Watch (.pnach/.wch, #1239)
    pn = "gametitle=Demo Game\n[Widescreen 16:9]\nauthor=dev\npatch=1,EE,00123450,extended,3C013F40\n"
    pevs = extract_skeleton(pn, "SLUS-20001.pnach")
    _assert_disjoint_invariants(pevs, len(pn.splitlines()))
    assert len(pevs) >= 3, pevs

    # 4. VisualSFM/COLMAP Photogrammetry (.nvm/.colmap/.bpw, #1240)
    nv = "NVM_V3\n\n2\nimg01.jpg 1200.0 1 0 0 0 0 0 0 0 0\nimg02.jpg 1200.0 1 0 0 0 1 0 0 0 0\n"
    nevs = extract_skeleton(nv, "scene.nvm")
    _assert_disjoint_invariants(nevs, len(nv.splitlines()))
    assert len(nevs) >= 3, nevs

    # 5. StarDict Metadata, SIMATIC AWP & Meteorology (.ifo/.awp/.met, #1241)
    ifo = "StarDict's dict ifo file\nversion=2.4.2\nwordcount=50000\nbookname=English-German\n"
    ievs = extract_skeleton(ifo, "en_de.ifo")
    _assert_disjoint_invariants(ievs, len(ifo.splitlines()))
    assert len(ievs) >= 3, ievs


def test_tier252_extractors() -> None:
    # 1. Raku/MoarVM NQP Compiler IR & Raku Tests (.nqp/.t6, #1242)
    nqp = "use QAST;\ngrammar Actions {\n  method TOP($/) { make 1; }\n  token ident { <[a..z]>+ }\n}\n"
    nevs = extract_skeleton(nqp, "Grammar.nqp")
    _assert_disjoint_invariants(nevs, len(nqp.splitlines()))
    assert len(nevs) >= 3, nevs

    # 2. EnergyPlus Macro/Report & Honeybee (.imf/.hbjson/.wea, #1243)
    imf = "##def ZONE_TEMP 21\n##include schedules.idf\nBuilding,\n  Office;\nZone,\n  WestZone;\n"
    eevs = extract_skeleton(imf, "zone.imf")
    _assert_disjoint_invariants(eevs, len(imf.splitlines()))
    assert len(eevs) >= 3, eevs

    # 3. Seismology ISC ISF, CTBTO GSE2 & FDSNXML (.isf/.gse2/.fdsnxml, #1244)
    gse = "BEGIN GSE2.0\nDATA_TYPE WAVEFORM GSE2.0\nWID2 2026/01/01 00:00:00.000 ANMO BHZ CM6 100 20.0\nDAT2\nSTOP\n"
    gevs = extract_skeleton(gse, "wave.gse2")
    _assert_disjoint_invariants(gevs, len(gse.splitlines()))
    assert len(gevs) >= 3, gevs

    # 4. NASTRAN Bulk Data, Verilog Legacy & NVVM IR (.bulk/.vlg/.nvvm, #1245)
    blk = "SOL 101\nCEND\nSUBCASE 1\nBEGIN BULK\nGRID 1 0 0.0 0.0 0.0\nMAT1 1 70000. 0.33\nENDDATA\n"
    bevs = extract_skeleton(blk, "wing.bulk")
    _assert_disjoint_invariants(bevs, len(blk.splitlines()))
    assert len(bevs) >= 3, bevs

    # 5. CartoCSS, PICA+/UNIMARC & AccurateRip (.cartocss/.picaplus/.accurip, #1246)
    cc = "@road-color: #ffffff;\n#roads[zoom>=10] {\n  line-color: @road-color;\n}\n"
    cevs = extract_skeleton(cc, "roads.cartocss")
    _assert_disjoint_invariants(cevs, len(cc.splitlines()))
    assert len(cevs) >= 2, cevs


def test_cpp20_const_requires_paren_method_heal28() -> None:
    src = (
        "template <typename T, int n>\n"
        "class Hand {\n"
        "public:\n"
        "    Circle<T> getFingerCircle(const Vec<T> &pos) const\n"
        "        requires(n == 3)\n"
        "    {\n"
        "        return Circle<T>();\n"
        "    }\n\n"
        "    Sphere<T> getFingerSphere(const Vec<T> &pos) const\n"
        "        requires(n == 4)\n"
        "    {\n"
        "        return Sphere<T>();\n"
        "    }\n"
        "};\n"
    )
    evs = extract_skeleton(src, "Hand.hpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any(i.endswith("::Hand.getFingerCircle") for i in ids), ids
    assert any(i.endswith("::Hand.getFingerSphere") for i in ids), ids


def test_tier253_extractors() -> None:
    # 1. WebAssembly Interface WAI & WASI (.wai/.wasi, #1247)
    wai = "use * from types\nrecord entry { key: string }\nresource store {\n  get: func(k: string) -> option<string>\n}\n"
    wevs = extract_skeleton(wai, "kv.wai")
    _assert_disjoint_invariants(wevs, len(wai.splitlines()))
    assert len(wevs) >= 3, wevs

    # 2. Perl XS / Mojo Typemaps & Darcs Patches (.typemap/.darcspatch, #1248)
    tm = "TYPEMAP\nMyObj * T_PTROBJ\nINPUT\nT_PTROBJ\n  $var = ($type)SvIV($arg);\n"
    tevs = extract_skeleton(tm, "perl.typemap")
    _assert_disjoint_invariants(tevs, len(tm.splitlines()))
    assert len(tevs) >= 3, tevs

    # 3. Genomics Picard Interval Lists & FASTA Index (.interval_list/.fai, #1249)
    iv = "@HD\tVN:1.6\tSO:coordinate\n@SQ\tSN:chr1\tLN:248956422\nchr1\t10000\t20000\t+\ttarget_1\n"
    ievs = extract_skeleton(iv, "exome.interval_list")
    _assert_disjoint_invariants(ievs, len(iv.splitlines()))
    assert len(ievs) >= 3, ievs

    # 4. Medical Imaging NRRD Detached Headers & HEC-RAS (.nhdr/.p01/.g01, #1250)
    nh = "NRRD0004\ntype: short\ndimension: 3\nsizes: 256 256 128\ndata file: brain.raw.gz\n"
    nevs = extract_skeleton(nh, "brain.nhdr")
    _assert_disjoint_invariants(nevs, len(nh.splitlines()))
    assert len(nevs) >= 3, nevs

    # 5. SWIFT MT103/MT950, Citeproc & Eleventy/Now Ignore (.mt103/.eleventyignore, #1251)
    mt = "{1:F01BANKBEBBAXXX0000000000}\n{4:\n:20:REF123456\n:32A:261215USD10000,00\n-}\n"
    mevs = extract_skeleton(mt, "wire.mt103")
    _assert_disjoint_invariants(mevs, len(mt.splitlines()))
    assert len(mevs) >= 3, mevs
    ig = "node_modules/\ndist/\n"
    igevs = extract_skeleton(ig, ".eleventyignore")
    _assert_disjoint_invariants(igevs, len(ig.splitlines()))
    assert len(igevs) >= 2, igevs


def test_cpp_include_fragment_switch_block_heal29() -> None:
    cases = "\n".join(f"  case {i}: x += {i}; break;" for i in range(18))
    src = f"// included opcode dispatch\nswitch (opcode) {{\n{cases}\n}}\n"
    evs = extract_skeleton(src, "cpucore.h")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    assert any(e.kind == "block" and "switch" in e.event_id for e in evs), evs


def test_tier254_extractors() -> None:
    # 1. BEAM Functional Languages (.caramel/.alpaca/.hamler, #1252)
    crm = "module Counter\ntype t = int\nlet inc x = x + 1\n"
    cevs = extract_skeleton(crm, "counter.caramel")
    _assert_disjoint_invariants(cevs, len(crm.splitlines()))
    assert len(cevs) >= 3, cevs

    # 2. Genomics BLAST XML & Bionano BNX/PDBML (.blastxml/.bnx, #1253)
    bx = "<BlastOutput>\n  <Iteration>\n    <Hit>\n      <Hit_id>gi|1234</Hit_id>\n    </Hit>\n  </Iteration>\n</BlastOutput>\n"
    bevs = extract_skeleton(bx, "out.blastxml")
    _assert_disjoint_invariants(bevs, len(bx.splitlines()))
    assert len(bevs) >= 3, bevs

    # 3. Parallel VTK Rectilinear, Hatanaka RINEX GNSS & MDL SD (.pvtr/.crx, #1254)
    crx = "3.0                 COMPACT RINEX FORMAT                    CRINEX VERS   / TYPE\n3.04           OBSERVATION DATA    M                   RINEX VERSION / TYPE\n                                                            END OF HEADER\n> 2026 12 15 00 00  0.0000000  0 12\n"
    revs = extract_skeleton(crx, "site.crx")
    _assert_disjoint_invariants(revs, len(crx.splitlines()))
    assert len(revs) >= 2, revs

    # 4. Polyglot Linter & Tooling RC Configs (.jshintrc/.jscsrc, #1255)
    js = "{\n  \"esversion\": 11,\n  \"node\": true,\n  \"undef\": true\n}\n"
    jevs = extract_skeleton(js, ".jshintrc")
    _assert_disjoint_invariants(jevs, len(js.splitlines()))
    assert len(jevs) >= 3, jevs

    # 5. Forth-83, Parrot/MoarVM & Emacs Projectile (.f83/.projectile, #1256)
    f83 = "\\ Forth-83 parser\n: square ( n -- n^2 ) dup * ;\n: cube ( n -- n^3 ) dup square * ;\n"
    fevs = extract_skeleton(f83, "math.f83")
    _assert_disjoint_invariants(fevs, len(f83.splitlines()))
    assert len(fevs) >= 2, fevs
    pr = "+/src\n-/dist\n-/node_modules\n"
    pevs = extract_skeleton(pr, ".projectile")
    _assert_disjoint_invariants(pevs, len(pr.splitlines()))
    assert len(pevs) >= 2, pevs


def test_cpp_templated_namespace_placeholder_heal30() -> None:
    src = (
        "namespace ${SanitizedCppName}\n"
        "{\n"
        "    void Movement::OnInit() {\n"
        "        step();\n"
        "    }\n"
        "    int Movement::Compute(int x) {\n"
        "        return x + 1;\n"
        "    }\n"
        "}\n"
    )
    evs = extract_skeleton(src, "Movement.cpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any(i.endswith("::SanitizedCppName.Movement.OnInit") for i in ids), ids
    assert any(i.endswith("::SanitizedCppName.Movement.Compute") for i in ids), ids
    assert not any(e.kind == "const" and (e.end_line - e.start_line + 1) >= 6 for e in evs), evs


def test_tier255_extractors() -> None:
    # 1. CityJSON 3D & RailML (.cityjson/.railml, #1257)
    cj = "{\n  \"type\": \"CityJSON\",\n  \"version\": \"2.0\",\n  \"CityObjects\": {\n    \"bldg_1\": { \"type\": \"Building\" }\n  }\n}\n"
    cevs = extract_skeleton(cj, "town.cityjson")
    _assert_disjoint_invariants(cevs, len(cj.splitlines()))
    assert len(cevs) >= 2, cevs

    # 2. Gaussian GJC & Chemical JSON (.gjc/.cjson, #1258)
    gj = "%nprocshared=8\n#p B3LYP/6-31G(d) opt\n\nWater opt\n\n0 1\nO 0.0 0.0 0.0\n"
    gevs = extract_skeleton(gj, "water.gjc")
    _assert_disjoint_invariants(gevs, len(gj.splitlines()))
    assert len(gevs) >= 2, gevs

    # 3. GenPept GPFF & mzIdentML (.gpff/.mzidentml, #1259)
    gp = "LOCUS       NP_000509 147 aa linear PRI\nDEFINITION  hemoglobin subunit beta.\nFEATURES             Location/Qualifiers\nORIGIN\n        1 mvhltpeeks\n//\n"
    gpevs = extract_skeleton(gp, "hbb.gpff")
    _assert_disjoint_invariants(gpevs, len(gp.splitlines()))
    assert len(gpevs) >= 3, gpevs

    # 4. Praat PitchTier, Penman AMR & ELAN PFSX (.pitchtier/.pfsx, #1260)
    pf = "<preferences xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">\n  <pref key=\"FrameSize\">\n    <Object class=\"java.awt.Dimension\">800,600</Object>\n  </pref>\n  <prefGroup key=\"TierColors\"/>\n</preferences>\n"
    pevs = extract_skeleton(pf, "doc.pfsx")
    _assert_disjoint_invariants(pevs, len(pf.splitlines()))
    assert len(pevs) >= 2, pevs

    # 5. VeriPB Proofs, UPPAAL NTA & Zsh/Bash Login Profiles (.veripb/.zshenv, #1261)
    vp = "pseudo-Boolean proof version 2.0\nf 12 0\npol 1 2 +\nred 1 x1 >= 1 ;\noutput NONE\nconclusion UNSAT : -1\nend pseudo-Boolean proof\n"
    vevs = extract_skeleton(vp, "proof.veripb")
    _assert_disjoint_invariants(vevs, len(vp.splitlines()))
    assert len(vevs) >= 3, vevs
    ze = "export PATH=\"$HOME/.local/bin:$PATH\"\nexport EDITOR=nvim\n"
    zevs = extract_skeleton(ze, ".zshenv")
    _assert_disjoint_invariants(zevs, len(ze.splitlines()))
    assert len(zevs) >= 2, zevs


def test_tier256_extractors() -> None:
    # 1. Lustre / Heptagon / Zelus / SCADE Synchronous Dataflow (.lus/.ept/.zls, #1262)
    lus = "node counter(reset: bool) returns (c: int);\nlet\n  c = 0 -> if reset then 0 else pre(c) + 1;\n  --%PROPERTY c >= 0;\ntel\n"
    levs = extract_skeleton(lus, "counter.lus")
    _assert_disjoint_invariants(levs, len(lus.splitlines()))
    assert len(levs) >= 2, levs

    # 2. INTERLIS & Norwegian SOSI (.ili/.itf/.xtf/.sos, #1263)
    ili = "INTERLIS 2.3;\nMODEL Roads (en) AT \"http://example.org\" VERSION \"2026-01-01\" =\n  TOPIC Network =\n    CLASS Segment =\n      Name : TEXT*80;\n    END Segment;\n  END Network;\nEND Roads.\n"
    ievs = extract_skeleton(ili, "roads.ili")
    _assert_disjoint_invariants(ievs, len(ili.splitlines()))
    assert len(ievs) >= 3, ievs

    # 3. NIST Speech Diarization / ASR Evaluation (.rttm/.stm/.ctm, #1264)
    rt = "SPEAKER file1 1 0.50 1.25 <NA> <NA> spk1 <NA> <NA>\nSPEAKER file1 1 2.00 3.10 <NA> <NA> spk2 <NA> <NA>\n"
    revs = extract_skeleton(rt, "ref.rttm")
    _assert_disjoint_invariants(revs, len(rt.splitlines()))
    assert len(revs) >= 2, revs

    # 4. Apertium Lexical Selection, HFST pmscript & UMR/DRS/NIF (.lrx/.t4x, #1265)
    lrx = "<rules>\n  <rule weight=\"1.0\" c=\"pick bank\">\n    <match lemma=\"bank\"/>\n  </rule>\n</rules>\n"
    aevs = extract_skeleton(lrx, "rules.lrx")
    _assert_disjoint_invariants(aevs, len(lrx.splitlines()))
    assert len(aevs) >= 2, aevs

    # 5. Formal B-Method XML & HSAIL/SAIR IR (.bxml/.hsail, #1266)
    hs = "module &demo:1:0:$full:$large:$default;\nkernel &vec_add(kernarg_u64 %a) {\n  ret;\n};\n"
    hevs = extract_skeleton(hs, "kernel.hsail")
    _assert_disjoint_invariants(hevs, len(hs.splitlines()))
    assert len(hevs) >= 2, hevs


def test_cpp_namespace_macro_scope_heal31() -> None:
    src = (
        "namespace boost { namespace stl_interfaces { BOOST_STL_INTERFACES_NAMESPACE_V1 {\n"
        "    template<typename D>\n"
        "    struct sequence_container_interface {\n"
        "        bool empty() const noexcept { return true; }\n"
        "        int size() const noexcept { return 0; }\n"
        "    };\n"
        "}}}\n"
    )
    evs = extract_skeleton(src, "seq.hpp")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any("sequence_container_interface" in i for i in ids), ids
    assert any("empty" in i for i in ids), ids
    assert any("size" in i for i in ids), ids
    assert not any(e.kind == "const" and (e.end_line - e.start_line + 1) >= 5 for e in evs), evs


def test_tier257_extractors() -> None:
    # 1. NMR Structural Biology CYANA/Bruker (.upl/.acqus, #1267)
    nm = "##TITLE= Parameter file\n##$BF1= 600.13\n##$SW= 12.0\n"
    nevs = extract_skeleton(nm, "sample.acqus")
    _assert_disjoint_invariants(nevs, len(nm.splitlines()))
    assert len(nevs) >= 3, nevs

    # 2. Geoscience WITSML/GSLIB/Hydrology (.witsml/.rpt, #1268)
    wt = "<wells>\n  <well uid=\"W-01\">\n    <wellbore uid=\"WB-1\"/>\n  </well>\n</wells>\n"
    wevs = extract_skeleton(wt, "well.witsml")
    _assert_disjoint_invariants(wevs, len(wt.splitlines()))
    assert len(wevs) >= 3, wevs

    # 3. Minor Planet Center ADES Astrometry (.ades/.rwo, #1269)
    ad = "<ades version=\"2017\">\n  <obsBlock>\n    <obsContext/>\n    <obsData/>\n  </obsBlock>\n</ades>\n"
    aevs = extract_skeleton(ad, "obs.ades")
    _assert_disjoint_invariants(aevs, len(ad.splitlines()))
    assert len(aevs) >= 3, aevs

    # 4. GNSS Troposphere, CDO Grids & XRD (.trop/.cdo/.xy, #1270)
    cd = "gridtype = lonlat\nxsize = 360\nysize = 180\n"
    cevs = extract_skeleton(cd, "grid.cdo")
    _assert_disjoint_invariants(cevs, len(cd.splitlines()))
    assert len(cevs) >= 3, cevs

    # 5. CLI & Scientific Tool RC Configs (.ackrc/.sqliterc, #1271)
    ak = "--ignore-dir=vendor\n--type-set=lus:ext:lus\n"
    kevs = extract_skeleton(ak, ".ackrc")
    _assert_disjoint_invariants(kevs, len(ak.splitlines()))
    assert len(kevs) >= 2, kevs
    sq = ".headers on\n.mode column\n"
    sevs = extract_skeleton(sq, ".sqliterc")
    _assert_disjoint_invariants(sevs, len(sq.splitlines()))
    assert len(sevs) >= 2, sevs


def test_tier258_extractors() -> None:
    # 1. Population Genetics IMPUTE2/BEAGLE (.beagle/.sample, #1272)
    sm = "ID_1 ID_2 missing\n0 0 0\nFAM1 IND1 0.01\n"
    sevs = extract_skeleton(sm, "pop.sample")
    _assert_disjoint_invariants(sevs, len(sm.splitlines()))
    assert len(sevs) >= 2, sevs

    # 2. Formal Verification Sally/MCMT/Electrum (.sally/.mcmt, #1273)
    sa = "(define-state-type S ((x Int)))\n(define-transition-system T S (= x 0) (= next.x (+ x 1)))\n(query T (>= x 0))\n"
    saevs = extract_skeleton(sa, "sys.sally")
    _assert_disjoint_invariants(saevs, len(sa.splitlines()))
    assert len(saevs) >= 3, saevs

    # 3. NLP CoNLL-2012/CCGbank/ARPAbet (.conll12/.parg, #1274)
    cn = "#begin document (bc/00/doc1); part 000\nbc 0 0 Hello\n#end document\n"
    cevs = extract_skeleton(cn, "doc.conll12")
    _assert_disjoint_invariants(cevs, len(cn.splitlines()))
    assert len(cevs) >= 1, cevs

    # 4. Debian & R Environment RC (.quiltrc/.Renviron, #1275)
    re_txt = "R_LIBS_USER=~/R/lib\nOMP_NUM_THREADS=4\n"
    revs = extract_skeleton(re_txt, ".Renviron")
    _assert_disjoint_invariants(revs, len(re_txt.splitlines()))
    assert len(revs) >= 2, revs

    # 5. MetricsQL/NRQL & VAX/SPC700 ASM (.nrql/.spc700, #1276)
    nq = "SELECT average(duration) FROM Transaction\nWHERE appName = 'api'\nFACET name TIMESERIES\n"
    nevs = extract_skeleton(nq, "q.nrql")
    _assert_disjoint_invariants(nevs, len(nq.splitlines()))
    assert len(nevs) >= 3, nevs


def test_tier259_extractors() -> None:
    # 1. C/C++/Verilog LSP & Debugger RC (.ccls/.ctags, #1277)
    cc = "clang++\n%cpp -std=c++20\n-Iinclude\n-DDEBUG=1\n"
    cevs = extract_skeleton(cc, ".ccls")
    _assert_disjoint_invariants(cevs, len(cc.splitlines()))
    assert len(cevs) >= 3, cevs

    # 2. GenBank Flat & EMBL XML (.gbf/.emblxml, #1278)
    gb = "LOCUS       SCU49845 5028 bp DNA\nDEFINITION  Saccharomyces cerevisiae\nFEATURES    Location/Qualifiers\nORIGIN\n  1 gatcctccat\n"
    gevs = extract_skeleton(gb, "seq.gbf")
    _assert_disjoint_invariants(gevs, len(gb.splitlines()))
    assert len(gevs) >= 3, gevs

    # 3. HPC Nek5000 Spectral CFD & PVTM (.nek5000/.pvtm, #1279)
    nk = "filetemplate: eddy_uv%01d.f%05d\nfirsttimestep: 1\nnumtimesteps: 100\n"
    nevs = extract_skeleton(nk, "run.nek5000")
    _assert_disjoint_invariants(nevs, len(nk.splitlines()))
    assert len(nevs) >= 3, nevs

    # 4. RF CITIfile & CMU BAP IR (.citifile/.bap, #1280)
    ci = "CITIFILE A.01.00\nNAME DATA\nVAR FREQ MAG 201\nBEGIN\n0.1,0.2\nEND\n"
    cievs = extract_skeleton(ci, "s2p.citifile")
    _assert_disjoint_invariants(cievs, len(ci.splitlines()))
    assert len(cievs) >= 4, cievs

    # 5. Vowpal Wabbit, CoNLL-2000 & DAISY XML (.vowpal/.daisy, #1281)
    dy = "<dtbook>\n  <book>\n    <bodymatter>\n      <level1 id=\"ch1\"><h1 id=\"t1\">Intro</h1></level1>\n    </bodymatter>\n  </book>\n</dtbook>\n"
    devs = extract_skeleton(dy, "book.daisy")
    _assert_disjoint_invariants(devs, len(dy.splitlines()))
    assert len(devs) >= 3, devs


def test_go_indented_top_level_methods_heal32() -> None:
    src = (
        "package config\n\n"
        "type Volume struct {\n"
        "    Name string\n"
        "}\n"
        "        func (v *Volume) GetName() string {\n"
        "            return v.Name\n"
        "        }\n"
        "        func (v *Volume) FullPath() string {\n"
        "            return \"/\" + v.Name\n"
        "        }\n"
    )
    evs = extract_skeleton(src, "volume.go")
    _assert_disjoint_invariants(evs, len(src.splitlines()))
    ids = [e.event_id for e in evs]
    assert any(i.endswith("::Volume.GetName") for i in ids), ids
    assert any(i.endswith("::Volume.FullPath") for i in ids), ids


def test_tier260_extractors() -> None:
    # 1. Neuroimaging FreeSurfer ROI & AFNI HEAD (.label/.head, #1282)
    fs = "#!ascii label  , from subject fsaverage\n2\n100 -12.3 -88.1 2.4 0.0\n"
    fevs = extract_skeleton(fs, "v1.label")
    _assert_disjoint_invariants(fevs, len(fs.splitlines()))
    assert len(fevs) >= 2, fevs
    af = "type = string-attribute\nname = HISTORY_NOTE\ncount = 42\n"
    aevs = extract_skeleton(af, "brain+orig.HEAD")
    _assert_disjoint_invariants(aevs, len(af.splitlines()))
    assert len(aevs) >= 2, aevs

    # 2. Astrophysics AAS MRT & XSPEC (.mrt/.xspec, #1283)
    mr = "Title: Gaia DR3 Exoplanet Hosts\nAuthors: Doe et al.\nByte-by-byte Description of file: cat.mrt\n"
    mevs = extract_skeleton(mr, "cat.mrt")
    _assert_disjoint_invariants(mevs, len(mr.splitlines()))
    assert len(mevs) >= 3, mevs

    # 3. Universal .ignore & Version Pin Dotfiles (.ignore/.pyenv-version, #1284)
    ig = "build/\n*.min.js\n!dist/keep.js\n"
    ievs = extract_skeleton(ig, ".ignore")
    _assert_disjoint_invariants(ievs, len(ig.splitlines()))
    assert len(ievs) >= 3, ievs

    # 4. Metagenomics SILVA Taxonomy & Formal Spec (.tax/.frama, #1285)
    tx = "SEQ001\tBacteria;Proteobacteria;\nSEQ002\tArchaea;Euryarchaeota;\n"
    tevs = extract_skeleton(tx, "silva.tax")
    _assert_disjoint_invariants(tevs, len(tx.splitlines()))
    assert len(tevs) >= 1, tevs

    # 5. Cscope/Etags/RuboCop-Todo & Compiler Flags (.compile_flags, #1286)
    cf = "-std=c++20\n-Iinclude\n-Wall\n"
    cevs = extract_skeleton(cf, ".compile_flags")
    _assert_disjoint_invariants(cevs, len(cf.splitlines()))
    assert len(cevs) >= 2, cevs






















































































