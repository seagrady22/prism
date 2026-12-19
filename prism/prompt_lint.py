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

from prism._safe_io import _utf8_output, _utf8_stdio, ends_quietly, read_text_file
from prism.bio_primitives import audit_stop_brake_survival, score_diff_blast_radius
from prism.dsp_fx import (
    _PROSE_BACKTICK_RX,
    _PROSE_FILE_RX,
    _PROSE_NEG_BOUND_RX,
    _PROSE_PATH_RX,
    vocoder_cross_synth,
)
from prism.skeleton import estimate_tokens, extract_file_skeleton

__all__ = ["lint_prompt", "lint_decision_card", "format_lint_report"]

_SURFACE_RX = re.compile(
    r"\b(?:in\s+[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+|"
    r"in\s+[A-Za-z0-9_-]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|rs|go|swift|c|cc|cpp|h|hpp|md|json|yaml|yml|toml|sql|sh)\b|"
    r"worktree|branch|repo(?:sitory)?|cli|mcp|"
    r"local\s+checkout|terminal|claude\s+code|antigravity)\b",
    re.IGNORECASE,
)
_PASSBAND_RX = re.compile(
    r"\b(?:done\s+when\b|"
    r"acceptance\s+(?:criteria|check|test)s?\b|"
    r"pytest\b|npm\s+test\b|pnpm\s+test\b|yarn\s+test\b|cargo\s+test\b|go\s+test\b|swift\s+test\b|xcodebuild\s+test\b|unittest\b|make\s+test\b|"
    r"exit\s+(?:code\s+)?0\b|0\s+fail(?:ed|ures?)?\b|"
    r"(?:all\s+)?tests?\s+(?:pass(?:es|ing)?|green)\b|suite\s+(?:pass(?:es|ing)?|green)\b|"
    r"verify(?:\s*:\s*|\s+(?:with|by|via|that)\b)|verified\s+(?:with|by|via|against)\b|"
    r"assert(?:s|ing|ion)?\b)",
    re.IGNORECASE,
)
# No leading `\b` before `<=` / `≤` (both are non-word chars, so `\b<=` never matched after whitespace!),
# and require an explicit cap unit so code comparisons like `if n <= 10` never falsely satisfy De-Esser.
_DEESSER_RX = re.compile(
    r"(?:(?:<=|≤)\s*\d+\s*(?:lines?|bullets?|words?|tokens?|toks?|tok|sentences?|chars?|rows?|items?|cards?)\b|"
    r"\b(?:under|max|at\s+most|no\s+more\s+than)\s+\d+\s*(?:lines?|bullets?|words?|tokens?|toks?|tok|sentences?|chars?|rows?|items?|cards?)\b|"
    r"\b(?:concise|succinct|brief|compress(?:ed)?|short\s+reply|no\s+prose|"
    r"3\s*options?|approve\s*/\s*(?:no|reject)\s*/\s*refine|recommended\s+pick|"
    r"one[- ]line|bullets?\s+only|table\s+only|json\s+only)\b|"
    r"\b(?:recommended\s+pick|pick)\s*:)",
    re.IGNORECASE,
)
# Positive boundary invariants (Axis 1 ablation proved boundary semantics — positive or
# negative phrasing — drive edge-case compliance equally well).
_POS_BOUND_RX = re.compile(
    r"\b(?:preserve\s+(?:every|all|existing)|restrict\s+(?:edits?|changes?)\s+to|"
    r"keep\s+.{1,40}\s+unchanged|leave\s+.{1,40}\s+unchanged|"
    r"count\s+each\s+.{1,40}\s+once|exactly\s+once|must\s+remain|"
    r"at\s+most|at\s+least|strictly|invariant(?:s)?|unchanged)\b",
    re.IGNORECASE,
)
_CARD_APPROVE_RX = re.compile(r"\bapprove\s*:", re.IGNORECASE)
_CARD_REJECT_RX = re.compile(r"\b(?:reject|no|deny)\s*:", re.IGNORECASE)
_CARD_REFINE_RX = re.compile(r"\brefine\s*:", re.IGNORECASE)
_CARD_PICK_RX = re.compile(r"\b(?:recommended\s+pick|recommended|pick|rec)\s*:", re.IGNORECASE)
_CARD_NUMBERED_OPT_RX = re.compile(r"(?:^|\n)\s*(?:[-*]\s*)?(?:[1-9][.)]|[A-Ca-c][.)]|Option\s+[1-9A-Ca-c]\s*:)", re.IGNORECASE)


def lint_prompt(
    prompt: str,
    *,
    diff_text: str = "",
    diff_label: str = "landed.diff",
    prompt_label: str = "prompt.md",
    compressed_prompt: str = "",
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

    # Slot 3: Boundary Invariants (Stopband) — explicit edge-case or scope bounds (positive or negative)
    neg_matches = [m.group(0).lower() for m in _PROSE_NEG_BOUND_RX.finditer(text)]
    pos_matches = [m.group(0).lower() for m in _POS_BOUND_RX.finditer(text)]
    bound_matches = neg_matches + pos_matches
    neg_count = len(bound_matches)
    neg_per_100 = round(100.0 * neg_count / max(1, tokens), 2) if tokens else 0.0
    has_stopband = neg_count >= 1

    # Slot 4: De-Esser — output cap or structured 3-option escalation / decision card shape
    deesser_hits = sorted({m.group(0).strip().lower() for m in _DEESSER_RX.finditer(text)})
    has_card_trio = bool(_CARD_APPROVE_RX.search(text) and _CARD_REJECT_RX.search(text) and _CARD_REFINE_RX.search(text))
    if has_card_trio and "approve/reject/refine" not in deesser_hits:
        deesser_hits.append("approve/reject/refine")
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
    # Passband gate: a prompt/story with no concrete `Done when:` or verification check cannot score >= 65
    if not has_passband:
        score = min(score, 60)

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
        warnings.append(
            "Missing Boundary Invariants (Stopband): add 1-2 explicit edge-case or scope bounds "
            "(positive or negative, e.g. Preserve / Restrict to / Never / Only)."
        )
    distinct_files = {Path(p).name for p in (set(paths) | set(files))}
    if len(distinct_files) >= 4 and tokens < 190:
        warnings.append(
            f"Kolmogorov compression risk ({len(distinct_files)} files in {tokens} tok): "
            "telegraphic multi-file specs below ~190 tok can spike exploratory reads and miss edge cases."
        )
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

    if compressed_prompt.strip():
        brake_audit = audit_stop_brake_survival(text, compressed_prompt, mode="prose")
        result["stop_brake_survival"] = brake_audit
        if brake_audit["watchdog_alert"]:
            result["warnings"].append(
                f"Stop-brake compression loss ({brake_audit['survived_brakes']}/{brake_audit['raw_brakes']} "
                f"brakes survived = {brake_audit['survival_pct']}%): re-pin dropped invariants before dispatch."
            )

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
        result["diff_blast"] = score_diff_blast_radius(diff_text)

    return result


def lint_decision_card(card: str, *, max_tokens: int = 55) -> dict[str, Any]:
    """Lint an agent-to-human decision card (`<=55` tok, 3 options, recommended pick)."""
    text = card.strip()
    tokens = estimate_tokens(text) if text else 0
    within_budget = 0 < tokens <= max_tokens

    has_approve = bool(_CARD_APPROVE_RX.search(text))
    has_reject = bool(_CARD_REJECT_RX.search(text))
    has_refine = bool(_CARD_REFINE_RX.search(text))
    labeled_count = int(has_approve) + int(has_reject) + int(has_refine)
    numbered_count = len(_CARD_NUMBERED_OPT_RX.findall(text))
    inline_trio = bool(re.search(r"\bapprove\s*/\s*(?:no|reject)\s*/\s*refine\b", text, re.IGNORECASE))
    options_count = max(labeled_count, numbered_count, 3 if inline_trio else 0)
    has_three_options = options_count >= 3

    has_pick = bool(_CARD_PICK_RX.search(text)) or bool(re.search(r"\brecommended\s+pick\b", text, re.IGNORECASE))

    score = 0
    if within_budget:
        score += 40
    if has_three_options:
        score += 35
    if has_pick:
        score += 25

    warnings: list[str] = []
    if tokens == 0:
        warnings.append("Empty decision card.")
    elif not within_budget:
        warnings.append(f"Card exceeds token budget ({tokens} tok > {max_tokens} tok).")
    if not has_three_options:
        warnings.append(f"Need 3 explicit options (Approve / Reject / Refine or 3 numbered choices; found {options_count}).")
    if not has_pick:
        warnings.append("Missing recommended pick (`Pick:` or `Recommended:`).")

    grade = "A" if score >= 85 else ("B" if score >= 65 else ("C" if score >= 45 else "D"))
    return {
        "ok": within_budget and has_three_options and has_pick,
        "score": score,
        "grade": grade,
        "tokens": tokens,
        "max_tokens": max_tokens,
        "within_budget": within_budget,
        "options_count": options_count,
        "has_three_options": has_three_options,
        "has_recommended_pick": has_pick,
        "warnings": warnings,
    }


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
    db = res.get("diff_blast")
    if db and db.get("sickle_cell_alerts"):
        lines.append(
            f"  * Slot-2 blast ({db['blast_risk']}): {len(db['sickle_cell_alerts'])} polarity flip(s) | "
            f"wobble={db['wobble_ratio_pct']}%"
        )
    sb = res.get("stop_brake_survival")
    if sb:
        lines.append(
            f"  * Stop-brake survival: {sb['survived_brakes']}/{sb['raw_brakes']} ({sb['survival_pct']}%)"
        )
    return "\n".join(lines)


@ends_quietly
def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = argparse.ArgumentParser(description="Lint a prompt against the 4-part Signal-Dense Prompt Contract.")
    parser.add_argument("prompt", nargs="?", default="", help="Inline prompt text to lint.")
    parser.add_argument("--file", type=Path, help="Read prompt/story markdown from a file.")
    parser.add_argument("--stdin", action="store_true", help="Read prompt text from stdin.")
    parser.add_argument("--diff", type=Path, help="Optional git diff file for prose-carrier vocoder truth audit.")
    parser.add_argument("--compressed", type=Path, help="Optional compressed prompt file to audit STOP-brake survival.")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of compact text.")
    parser.add_argument("--strict", action="store_true", help="Exit 2 if score < 65.")
    parser.add_argument("--card", action="store_true", help="Lint as a compact <=55-token 3-option decision card.")
    parser.add_argument("--max-card-tokens", type=int, default=55, help="Max token budget for --card mode (default: 55).")
    args = parser.parse_args(argv)

    if args.file:
        try:
            text = read_text_file(args.file)
        except OSError as exc:
            print(f"error: unreadable input path(s): {exc.filename or args.file} ({type(exc).__name__})", file=sys.stderr)
            return 1
        plabel = args.file.name
    elif args.stdin or (not args.prompt and not sys.stdin.isatty()):
        text = _utf8_stdio(sys.stdin, "replace").read()
        plabel = "stdin.md"
    else:
        text = args.prompt
        plabel = "prompt.md"

    if args.card:
        card_res = lint_decision_card(text, max_tokens=args.max_card_tokens)
        if args.json:
            print(json.dumps(card_res, indent=2))
        else:
            status = "OK" if card_res["ok"] else "FAIL"
            print(
                f"CARD LINT: {status} {card_res['grade']} ({card_res['score']}/100) | "
                f"{card_res['tokens']}/{card_res['max_tokens']} tok | "
                f"options={card_res['options_count']} · pick={'OK' if card_res['has_recommended_pick'] else 'MISS'}"
            )
            for w in card_res["warnings"]:
                print(f"  - {w}")
        if args.strict and not card_res["ok"]:
            return 2
        return 0

    reading: Path | None = None
    try:
        reading = args.diff
        diff_txt = read_text_file(args.diff) if args.diff else ""
        dlabel = args.diff.name if args.diff else "landed.diff"
        reading = args.compressed
        comp_txt = read_text_file(args.compressed) if args.compressed else ""
    except OSError as exc:
        bad = exc.filename or reading
        print(f"error: unreadable input path(s): {bad} ({type(exc).__name__})", file=sys.stderr)
        return 1

    res = lint_prompt(text, diff_text=diff_txt, diff_label=dlabel, prompt_label=plabel, compressed_prompt=comp_txt)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(format_lint_report(res))
    if args.strict and res["score"] < 65:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
