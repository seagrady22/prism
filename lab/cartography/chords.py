"""Generate major-key chord acceptance data, independently of any library's spelling tables."""
from __future__ import annotations

import ast
import difflib


def major_scales():
    letters = "CDEFGAB"
    for fifths in range(-7, 8):
        altered = ("FCGDAEB" if fifths >= 0 else "BEADGCF")[:abs(fifths)]
        accidental = "#" if fifths > 0 else "b"
        scale = [n + (accidental if n in altered else "") for n in letters]
        tonic = fifths * 4 % 7
        yield scale[tonic:] + scale[:tonic]


def chord_cases():
    """Roman numeral, cardinality, tonic and spelled degree sequence are observable."""
    for notes in major_scales():
        for degree, numeral in enumerate("I II III IV V VI VII".split()):
            aliases = [numeral]
            if degree in (1, 2, 5, 6):
                aliases.append(numeral.lower())
            for roman in aliases:
                for suffix, length in (("", 3), ("7", 4)):
                    symbol = roman + suffix
                    yield {"goal": f"{symbol}/{notes[0]}", "input": [symbol, notes[0]],
                           "split": "natural" if notes[0] == "C" else "other signatures",
                           "expect": [notes[(degree + 2*i) % 7] for i in range(length)]}


def repair_alias(text, failing):
    """Only propose a binding when two surviving column/row patterns predict it."""
    calls = {}
    for fn in ast.parse(text).body:
        if not isinstance(fn, ast.FunctionDef) or len(fn.body) != 1:
            continue
        ret = fn.body[0]
        if not isinstance(ret, ast.Return) or not isinstance(ret.value, ast.Call):
            continue
        call = ret.value
        if (isinstance(call.func, ast.Name) and len(call.args) == 1 and not call.keywords
                and isinstance(call.args[0], ast.Name) and call.args[0].id == "key"):
            calls[fn.name] = call.func
    lines = text.splitlines(keepends=True)
    if not failing:
        raise ValueError("No discrepancy to repair")
    for symbol in sorted(failing):
        if not symbol.endswith("7") or symbol.upper() == symbol:
            raise ValueError("No unambiguous seventh alias")
        source = calls[symbol]
        other = calls[symbol.upper()].id
        if (symbol.upper() in failing or symbol[:-1] in failing or source.id != calls[symbol[:-1]].id
                or other != source.id + "7"):
            raise ValueError("Sibling evidence is inconsistent")
        line = lines[source.lineno - 1]
        if not line.isascii() or line[source.col_offset:source.end_col_offset] != source.id:
            raise ValueError("Unexpected source layout")
        lines[source.lineno - 1] = line[:source.col_offset] + other + line[source.end_col_offset:]
    modified = "".join(lines)
    path = "mingus/core/chords.py"
    patch = "".join(difflib.unified_diff(text.splitlines(True), lines, "a/" + path, "b/" + path))
    return modified, patch
