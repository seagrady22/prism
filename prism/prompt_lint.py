"""Zero-dependency Signal-Dense Prompt Linter (`python3 -m prism.prompt_lint`).

Deterministic pre-flight check for the 4-part Signal-Dense Prompt Contract:
  1. Surface & Anchor (Sidechain Key): repo/tool + exact file path(s) or symbol(s)
  2. Outcome & Verification (Passband): concrete `Done when:` or test/check command
  3. Negative Bounds (Stopband): explicit `never / must not / only / fail-closed / don't touch`
  4. Output / Decision Cap (De-Esser): verbosity cap or 3-option (`Approve / No / Refine + pick`) shape

Optionally pairs with `vocoder_cross_synth(..., carrier_mode="prose")` when given `--diff`
to measure prompt excitation, unexcited waste, and diff blind spots.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from prism.dsp_fx import (
    _PROSE_BACKTICK_RX,
    _PROSE_FILE_RX,
    _PROSE_NEG_BOUND_RX,
    _PROSE_PATH_RX,
    vocoder_cross_synth,
)
from prism.skeleton import estimate_tokens, extract_file_skeleton

__all__ = ["lint_prompt", "format_lint_report"]

_SURFACE_RX = re.compile(
    r"\b(?:in\s+[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?|worktree|branch|repo|cli|mcp|"
    r"local\s+checkout|terminal|claude\s+code|antigravity)\b",
    re.IGNORECASE,
)
_PASSBAND_RX = re.compile(
    r"\b(?:done\s+when|verify|verified|pytest|npm\s+test|cargo\s+test|go\s+test|"
    r"pass(?:es|ing)?|assert|exit\s+0|returns?\s+|output(?:s)?\s+|expected|acceptance)\b",
    re.IGNORECASE,
)
_DEESSER_RX = re.compile(
    r"\b(?:<=\s*\d+\s*(?:lines?|bullets?|words?|tokens?|sentences?)|"
    r"under\s+\d+\s*(?:lines?|words?|tokens?)|"
    r"concise|succinct|brief|compress(?:ed)?|short\s+reply|no\s+prose|"
    r"3\s*options?|approve\s*/\s*(?:no|reject)\s*/\s*refine|recommended\s+pick|"
    r"one[- ]line|bullets?\s+only|table\s+only|json\s+only)\b",
    re.IGNORECASE,
)


def lint_prompt(
    prompt: str,
    *,
    diff_text: str = "",
    diff_label: str = "landed.diff",
    prompt_label: str = "prompt.md",
) -> dict[str, Any]:
    """Score a prompt (0..100) against the 4-part Signal-Dense Prompt Contract."""
    text = prompt.strip()
    tokens = estimate_tokens(text) if text else 0

    # Slot 1: Anchor (Sidechain Key) — file paths, filenames, backticked symbols, or surface
    paths = sorted({m.group(1) for m in _PROSE_PATH_RX.finditer(text)})
    files = sorted({m.group(1) for m in _PROSE_FILE_RX.finditer(text)})
    symbols = sorted({m.group(1) for m in _PROSE_BACKTICK_RX.finditer(text)})
    has_surface = bool(_SURFACE_RX.search(text))
    anchor_hits = sorted(set(paths) | set(files) | set(symbols))
    has_anchor = bool(anchor_hits) or has_surface

    # Slot 2: Passband — concrete Done when / verification check
    passband_hits = sorted({m.group(0).lower() for m in _PASSBAND_RX.finditer(text)})
    has_passband = bool(passband_hits)

    # Slot 3: Stopband — explicit negative bounds (never / must not / only / fail-closed)
    neg_matches = [m.group(0).lower() for m in _PROSE_NEG_BOUND_RX.finditer(text)]
    neg_count = len(neg_matches)
    neg_per_100 = round(100.0 * neg_count / max(1, tokens), 2) if tokens else 0.0
    has_stopband = neg_count >= 1

    # Slot 4: De-Esser — output cap or structured 3-option escalation shape
    deesser_hits = sorted({m.group(0).lower() for m in _DEESSER_RX.finditer(text)})
    has_deesser = bool(deesser_hits)

    # Score (0..100): Anchor 30, Passband 25, Stopband 30, De-Esser 15
    score = 0
    if anchor_hits:
        score += 30
    elif has_surface:
        score += 18
    if has_passband:
        score += 25
    if neg_count >= 2 or (neg_count >= 1 and neg_per_100 >= 1.0):
        score += 30
    elif neg_count == 1:
        score += 20
    if has_deesser:
        score += 15

    # Ultra-short unanchored penalty (<= 15 tokens without anchors/constraints)
    warnings: list[str] = []
    if tokens <= 15 and not (anchor_hits and has_stopband):
        score = max(0, score - 15)
        warnings.append(
            f"Ultra-short opener ({tokens} tok <= 15): high risk of 15-18x expansion and mid-thread corrections."
        )
    if not anchor_hits:
        warnings.append("Missing Anchor (Sidechain Key): name 1-3 exact file paths or `symbol` names.")
    if not has_passband:
        warnings.append("Missing Passband (Done when): add a concrete test command or checkable outcome.")
    if not has_stopband:
        warnings.append("Missing Stopband (Negative Bounds): add 1-2 explicit `Never / Only / Fail-closed` limits.")
    if not has_deesser:
        warnings.append("Missing De-Esser (Output Cap): cap reply length or require 3 options (Approve/No/Refine) + pick.")

    if score >= 85:
        grade = "A"
    elif score >= 65:
        grade = "B"
    elif score >= 45:
        grade = "C"
    else:
        grade = "D"

    result: dict[str, Any] = {
        "score": score,
        "grade": grade,
        "tokens": tokens,
        "slots": {
            "anchor": {"present": has_anchor, "anchors": anchor_hits[:10], "surface": has_surface},
            "passband": {"present": has_passband, "signals": passband_hits[:6]},
            "stopband": {"present": has_stopband, "count": neg_count, "per_100_tokens": neg_per_100},
            "deesser": {"present": has_deesser, "signals": deesser_hits[:6]},
        },
        "warnings": warnings,
    }

    if diff_text.strip():
        diff_evs = extract_file_skeleton(diff_text, diff_label)
        prompt_evs = extract_file_skeleton(text, prompt_label)
        voc = vocoder_cross_synth(
            diff_label,
            diff_text,
            diff_evs,
            {prompt_label: text},
            prompt_evs,
            task=prompt_label,
            budget_tokens=1200,
            carrier_mode="prose",
        )
        result["vocoder_audit"] = voc.get("prose_audit", {})

    return result


def format_lint_report(res: dict[str, Any]) -> str:
    """Compact human-readable summary (<= 10 lines)."""
    s = res["slots"]
    marks = [
        f"Anchor={'OK' if s['anchor']['present'] else 'MISS'}",
        f"Passband={'OK' if s['passband']['present'] else 'MISS'}",
        f"Stopband={'OK' if s['stopband']['present'] else 'MISS'}({s['stopband']['count']})",
        f"De-Esser={'OK' if s['deesser']['present'] else 'MISS'}",
    ]
    lines = [
        f"PROMPT LINT: {res['grade']} ({res['score']}/100) | {res['tokens']} tok | " + " · ".join(marks)
    ]
    for w in res["warnings"]:
        lines.append(f"  - {w}")
    va = res.get("vocoder_audit")
    if va:
        bs = ", ".join(va.get("prompt_blind_spots", [])[:5]) or "none"
        lines.append(
            f"  * Vocoder audit: excitation={va.get('prompt_excitation_pct', 0.0)}% | "
            f"waste={va.get('unexcited_waste_tokens', 0)} tok | "
            f"blind_spots({va.get('prompt_blind_spot_count', 0)}): {bs}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint a prompt against the 4-part Signal-Dense Prompt Contract.")
    parser.add_argument("prompt", nargs="?", default="", help="Inline prompt text to lint.")
    parser.add_argument("--file", type=Path, help="Read prompt/story markdown from a file.")
    parser.add_argument("--stdin", action="store_true", help="Read prompt text from stdin.")
    parser.add_argument("--diff", type=Path, help="Optional git diff file for prose-carrier vocoder truth audit.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of compact text.")
    parser.add_argument("--strict", action="store_true", help="Exit 2 if score < 65.")
    args = parser.parse_args(argv)

    if args.file:
        text = args.file.read_text(encoding="utf-8", errors="replace")
        plabel = args.file.name
    elif args.stdin or (not args.prompt and not sys.stdin.isatty()):
        text = sys.stdin.read()
        plabel = "stdin.md"
    else:
        text = args.prompt
        plabel = "prompt.md"

    diff_txt = args.diff.read_text(encoding="utf-8", errors="replace") if args.diff else ""
    dlabel = args.diff.name if args.diff else "landed.diff"

    res = lint_prompt(text, diff_text=diff_txt, diff_label=dlabel, prompt_label=plabel)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(format_lint_report(res))
    if args.strict and res["score"] < 65:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
