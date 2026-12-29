"""Prism acceptance criteria. Parse laws, compile records and retain prior behavior."""
from .syntax import Law, combine, parse, parse_domains
from .compiler import compile_release, decode, evaluate, formula, observations, score, serial, series
from .continuation import continue_from, extend
from .learning import learn, replay
from .evidence import (
    assess, diff_releases, missing_invariants, output_invariants, probe_empty_space, rule_compression,
)
from .codegen import SUPPORTED_LANGUAGES, emit_code
from .doctor import axis_sensitivity, diagnose_ac, format_doctor_report
from .hindsight import (
    BUILTIN_SCARS,
    advise_ac,
    format_harvest_report,
    harvest_patterns,
    load_ledger,
    record_scar,
    verify_scar,
)
from .blueprint import (
    TOPOLOGIES,
    blueprint_from_python,
    blueprint_from_topology,
)
from .atlas import (
    AC_CONCEPTS,
    EXPLAIN_CATEGORIES,
    HEALTH_BINS,
    LENS_GUIDE,
    SHAPE_BINS,
    build_ac_map,
    explain_ac_concept,
    explain_term,
    format_ac_explain,
    format_ac_map,
    format_advise_spotlight,
    format_doctor_spotlight,
    format_explain,
    format_map_report,
    list_concepts,
    map_ac,
)

__all__ = [
    "AC_CONCEPTS", "BUILTIN_SCARS", "EXPLAIN_CATEGORIES", "HEALTH_BINS", "LENS_GUIDE",
    "Law", "SHAPE_BINS", "SUPPORTED_LANGUAGES", "TOPOLOGIES", "advise_ac", "assess",
    "axis_sensitivity", "blueprint_from_python", "blueprint_from_topology", "build_ac_map",
    "combine", "compile_release", "continue_from", "decode", "diagnose_ac", "diff_releases",
    "emit_code", "evaluate", "explain_ac_concept", "explain_term", "extend",
    "format_ac_explain", "format_ac_map", "format_advise_spotlight", "format_doctor_report",
    "format_doctor_spotlight", "format_explain", "format_harvest_report", "format_map_report",
    "formula", "harvest_patterns", "learn", "list_concepts", "load_ledger", "map_ac",
    "missing_invariants", "observations", "output_invariants", "parse", "parse_domains",
    "probe_empty_space", "record_scar", "replay", "rule_compression", "score", "serial",
    "series", "verify_scar",
]
