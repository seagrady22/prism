"""Tail-free ReDoS guard: compiled-constant use sites and the widened provably-linear shape.

A nested quantifier only backtracks catastrophically when something *after* the repeated
group can fail. For a pattern with no such continuation ``redos_nested_quantifier`` has
three outcomes, graded by how complete the evidence is:

* silent     - the pattern is passed straight to an unanchored ``re`` function, so the
               only use is the call itself and the linearity proof is complete;
* low/latent - the pattern is compiled into a private module or class constant whose
               every use in the file is unanchored. Other files can still reach the
               constant, so the finding stays visible, at low severity;
* high       - everything else: a failing continuation, ``fullmatch``, a use the file
               does not show, or a shape that is not provably linear.

The decision is made in ``scan_python_defects`` after either scan engine has run, so the
native and the pure-Python engine give the same answer by construction.
"""
from __future__ import annotations

import gc
import os
import random
import re
import time

import pytest

from prism.defects import scan_python_defects
from prism.guard_tallies import PRISM_GUARD_RULES, GuardLedger, audit_prism_guard_rules

BULLETS = r"^\s*(?:[-*+•‣]+\s*)+"
ASCII_BULLETS = r"^\s*(?:[-*]+\s*)+"


def _redos(src: str, path: str = "pkg/outline.py", **kwargs) -> list[dict]:
    found = scan_python_defects({path: src}, max_findings=200, **kwargs)
    return [f for f in found if f["scar_type"] == "redos_nested_quantifier"]


def _module(pattern: str, body: str, *, name: str = "_BULLET_RX", extra_args: str = "") -> str:
    """A module that binds ``name = re.compile(r"<pattern>"<extra_args>)`` followed by ``body``."""
    return 'import re\n\n' + name + ' = re.compile(r"' + pattern + '"' + extra_args + ")\n\n" + body


_STRIP = "def strip_bullets(text):\n    return _BULLET_RX.sub('', text)\n"


# ---------------------------------------------------------------- the false positive


def _assert_latent(src: str, label: str = "") -> dict:
    hits = _redos(src)
    assert len(hits) == 1, f"{label}: expected exactly one latent finding, got {hits}"
    assert hits[0]["severity"] == "low", label
    assert "latent" in hits[0]["detail"], label
    assert "guard disqualified" not in hits[0]["detail"], label
    return hits[0]


def test_private_compiled_constant_used_only_with_sub_is_latent_not_high() -> None:
    """Module-level ``_RX = re.compile(<tail-free>)`` whose only use is ``_RX.sub`` is no longer high."""
    src = _module(BULLETS, _STRIP)
    hit = _assert_latent(src)
    assert hit["line"] == 3
    assert ".sub" in hit["detail"] and "fullmatch" in hit["detail"]
    # It is the only thing the scanner says about the file, and nothing in it is high.
    everything = scan_python_defects({"pkg/outline.py": src})
    assert [f["severity"] for f in everything] == ["low"]


LATENT_COMPILED = {
    "every_unanchored_method": _module(
        ASCII_BULLETS,
        "def use(text):\n"
        "    a = _BULLET_RX.sub('', text)\n"
        "    b = _BULLET_RX.subn('', text, count=1)\n"
        "    c = _BULLET_RX.search(text)\n"
        "    d = _BULLET_RX.match(text, 0, 80)\n"
        "    e = _BULLET_RX.findall(text)\n"
        "    f = list(_BULLET_RX.finditer(text))\n"
        "    g = _BULLET_RX.split(text)\n"
        "    return a, b, c, d, e, f, g\n",
    ),
    "class_level_constant_via_self_cls_and_class_name": (
        "import re\n\n"
        "class Normalizer:\n"
        '    _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n\n'
        "    def strip(self, text):\n"
        "        return self._MARKS.sub('', text)\n\n"
        "    @classmethod\n"
        "    def has_marks(cls, text):\n"
        "        return cls._MARKS.match(text) is not None\n\n"
        "def marks_of(text):\n"
        "    return Normalizer._MARKS.search(text)\n"
    ),
    "annotated_binding": (
        "import re\n\n"
        '_BULLET_RX: re.Pattern[str] = re.compile(r"' + ASCII_BULLETS + '")\n\n' + _STRIP
    ),
    "harmless_flags_positional": _module(ASCII_BULLETS, _STRIP, extra_args=", re.IGNORECASE"),
    "harmless_flags_keyword": _module(ASCII_BULLETS, _STRIP, extra_args=", flags=re.I | re.S | re.ASCII"),
    "string_start_anchor_survives_multiline": _module(r"\A\s*(?:[-*]+\s*)+", _STRIP, extra_args=", re.MULTILINE"),
    "narrow_single_atom_shape": _module(r"([._-]{2,})+", "def squeeze(name):\n    return _BULLET_RX.sub('-', name)\n"),
    "no_prefix_first_atom_then_optional": _module(r"(?:\w+\s*)+", "def words(text):\n    return _BULLET_RX.search(text)\n"),
    "all_optional_branch": _module(r"(?:\s*,?\s*)*", "def commas(text):\n    return _BULLET_RX.split(text)\n"),
    "alternation_of_first_atom_then_optional_branches": _module(r"^\s*(?:[-*]+\s*|\d+[.)]?\s*)+", _STRIP),
    "fixed_width_prefix_needs_no_anchor": _module(r"#{2}(?:[-*]+\s*)+", _STRIP),
    "lazy_quantifiers": _module(r"^\s*?(?:[-*]+?\s*?)+?", _STRIP),
    "used_inside_lambda_and_comprehension": _module(
        ASCII_BULLETS,
        "clean = lambda text: _BULLET_RX.sub('', text)\n"
        "def all_clean(lines):\n"
        "    return [_BULLET_RX.sub('', ln) for ln in lines]\n",
    ),
    "unrelated_literal_getattr_does_not_block": _module(
        ASCII_BULLETS,
        "def strip_bullets(text):\n"
        "    return getattr(text, 'strip')() and _BULLET_RX.sub('', text)\n",
    ),
    "explicit_zero_flags": _module(ASCII_BULLETS, _STRIP, extra_args=", 0"),
    "explicit_noflag": _module(ASCII_BULLETS, _STRIP, extra_args=", flags=re.NOFLAG"),
    "mentioned_only_in_a_docstring": _module(
        ASCII_BULLETS,
        "def strip_bullets(text):\n"
        '    """Drop the leading bullets matched by _BULLET_RX."""\n'
        "    return _BULLET_RX.sub('', text)\n",
    ),
}


@pytest.mark.parametrize("name", sorted(LATENT_COMPILED))
def test_tailfree_compiled_constants_with_only_unanchored_uses_are_latent(name: str) -> None:
    _assert_latent(LATENT_COMPILED[name], name)


def test_constants_in_one_file_are_judged_independently() -> None:
    src = (
        "import re\n"
        '_MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        '_TRAIL = re.compile(r"(?:\\s+[-*]*)+")\n'
        '_STRICT = re.compile(r"' + ASCII_BULLETS + '$")\n'
        "def clean(text):\n"
        "    return _STRICT.sub('', _MARKS.sub('', text))\n"
        "def trailing(text):\n"
        "    return _TRAIL.fullmatch(text)\n"
    )
    by_line = {h["line"]: h["severity"] for h in _redos(src)}
    assert by_line == {2: "low", 3: "high", 4: "high"}


CLEAN_DIRECT = {
    "sub_prefix_then_group": 'import re\ndef f(s):\n    return re.sub(r"' + BULLETS + '", "", s)\n',
    "match_first_atom_then_optional": 'import re\ndef f(s):\n    return re.match(r"(?:\\w+\\s*)+", s)\n',
    "findall_harmless_flags": 'import re\ndef f(s):\n    return re.findall(r"' + ASCII_BULLETS + '", s, re.I)\n',
    "sub_keyword_flags": 'import re\ndef f(s):\n    return re.sub(r"' + ASCII_BULLETS + '", "", s, count=1, flags=re.S)\n',
    "split_first_atom_then_optional": 'import re\ndef f(s):\n    return re.split(r"(?:,+\\s*)+", s)\n',
    "positional_flags_slot_harmless": 'import re\ndef f(s):\n    return re.sub(r"' + ASCII_BULLETS + '", "", s, 0, re.I)\n',
    "multiline_without_a_sliding_prefix": 'import re\ndef f(s):\n    return re.sub(r"^(?:[-*]+[ \\t]*)+", "", s, flags=re.M)\n',
}


@pytest.mark.parametrize("name", sorted(CLEAN_DIRECT))
def test_widened_shape_is_clean_in_direct_unanchored_calls(name: str) -> None:
    assert _redos(CLEAN_DIRECT[name]) == [], name


# ---------------------------------------------------------------- still dangerous: reported


def _assert_reported(src: str, label: str) -> None:
    hits = _redos(src)
    assert len(hits) == 1, f"{label}: expected exactly one finding, got {hits}"
    assert hits[0]["severity"] == "high", label
    assert "nested unbounded quantifiers" in hits[0]["detail"], label


FAILING_CONTINUATION = {
    "dollar_appended": _module(BULLETS + "$", _STRIP),
    "trailing_literal": _module(BULLETS + "x", _STRIP),
    "trailing_end_of_string_assertion": _module(BULLETS + r"\Z", _STRIP),
    "trailing_word_boundary": _module(BULLETS + r"\b", _STRIP),
    "trailing_lookahead": _module(BULLETS + r"(?=\S)", _STRIP),
    "trailing_optional_atom": _module(BULLETS + r"\.?", _STRIP),
    "used_with_fullmatch": _module(BULLETS, "def is_all_bullets(text):\n    return _BULLET_RX.fullmatch(text)\n"),
    "mixed_sub_and_fullmatch": _module(
        BULLETS, _STRIP + "def is_all_bullets(text):\n    return _BULLET_RX.fullmatch(text) is not None\n"
    ),
    "direct_fullmatch_call": 'import re\ndef f(s):\n    return re.fullmatch(r"' + BULLETS + '", s)\n',
}


@pytest.mark.parametrize("name", sorted(FAILING_CONTINUATION))
def test_failing_continuation_or_fullmatch_is_still_reported(name: str) -> None:
    _assert_reported(FAILING_CONTINUATION[name], name)


ESCAPES_FILE_VIEW = {
    "passed_as_argument": _module(BULLETS, _STRIP + "def register(registry):\n    registry.add(_BULLET_RX)\n"),
    "returned": _module(BULLETS, _STRIP + "def current_rx():\n    return _BULLET_RX\n"),
    "listed_in_dunder_all": _module(BULLETS, _STRIP + "__all__ = ['strip_bullets', '_BULLET_RX']\n"),
    "rebound_at_module_level": _module(BULLETS, _STRIP + "_BULLET_RX = re.compile('x')\n"),
    "rebound_through_global_statement": _module(
        BULLETS, _STRIP + "def reset():\n    global _BULLET_RX\n    _BULLET_RX = None\n"
    ),
    "pattern_text_read": _module(BULLETS, _STRIP + "_STRICT = re.compile(_BULLET_RX.pattern + '$')\n"),
    "aliased": _module(BULLETS, _STRIP + "def check(text):\n    rx = _BULLET_RX\n    return rx.fullmatch(text)\n"),
    "stored_in_container": _module(BULLETS, _STRIP + "_RULES = (_BULLET_RX,)\n"),
    "bound_method_reference": _module(BULLETS, "strip_bullets = _BULLET_RX.sub\n"),
    "unknown_method": _module(BULLETS, "def scan(text):\n    return _BULLET_RX.scanner(text)\n"),
    "public_name": _module(BULLETS, "def strip_bullets(text):\n    return BULLET_RX.sub('', text)\n", name="BULLET_RX"),
    "double_underscore_name": _module(
        BULLETS, "def strip_bullets(text):\n    return __BULLET_RX.sub('', text)\n", name="__BULLET_RX"
    ),
    "never_used_in_file": _module(BULLETS, "def noop(text):\n    return text\n"),
    "conditionally_bound": (
        "import re, sys\n"
        "if sys.version_info >= (3, 11):\n"
        '    _BULLET_RX = re.compile(r"' + BULLETS + '")\n'
        "else:\n"
        "    _BULLET_RX = None\n" + _STRIP
    ),
    "function_local_binding": (
        'import re\ndef strip_bullets(text):\n    rx = re.compile(r"' + BULLETS + '")\n    return rx.sub("", text)\n'
    ),
    "tuple_target": (
        'import re\n_BULLET_RX, _OTHER = re.compile(r"' + BULLETS + '"), 1\n' + _STRIP
    ),
    "chained_targets": 'import re\n_BULLET_RX = _ALIAS = re.compile(r"' + BULLETS + '")\n' + _STRIP,
    "shadowed_by_parameter": _module(BULLETS, "def strip_bullets(_BULLET_RX, text):\n    return _BULLET_RX.sub('', text)\n"),
    "deleted": _module(BULLETS, _STRIP + "def drop():\n    global _BULLET_RX\n    del _BULLET_RX\n"),
    "same_attribute_bound_in_two_classes": (
        "import re\n"
        "class A:\n"
        '    _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        "    def strip(self, text):\n"
        "        return self._MARKS.sub('', text)\n"
        "class B(A):\n"
        "    _MARKS = None\n"
    ),
    "instance_attribute_override": (
        "import re\n"
        "class A:\n"
        '    _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        "    def __init__(self, strict):\n"
        "        if strict:\n"
        "            self._MARKS = None\n"
        "    def strip(self, text):\n"
        "        return self._MARKS.sub('', text)\n"
    ),
    "class_attribute_used_with_fullmatch_elsewhere": (
        "import re\n"
        "class A:\n"
        '    _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        "    def strip(self, text):\n"
        "        return self._MARKS.sub('', text)\n"
        "def only_bullets(obj, text):\n"
        "    return obj._MARKS.fullmatch(text)\n"
    ),
    "named_inside_a_string": _module(BULLETS, _STRIP + "def check(text):\n    return eval('_BULLET_RX.fullmatch(text)')\n"),
    "named_inside_a_patch_target": _module(
        BULLETS, _STRIP + "def swap(patch):\n    return patch('pkg.outline._BULLET_RX', None)\n"
    ),
    "dynamic_getattr": (
        "import re\n"
        "class A:\n"
        '    _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        "    def strip(self, text):\n"
        "        return self._MARKS.sub('', text)\n"
        "    def check(self, kind, text):\n"
        "        return getattr(self, '_' + kind).fullmatch(text)\n"
    ),
    "globals_lookup": _module(BULLETS, _STRIP + "def check(name, text):\n    return globals()[name].fullmatch(text)\n"),
    "module_dict_lookup": _module(
        BULLETS, _STRIP + "import sys\ndef check(name, text):\n    return sys.modules[__name__].__dict__[name].fullmatch(text)\n"
    ),
    "wildcard_import_may_rebind": "from helpers import *\n" + _module(BULLETS, _STRIP),
    "re_is_not_the_stdlib_module": (
        'import regex as re\n\n_BULLET_RX = re.compile(r"' + BULLETS + '")\n\n' + _STRIP
    ),
    "regex_module_compile": (
        'import regex\n\n_BULLET_RX = regex.compile(r"' + BULLETS + '")\n\n' + _STRIP
    ),
    "compile_arguments_splatted": _module(BULLETS, _STRIP, extra_args=", **OPTIONS"),
    "receiver_chosen_by_a_conditional": _module(
        BULLETS, _STRIP + "def check(text, other):\n    return (_BULLET_RX if text else other).fullmatch(text)\n"
    ),
    "walrus_alias": _module(BULLETS, _STRIP + "def check(text):\n    return (rx := _BULLET_RX).fullmatch(text)\n"),
    "default_argument": _module(BULLETS, _STRIP + "def check(text, rx=_BULLET_RX):\n    return rx.fullmatch(text)\n"),
    "handed_to_a_module_level_re_function": _module(
        BULLETS, "def strip_bullets(text):\n    return re.fullmatch(_BULLET_RX, text)\n"
    ),
    "bound_method_called_indirectly": _module(
        BULLETS, "def strip_bullets(text):\n    return _BULLET_RX.sub.__call__('', text)\n"
    ),
    "keyword_argument_of_the_same_name": (
        "import re\n"
        "class Cfg:\n"
        '    _marks = re.compile(r"' + ASCII_BULLETS + '")\n'
        "    def strip(self, text):\n"
        "        return self._marks.sub('', text)\n"
        "def make(rx):\n"
        "    return Cfg(_marks=rx)\n"
    ),
    "captured_by_a_match_pattern": _module(
        BULLETS,
        _STRIP + "def check(obj, text):\n    match obj:\n        case _BULLET_RX:\n            return _BULLET_RX.fullmatch(text)\n",
    ),
    "named_inside_a_real_string_argument": _module(
        BULLETS, _STRIP + "def describe(log):\n    log.info('using _BULLET_RX to strip')\n"
    ),
    "class_defined_inside_a_function": (
        "import re\n"
        "def build():\n"
        "    class Normalizer:\n"
        '        _MARKS = re.compile(r"' + ASCII_BULLETS + '")\n'
        "        def strip(self, text):\n"
        "            return self._MARKS.sub('', text)\n"
        "    return Normalizer\n"
    ),
}


@pytest.mark.parametrize("name", sorted(ESCAPES_FILE_VIEW))
def test_compiled_constant_that_escapes_the_file_view_is_still_reported(name: str) -> None:
    _assert_reported(ESCAPES_FILE_VIEW[name], name)


UNSAFE_FLAGS = {
    "multiline_makes_caret_match_every_line": _module(BULLETS, _STRIP, extra_args=", re.MULTILINE"),
    "multiline_short_name_in_union": _module(BULLETS, _STRIP, extra_args=", re.I | re.M"),
    "verbose_changes_tokenization": _module(BULLETS, _STRIP, extra_args=", re.VERBOSE"),
    "flags_from_a_variable": _module(BULLETS, _STRIP, extra_args=", FLAGS"),
    "flags_keyword_from_a_call": _module(BULLETS, _STRIP, extra_args=", flags=pick_flags()"),
    "bare_flag_name": _module(BULLETS, _STRIP, extra_args=", IGNORECASE"),
    "direct_call_multiline": 'import re\ndef f(s):\n    return re.sub(r"' + BULLETS + '", "", s, flags=re.M)\n',
    "direct_call_positional_flags_slot_multiline": 'import re\ndef f(s):\n    return re.sub(r"' + BULLETS + '", "", s, 0, re.M)\n',
    "direct_call_flags_given_twice": 'import re\ndef f(s):\n    return re.search(r"' + BULLETS + '", s, re.I, flags=re.I)\n',
    "direct_call_integer_flags": 'import re\ndef f(s):\n    return re.search(r"' + BULLETS + '", s, 8)\n',
    "direct_call_flag_through_regexflag": 'import re\ndef f(s):\n    return re.search(r"' + BULLETS + '", s, re.RegexFlag.IGNORECASE)\n',
    "direct_call_positional_flags_variable": 'import re\ndef f(s, fl):\n    return re.search(r"' + BULLETS + '", s, fl)\n',
    "direct_call_starred_arguments": 'import re\ndef f(s, extra):\n    return re.sub(r"' + BULLETS + '", "", s, *extra)\n',
    "direct_call_unknown_keyword": 'import re\ndef f(s):\n    return re.search(r"' + BULLETS + '", s, partial=True)\n',
    "inline_multiline_flag": 'import re\ndef f(s):\n    return re.sub(r"(?m)' + BULLETS + '", "", s)\n',
    "inline_verbose_flag": 'import re\ndef f(s):\n    return re.sub(r"(?x)' + BULLETS + '", "", s)\n',
}


@pytest.mark.parametrize("name", sorted(UNSAFE_FLAGS))
def test_flags_that_break_the_linearity_argument_keep_the_finding(name: str) -> None:
    _assert_reported(UNSAFE_FLAGS[name], name)


def _direct_sub(pattern: str, func: str = "sub", module: str = "re") -> str:
    args = '"", s' if func in ("sub", "subn") else "s"
    return "import " + module + "\ndef f(s):\n    return " + module + "." + func + '(r"' + pattern + '", ' + args + ")\n"


# Shapes that are tail-free but NOT provably linear. Each was measured super-linear
# (quadratic or worse) or cannot be classified, so the finding stays.
UNPROVEN_SHAPES = {
    "unanchored_variable_width_prefix": _direct_sub(r"\s*(?:[-*]+\s*)+"),
    "two_variable_width_prefix_atoms": _direct_sub(r"^\s*\d*(?:[-*]+\s*)+"),
    "optional_atom_before_the_mandatory_one": _direct_sub(r"(?:\s*[-*]+)+"),
    "two_mandatory_atoms_in_branch": _direct_sub(r"(?:[\w.]+\.)+"),
    "nested_group_in_branch": _direct_sub(r"^\s*(?:(?:[-*])+\s*)+"),
    "lookahead_in_branch": _direct_sub(r"^\s*(?:[-*]+(?=\s)\s*)+"),
    "group_in_prefix": _direct_sub(r"^(?:\s)*(?:[-*]+\s*)+"),
    "word_boundary_in_prefix": _direct_sub(r"^\b\s*(?:[-*]+\s*)+"),
    "outer_minimum_of_two": _direct_sub(r"^\s*(?:[-*]+\s*){2,}"),
    "top_level_alternation": _direct_sub(r"x|^\s*(?:[-*]+\s*)+"),
    "wrapped_in_an_outer_group": _direct_sub(r"(?:^\s*(?:[-*]+\s*)+)"),
    "first_atom_minimum_over_the_cap": _direct_sub(r"^\s*(?:[-*]{100,}\s*)+"),
    "fixed_prefix_width_over_the_cap": _direct_sub(r"#{100}(?:[-*]+\s*)+"),
    "widened_shape_through_the_regex_module": _direct_sub(ASCII_BULLETS, module="regex"),
}


@pytest.mark.parametrize("name", sorted(UNPROVEN_SHAPES))
def test_shapes_without_a_linearity_argument_keep_the_finding(name: str) -> None:
    _assert_reported(UNPROVEN_SHAPES[name], name)


def test_existing_true_positive_fixtures_are_unchanged() -> None:
    """The pre-existing ReDoS true positives keep firing exactly as before."""
    lexer = {
        "parsers/lexer.py": (
            "import re\n"
            "BAD1 = re.compile(r'^(a+)+$')\n"
            "BAD2 = re.compile(r'(\\w+\\s*)+')\n"
            "BAD3 = re.search(r'(.+)*end', 'x')\n"
        )
    }
    hits = [f for f in scan_python_defects(lexer) if f["scar_type"] == "redos_nested_quantifier"]
    assert [h["line"] for h in hits] == [2, 3, 4]
    assert {h["severity"] for h in hits} == {"high"}

    still_unsafe = {
        "region.py": "import re\nBAD = re.compile(r'([a-z-]+-)+[0-9]+')\n",
        "fullmatch_same_pattern.py": "import re\ndef f(s): return re.fullmatch(r'([._-]{2,})+', s)\n",
        "compile_same_pattern.py": "import re\nPAT = re.compile(r'([._-]{2,})+')\n",
        "trailing_anchor_dollar.py": "import re\ndef f(s): return re.sub(r'([._-]{2,})+$', '-', s)\n",
        "trailing_literal.py": "import re\ndef f(s): return re.sub(r'([._-]{2,})+x', '-', s)\n",
        "outer_min_ge_2.py": "import re\ndef f(s): return re.sub(r'(a+){20,}', '-', s)\n",
        "nested_group_with_inner_tail.py": "import re\ndef f(s): return re.sub(r'((a+)+b)+', '-', s)\n",
        "fullmatch_keyword_pattern.py": "import re\ndef f(s): return re.fullmatch(pattern=r'(a+)+', string=s)\n",
        "compile_keyword_pattern.py": "import re\nPAT = re.compile(pattern=r'(a+)+')\n",
    }
    hits = [f for f in scan_python_defects(still_unsafe) if f["scar_type"] == "redos_nested_quantifier"]
    assert {h["file"] for h in hits} == set(still_unsafe)
    assert {h["severity"] for h in hits} == {"high"}

    still_clean = {
        "sanitize.py": "import re\ndef f(name): return re.sub(r'([._-]{2,})+', '-', name)\n",
        "tailfree_search.py": "import re\ndef f(s): return re.search(r'^([a-z]+)+', s)\n",
        "tailfree_star.py": "import re\ndef f(s): return re.findall(r'([0-9]+)*', s)\n",
        "delimited.py": "import re\nOK = re.compile(r'^(?:(?:public|private)\\s+)*fn$')\n",
    }
    assert [f for f in scan_python_defects(still_clean) if f["scar_type"] == "redos_nested_quantifier"] == []


# ---------------------------------------------------------------- the structural predicate


LINEAR_PATTERNS = [
    BULLETS,
    ASCII_BULLETS,
    r"\A\s*(?:[-*]+\s*)+",
    r"(?:\w+\s*)+",
    r"(\w+\s*)*",
    r"(?P<run>[-*]+\s*)+",
    r"^[ \t]*(?:[-*]+[ \t]*|\d+[.)]?[ \t]*)+",
    r"(?:\s*,?\s*)*",
    r"#{2}(?:[-*]+\s*)+",
    r"^#\s*(?:[-*]{2,}\s*)+",
    r"^\s{0,3}(?:[-*]+\s*){1,}",
    r"^\s*?(?:[-*]+?\s*?)+?",
    r"(?:\.+\ *)+",
    r"([._-]{2,})+",
]

NOT_PROVEN_PATTERNS = [
    BULLETS + "$",
    BULLETS + "x",
    BULLETS + r"\Z",
    r"\s*(?:[-*]+\s*)+",
    r"^\s*\d*(?:[-*]+\s*)+",
    r"(?:\s*[-*]+)+",
    r"(?:[\w.]+\.)+",
    r"^\s*(?:(?:[-*])+\s*)+",
    r"^\s*(?:[-*]+\s*){2,}",
    r"^\s*(?:[-*]+\s*)",
    r"^\s*[-*]+\s*",
    r"x|^\s*(?:[-*]+\s*)+",
    r"(?m)^\s*(?:[-*]+\s*)+",
    r"(?i:^\s*(?:[-*]+\s*)+)",
    r"^\s*(?>[-*]+\s*)+",
    r"^\s*(?:[-*]+\s*|)+",
    r"^\s*(?:\x2d+\s*)+",
    r"^\s*(?:\1+\s*)+",
    r"^\s*(?:\b[-*]+\s*)+",
    r"^\s*(?:[-*]+\s*$)+",
    r"^\s*(?:^[-*]+\s*)+",
    r"^\s*(?:[-*]{100,}\s*)+",
    r"#{100}(?:[-*]+\s*)+",
    r"^\s*(?:[-*]{}\s*)+",
    r"^\s*(?:[-*]+\s*)+)",
    r"^\s*(?:[-*]+\s*",
    "",
]


@pytest.mark.parametrize("pattern", LINEAR_PATTERNS)
def test_predicate_accepts_tailfree_linear_shapes(pattern: str) -> None:
    from prism._defects_regex import _is_tailfree_linear_repeat

    assert _is_tailfree_linear_repeat(pattern) is True
    re.compile(pattern)


@pytest.mark.parametrize("pattern", NOT_PROVEN_PATTERNS)
def test_predicate_rejects_everything_it_cannot_prove(pattern: str) -> None:
    from prism._defects_regex import _is_tailfree_linear_repeat

    assert _is_tailfree_linear_repeat(pattern) is False


def test_predicate_needs_a_pinned_start_for_a_variable_width_prefix() -> None:
    from prism._defects_regex import _is_tailfree_linear_repeat

    # `^` pins the start only while MULTILINE is off; `\A` always does.
    assert _is_tailfree_linear_repeat(ASCII_BULLETS, multiline=False) is True
    assert _is_tailfree_linear_repeat(ASCII_BULLETS, multiline=True) is False
    assert _is_tailfree_linear_repeat(r"\A\s*(?:[-*]+\s*)+", multiline=True) is True
    # Without a variable-width prefix atom there is nothing to slide: no anchor needed.
    assert _is_tailfree_linear_repeat(r"(?:[-*]+\s*)+", multiline=True) is True
    assert _is_tailfree_linear_repeat(r"^#(?:[-*]+\s*)+", multiline=True) is True


# ---------------------------------------------------------------- guard ledger wiring


def test_tailfree_guard_is_a_registered_rule_and_can_be_disqualified() -> None:
    assert PRISM_GUARD_RULES["redos_tailfree_guard"].category == "scanner_guard"

    compiled = _module(BULLETS, _STRIP)
    direct = 'import re\ndef f(s):\n    return re.sub(r"' + BULLETS + '", "", s)\n'

    trusted = GuardLedger()
    trusted.record("redos_tailfree_guard", confirmed=True, sample_id="clean")
    assert [h["severity"] for h in _redos(compiled, guard_ledger=trusted)] == ["low"]
    assert _redos(direct, guard_ledger=trusted) == []

    # A guard contradicted more often than confirmed must stop silencing or softening findings.
    distrusted = GuardLedger()
    distrusted.record("redos_tailfree_guard", confirmed=False, sample_id="hid_a_real_redos")
    for src in (compiled, direct):
        hits = _redos(src, guard_ledger=distrusted)
        assert len(hits) == 1
        assert hits[0]["severity"] == "high"
        assert "nested unbounded quantifiers" in hits[0]["detail"]
        assert hits[0]["detail"].endswith("[guard disqualified: redos_tailfree_guard]")

    # A finding the guard never applied to carries no disqualification note.
    hits = _redos(_module(BULLETS + "$", _STRIP), guard_ledger=distrusted)
    assert len(hits) == 1 and "guard disqualified" not in hits[0]["detail"]

    # The engines' own, older guard for a bare single-atom group is not part of this rule.
    narrow = "import re\ndef f(name):\n    return re.sub(r'([._-]{2,})+', '-', name)\n"
    assert _redos(narrow, guard_ledger=distrusted) == []


def test_guard_self_audit_covers_the_tailfree_rule() -> None:
    audit = audit_prism_guard_rules()
    assert audit["summary"]["pass_pct"] == 100.0
    assert audit["summary"]["disqualified_rules"] == []
    tally = audit["ledger"]["tallies"]["redos_tailfree_guard"]
    assert tally["confirmed"] >= 1 and tally["contradicted"] == 0


# ---------------------------------------------------------------- the refinement step


def test_latent_constant_cannot_hide_a_high_finding_on_the_same_line() -> None:
    """Findings are one per line; the most serious call on the line decides."""
    two = 'import re\n_A = re.compile(r"{a}"); _B = re.compile(r"{b}")\ndef f(t):\n    return _A.sub("", _B.sub("", t))\n'
    latent_then_high = _redos(two.format(a=ASCII_BULLETS, b=ASCII_BULLETS + "$"))
    assert [(h["line"], h["severity"]) for h in latent_then_high] == [(2, "high")]
    high_then_latent = _redos(two.format(a=ASCII_BULLETS + "$", b=ASCII_BULLETS))
    assert [(h["line"], h["severity"]) for h in high_then_latent] == [(2, "high")]
    both_latent = _redos(two.format(a=ASCII_BULLETS, b=r"(?:\w+\s*)+"))
    assert [(h["line"], h["severity"]) for h in both_latent] == [(2, "low")]
    # A direct linear call next to a latent constant: the line is latent, not silent.
    mixed = (
        'import re\n_A = re.compile(r"' + ASCII_BULLETS + '"); B = re.sub(r"' + ASCII_BULLETS + '", "", "x")\n'
        'def f(t):\n    return _A.sub("", t)\n'
    )
    assert [(h["line"], h["severity"]) for h in _redos(mixed)] == [(2, "low")]


def _many_files(count: int, body: str) -> dict[str, str]:
    return {f"pkg/m{i:03d}.py": body for i in range(count)}


def test_refinement_is_exact_under_max_findings() -> None:
    """Dropping or lowering a finding must let in the next one the engines had cut off."""
    high = "import re\nBAD = re.compile(r'^(a+)+$')\n"
    silent = 'import re\ndef f(s):\n    return re.sub(r"' + ASCII_BULLETS + '", "", s)\n'
    latent = _module(ASCII_BULLETS, _STRIP)
    sources = {}
    # Sorted by path: the softened findings come first and would fill a small cap on their own.
    sources.update({"pkg/a_silent%02d.py" % i: silent for i in range(6)})
    sources.update({"pkg/b_latent%02d.py" % i: latent for i in range(6)})
    sources.update({"pkg/c_high%02d.py" % i: high for i in range(9)})

    everything = scan_python_defects(sources, max_findings=1000)
    assert [f["severity"] for f in everything] == ["high"] * 9 + ["low"] * 6
    assert [f["file"] for f in everything] == sorted(f["file"] for f in everything if f["severity"] == "high") + sorted(
        f["file"] for f in everything if f["severity"] == "low"
    )
    for cap in (1, 2, 5, 9, 10, 12, 14, 15, 16, 40):
        assert scan_python_defects(sources, max_findings=cap) == everything[:cap], cap
    assert scan_python_defects(sources, max_findings=0) == []


def test_refinement_reports_unreadable_files_once() -> None:
    sources = {
        "pkg/a_latent.py": _module(ASCII_BULLETS, _STRIP),
        "pkg/b_high.py": "import re\nBAD = re.compile(r'^(a+)+$')\n",
        "pkg/c_broken.py": "def broken(:\n",
    }
    not_read: list[str] = []
    found = scan_python_defects(sources, max_findings=1, not_read=not_read)
    assert [(f["file"], f["severity"]) for f in found] == [("pkg/b_high.py", "high")]
    assert not_read == ["pkg/c_broken.py"]


def test_refinement_leaves_other_findings_and_clean_runs_untouched() -> None:
    from prism._defects_regex import _refine_tailfree_redos

    other = [{"scar_type": "unsafe_yaml_load", "severity": "critical", "file": "a.py", "line": 1, "detail": "d"}]
    assert _refine_tailfree_redos(other, {"a.py": "import yaml\n"}) is other
    assert _refine_tailfree_redos([], {}) == []
    # A finding whose file or line cannot be matched to a flagged call is kept as it is.
    orphan = [{"scar_type": "redos_nested_quantifier", "severity": "high", "file": "gone.py", "line": 7, "detail": "d"}]
    assert _refine_tailfree_redos(orphan, {}) is orphan
    assert _refine_tailfree_redos(orphan, {"gone.py": "x = 1\n"}) is orphan
    assert _refine_tailfree_redos(orphan, {"gone.py": "def broken(:\n"}) is orphan


def test_xray_report_carries_the_refined_findings(tmp_path) -> None:
    """`prism xray` cuts at 20 findings and, on the native engine, scans a batch it parsed earlier:
    the softened findings must still make room for the ones behind them."""
    from prism.cli import run_repo_xray

    pkg = tmp_path / "pkg"
    pkg.mkdir()
    silent = 'import re\ndef f(s):\n    return re.sub(r"' + ASCII_BULLETS + '", "", s)\n'
    for i in range(15):
        (pkg / f"a_silent{i:02d}.py").write_text(silent, encoding="utf-8")
        (pkg / f"b_latent{i:02d}.py").write_text(_module(ASCII_BULLETS, _STRIP), encoding="utf-8")
    for i in range(12):
        (pkg / f"c_high{i:02d}.py").write_text("import re\nBAD = re.compile(r'^(a+)+$')\n", encoding="utf-8")

    scars = run_repo_xray(tmp_path, include_llm=False)["scars"]
    shown = [(s["file"].replace("\\", "/").rsplit("/", 1)[-1], s["severity"]) for s in scars["ast_defect_scars"]]
    assert shown == [(f"c_high{i:02d}.py", "high") for i in range(12)]
    assert scars["ast_by_type"] == {"redos_nested_quantifier": 20}
    assert scars["high"] == 12


def test_both_engines_agree_on_every_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same sources give the same findings with the native engine on and off."""
    from prism import _native_loader

    if os.environ.get("PRISM_DISABLE_NATIVE") == "1":
        pytest.skip("PRISM_DISABLE_NATIVE=1 active")
    if _native_loader.get_stage4_lib() is None:
        if os.environ.get("PRISM_REQUIRE_NATIVE") == "1":
            pytest.fail("PRISM_REQUIRE_NATIVE=1 but the native library did not load")
        pytest.skip("native library not built")

    sources: dict[str, str] = {}
    for group in (LATENT_COMPILED, CLEAN_DIRECT, FAILING_CONTINUATION, ESCAPES_FILE_VIEW, UNSAFE_FLAGS, UNPROVEN_SHAPES):
        for name, src in group.items():
            sources[f"pkg/{name}.py"] = src
    caps = (3, 17, 60, 1000)

    native = [scan_python_defects(sources, max_findings=cap) for cap in caps]
    monkeypatch.setenv("PRISM_DISABLE_NATIVE", "1")
    pure = [scan_python_defects(sources, max_findings=cap) for cap in caps]

    assert native == pure
    assert {f["severity"] for f in pure[-1]} == {"high", "low"}


# ---------------------------------------------------------------- timing: accepted shapes stay near-linear


def _best_seconds(fn, repeats: int = 5) -> float:
    """Fastest of `repeats` runs, with the cyclic collector paused so that building a large
    result list does not add collection pauses that grow with the input."""
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        best = float("inf")
        for _ in range(repeats):
            start = time.perf_counter()
            fn()
            best = min(best, time.perf_counter() - start)
        return best
    finally:
        if was_enabled:
            gc.enable()


def _exercise(rx: "re.Pattern[str]", text: str) -> None:
    rx.sub("", text)
    rx.search(text)
    rx.findall(text)
    rx.split(text)


TIMED_SHAPES = [
    # (pattern, flags, adversarial input builder for a target length n)
    (BULLETS, 0, lambda n: " " * n),
    (BULLETS, 0, lambda n: "- " * (n // 2)),
    (BULLETS, 0, lambda n: "*\n" * (n // 2)),
    (BULLETS, 0, lambda n: " " * (n // 2) + "-" * (n // 2 - 1) + "x"),
    (r"(?:\w+\s*)+", 0, lambda n: "ab " * (n // 3)),
    (r"(?:\w+\s*)+", 0, lambda n: "!" * n),
    (r"(?:\w+\s*)+", 0, lambda n: "a!" * (n // 2)),
    (r"#{2}(?:[-*]+\s*)+", 0, lambda n: "#" * n),
    (r"#{2}(?:[-*]+\s*)+", 0, lambda n: "##- " * (n // 4)),
    (r"(?:\s*,?\s*)*", 0, lambda n: " , " * (n // 3)),
    (r"(?:\s*,?\s*)*", 0, lambda n: "x" * n),
    (r"^\s*(?:[-*]+\s*|\d+[.)]?\s*)+", 0, lambda n: " " * (n // 5) + "1. - " * (n // 6)),
    (r"\A[ \t]*(?:[-*]+[ \t]*)+", re.MULTILINE, lambda n: " " * n),
    (r"\A\s*(?:[-*]+\s*)+", re.MULTILINE, lambda n: "\n" * n),
    (r"^\s*?(?:[-*]+?\s*?)+?", 0, lambda n: " " * (n // 2) + "- " * (n // 4)),
]


# Growth is measured from 125 to 2,000 characters. On the inputs that make the group iterate once
# every character or two, the engine's backtracking stack outgrows fast memory somewhere between
# 8k and 32k characters and the cost per character steps up two to four times, on every platform
# measured. Either side of that step the cost is linear, and a ratio taken across it measures the
# machine's memory rather than the pattern. Quadratic work shows just as clearly at these sizes
# (256x over the span, against 16x for linear), and a failing case fails in milliseconds.
GROWTH_SIZES = (125, 250, 500, 1_000, 2_000)
MAX_GROWTH = 64.0
# One run at the size hostile inputs are usually quoted at, as an absolute ceiling only.
SCALE_SIZE = 64_000
SCALE_CEILING = 2.0  # seconds; the slowest accepted shape needs about 25 ms on a slow CI runner
# No accepted shape needs even a millisecond for one run at the growth sizes. One that needs this
# long is far worse than quadratic, and is failed on the spot instead of being measured further.
SLOW_RUN = 0.25  # seconds


def _seconds_at_doubling_sizes(rx: "re.Pattern[str]", texts: list[str]) -> list[float]:
    """Seconds per input, smallest first, each the best of several runs: at this scale one run
    that the scheduler interrupts is slower than the whole span. Stops at the first input that is
    already `MAX_GROWTH` times slower than the smallest, since larger inputs could only take
    longer."""

    def run(text: str, repeats: int) -> float:
        first = _best_seconds(lambda: _exercise(rx, text), repeats=1)
        if first >= SLOW_RUN:
            first = _best_seconds(lambda: _exercise(rx, text), repeats=1)  # once more: a stall is not backtracking
            assert first < SLOW_RUN, f"{rx.pattern!r} took {first:.2f}s on {len(text)} characters"
        return min(first, _best_seconds(lambda: _exercise(rx, text), repeats=repeats - 1))

    smallest = run(texts[0], 25)
    times = [smallest]
    for text in texts[1:]:
        took = run(text, 3)
        if took < MAX_GROWTH * smallest:
            took = min(took, run(text, 6))
        times.append(took)
        if took >= MAX_GROWTH * smallest:
            break
    return times


@pytest.mark.parametrize("index", range(len(TIMED_SHAPES)))
def test_accepted_shapes_stay_near_linear_at_doubling_sizes(index: int) -> None:
    """Each accepted shape is timed on hostile input at 125, 250, 500, 1,000 and 2,000 characters.

    Across that 16x span linear work grows 16x and quadratic work 256x; the bound of 64x sits a
    factor of four from each. A round that misses the bound is measured again, up to three times
    in all; a real regression misses it every time, and at these sizes that costs a second or so.
    The same shape must then get through 64,000 characters well inside a fixed ceiling.
    """
    from prism._defects_regex import _is_tailfree_linear_repeat

    pattern, flags, build = TIMED_SHAPES[index]
    assert _is_tailfree_linear_repeat(pattern, multiline=bool(flags & re.MULTILINE)), pattern
    rx = re.compile(pattern, flags)
    texts = [build(n) for n in GROWTH_SIZES]

    times: list[float] = []
    for _attempt in range(3):
        times = _seconds_at_doubling_sizes(rx, texts)
        if len(times) == len(texts) and times[-1] < MAX_GROWTH * times[0]:
            break
    else:
        steps = ", ".join(f"{n}: {t * 1e6:.0f}us" for n, t in zip(GROWTH_SIZES, times))
        pytest.fail(f"{pattern!r} is not near-linear (linear grows 16x over this span, quadratic 256x): {steps}")

    big = build(SCALE_SIZE)
    took = _best_seconds(lambda: _exercise(rx, big), repeats=1)
    if took >= SCALE_CEILING:
        took = _best_seconds(lambda: _exercise(rx, big), repeats=1)  # once more: a stall is not backtracking
    assert took < SCALE_CEILING, f"{pattern!r} took {took:.2f}s on {SCALE_SIZE} characters"


def test_randomly_generated_accepted_patterns_never_blow_up() -> None:
    """Seeded property check: whatever the predicate accepts must stay fast on hostile input.

    Patterns are drawn from a small grammar that also produces unsafe shapes (sliding
    prefixes, optional-before-mandatory branches, large minimum counts); only those the
    predicate accepts are run. Sizes climb gradually so an exponential or high-degree
    polynomial regression fails within seconds instead of hanging the suite.
    """
    from prism._defects_regex import _is_tailfree_linear_repeat

    rng = random.Random(1333)
    atoms = ["a", "b", "[ab]", r"\s", r"\w", ".", "[^a]", "-", r"\.", "[-a ]"]
    quants = ["", "", "?", "*", "+", "{2}", "{0,3}", "{2,}", "*?", "+?"]
    outers = ["+", "*", "{1,}", "{0,}", "+?", "*?", "{0,9}", "{2,}"]

    def piece() -> str:
        return rng.choice(atoms) + rng.choice(quants)

    def candidate() -> str:
        anchor = rng.choice(["", "", "^", r"\A"])
        prefix = "".join(piece() for _ in range(rng.choice([0, 0, 1, 1, 2, 3])))
        branches = ["".join(piece() for _ in range(rng.randint(1, 3))) for _ in range(rng.randint(1, 3))]
        return anchor + prefix + rng.choice(["(", "(?:"]) + "|".join(branches) + ")" + rng.choice(outers)

    def hostile(n: int) -> list[str]:
        return [
            "a" * n,
            " " * n,
            "ab" * (n // 2),
            "a " * (n // 2),
            "-" * (n - 1) + "!",
            " " * (n - 1) + "!",
            ("a" * 15 + ".") * (n // 16),
            ("b- " * 5 + "\n") * (n // 16),
        ]

    accepted: list[str] = []
    seen: set[str] = set()
    for _ in range(4000):
        pat = candidate()
        if pat in seen:
            continue
        seen.add(pat)
        if _is_tailfree_linear_repeat(pat):
            accepted.append(pat)
    assert len(accepted) >= 150, f"grammar yielded only {len(accepted)} accepted patterns"
    assert len(seen) - len(accepted) >= 1000, "grammar must also produce plenty of rejected patterns"

    budget = 0.25
    for pat in accepted[:60]:
        rx = re.compile(pat)
        for n in (16, 24, 32, 48, 64, 128, 512, 2048, 8192):
            for text in hostile(n):
                took = _best_seconds(lambda: _exercise(rx, text), repeats=1)
                if took >= budget:  # one retry so a scheduler stall is not mistaken for backtracking
                    took = _best_seconds(lambda: _exercise(rx, text), repeats=1)
                assert took < budget, f"{pat!r} took {took:.3f}s on {n} characters"
