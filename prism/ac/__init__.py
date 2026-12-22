"""Prism acceptance criteria. Parse laws, compile records and retain prior behavior."""
from .syntax import Law, combine, parse
from .compiler import compile_release, decode, evaluate, formula, observations, score, serial, series
from .continuation import continue_from, extend
from .learning import learn, replay
from .evidence import (
    assess, diff_releases, missing_invariants, output_invariants, probe_empty_space, rule_compression,
)

__all__ = [
    "Law", "assess", "combine", "compile_release", "continue_from", "decode", "diff_releases",
    "evaluate", "extend", "formula", "learn", "missing_invariants", "observations",
    "output_invariants", "parse", "probe_empty_space", "replay", "rule_compression", "score",
    "serial", "series",
]
