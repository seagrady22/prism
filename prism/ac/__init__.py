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

__all__ = [
    "Law", "SUPPORTED_LANGUAGES", "assess", "axis_sensitivity", "combine", "compile_release",
    "continue_from", "decode", "diagnose_ac", "diff_releases", "emit_code", "evaluate", "extend",
    "format_doctor_report", "formula", "learn", "missing_invariants", "observations",
    "output_invariants", "parse", "parse_domains", "probe_empty_space", "replay",
    "rule_compression", "score", "serial", "series",
]
