"""O(1) Lost-Wax Reasoning (LWR): Zero-LLM Passive Spectral Stamper & Single-Band -> Full-Spectrum Modulator.

Let the data center inflate once, catch it locally in `<1 ms`, freeze the AC / Valence-0 inverse mold,
and pour strictly into the missing complementary pathways (`prism reason` / `prism lwr`):
  1. **Passive O(1) Stamp (`stamp_text`, `<1 ms`, 0 LLM calls):**
     Scores any single response text directly via Prism's 12-pole spectroscopy (`prism.bands`)
     + epistemic posture cues into the 4 coarse Perspective Colors:
     **Blue (Science)**, **Amber (Craft)**, **Violet (Law)**, **Magenta (Art)**.
  2. **Immutable Skeleton Extraction (`extract_ac_skeleton` / `extract_implicit_skeleton`):**
     - **With `.ac` file or inline contract:** parses native Prism `.ac` laws (`prism.ac.parse`),
       preserving verbatim equations and diffing touched vs. untouched AC vocabulary.
     - **Without `.ac` file (zero-`.ac` mode):** deterministically lifts a Valence-0
       `5W1H` (`who / what / where / when / why / how`) + stakeholder/boundary-gap skeleton
       from the bare question + single basis answer so modulation has real rails even when no
       formal `.ac` file exists.
  3. **Single-Band Harmonic Modulation (`modulate_from_basis`, 1 LLM call = O(1)):**
     Copies the skeleton, keeps the stamped single-band answer as the basis, and modulates ONLY
     the 3 complementary bands we do not have (+ 1 White-Light synthesis), optionally on a
     different model/vendor for cross-family independence.
  4. **Mechanical Fisher-Rao Verification (`audit_modulated_spectrum`, `<1 ms`, 0 LLM calls):**
     Re-stamps every modulated band and verifies via `prism.helix_spl.compute_spectral_spread`
     that the 4-band stack genuinely spans `FULL_SPECTRUM` (rejecting cosmetic rewrites).

Python 3.10+ stdlib + `prism/` core only. Strictly acyclic (`prism.spectrum_mod` ->
`prism.helix_spl` -> `prism.psycho`). Zero third-party dependencies.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence

from prism._safe_io import safe_read_regular_file
from prism.bands import _POLES_12, _stdlib_assess_spectrum
from prism.helix_spl import compute_spectral_spread
from prism.membrane import (
    SCOPE_CHOICES,
    extract_membrane,
    extract_membrane_from_repo,
    recommend_scope,
)
from prism.psycho import compute_fisher_rao_distance
from prism.skeleton_types import estimate_tokens, split_source_lines

__all__ = [
    "STAMP_VERSION",
    "LENSES",
    "LENS_ORDER",
    "LENS_STEERING_FRAMES",
    "SpectralStamp",
    "stamp_text",
    "compare_stamps",
    "extract_ac_skeleton",
    "extract_implicit_skeleton",
    "build_modulation_prompt",
    "parse_modulation_json",
    "audit_modulated_spectrum",
    "parse_runner_spec",
    "invoke_cold_prompt",
    "modulate_from_basis",
    "format_stamp_card",
    "format_modulation_report",
    "main",
]

STAMP_VERSION = "prism-stamp/1"

# ---------------------------------------------------------------------------
# 1. Canonical 4-Color Perspective Lenses (Coarse Top-Down Bins)
# ---------------------------------------------------------------------------

LENSES: dict[str, dict[str, str]] = {
    "science": {
        "color": "Blue",
        "hex": "#38bdf8",
        "nm": "475 nm",
        "discipline": "Science / Empiricist",
        "summary": "Questions missing premises and checks real-world measurements first.",
        "watch_for": "Watch for slowing down to measure or question when a fast cut would do.",
    },
    "craft": {
        "color": "Amber",
        "hex": "#fbbf24",
        "nm": "590 nm",
        "discipline": "Craft / Builder",
        "summary": "Cuts straight to the simplest working thing a stranger can use right now.",
        "watch_for": "Watch for trimming context or edge cases too aggressively to stay fast.",
    },
    "law": {
        "color": "Violet",
        "hex": "#a855f7",
        "nm": "420 nm",
        "discipline": "Law / Formalist",
        "summary": "Grounds in explicit contracts, authority boundaries, and fail-closed guards.",
        "watch_for": "Watch for over-caution, gatekeeping, or hesitating on imperfect bins.",
    },
    "art": {
        "color": "Magenta",
        "hex": "#f472b6",
        "nm": "650 nm",
        "discipline": "Art / Synthesizer",
        "summary": "Reaches for unifying models, metaphors, and reframing the whole shape.",
        "watch_for": "Watch for premature abstraction, metaphor over proof, or scope expansion.",
    },
}

LENS_ORDER: tuple[str, ...] = ("science", "craft", "law", "art")

LENS_STEERING_FRAMES: dict[str, str] = {
    "law": (
        "Adopt the Law / Formalist lens strictly: ground every judgment in explicit contracts, "
        "authority and jurisdiction boundaries (who owns the decision), irreversible failure modes, "
        "invariant/safety constraints, and fail-closed guards. Refuse silent assumptions or unguarded edge cases."
    ),
    "science": (
        "Adopt the Science / Empiricist lens strictly: question unstated premises (who/what/where/when/why/how), "
        "prioritize real-world measurements and empirical experiments over theory, and surface uncertainty bars explicitly."
    ),
    "craft": (
        "Adopt the Craft / Builder lens strictly: cut straight to the simplest working artifact a stranger can use "
        "in 30 seconds, delete excess complexity, prefer reversible thin slices, and keep entry points effortless."
    ),
    "art": (
        "Adopt the Art / Synthesizer lens strictly: step up one level to unify competing tensions into a clearer "
        "mental model, visual metaphor, or structural reframing so the whole shape clicks at once."
    ),
}

_MODULATION_DIRECTIVES: dict[str, str] = {
    "science": (
        "Modulate the basis answer into [BLUE · Science / Empiricist]: keep the skeleton fixed, "
        "and state ONLY what empirical evidence, real-world measurements, uncertainty bars, or "
        "falsifiable checks the basis left unmeasured."
    ),
    "craft": (
        "Modulate the basis answer into [AMBER · Craft / Builder]: keep the skeleton fixed, "
        "and state ONLY the thinnest, simplest, reversible next step or deletion that removes "
        "ceremony from the basis without breaking any invariant."
    ),
    "law": (
        "Modulate the basis answer into [VIOLET · Law / Formalist]: keep the skeleton fixed, "
        "and state ONLY the binding contract invariants, jurisdiction/authority boundaries (who owns the call), "
        "unstated assumptions to refuse, or fail-closed guards the basis left unasserted."
    ),
    "art": (
        "Modulate the basis answer into [MAGENTA · Art / Synthesizer]: keep the skeleton fixed, "
        "and step up one level to state ONLY the higher-order mental model, framing, or stakeholder-tree "
        "unification that dissolves the underlying tension the basis stayed inside."
    ),
}

_PASSIVE_LENS_PATTERNS: dict[str, re.Pattern[str]] = {
    "science": re.compile(
        r"\b(measure\w*|metric\w*|telemetry|data|evidence|experiment\w*|empirical\w*|test(?:s|ed|ing)?|"
        r"verif\w*|histor\w*|log(?:s|ged)?|baseline\w*|benchmark\w*|hypothes\w*|observ\w*|"
        r"uncertaint\w*|error\s+bar\w*|check(?:s|ed|ing)?|prov\w+|signal|sample\w*|diagnos\w*|"
        r"investigat\w*|instrument\w*|unknown\w*|premise\w*|assum\w+|real[- ]world|semver|impact|git\s+history|"
        r"falsif\w*|shadow|p50|p99|spread|reproduc\w*|confirm\w*|count(?:s|ed|ing)?|how\s+often|how\s+many|"
        r"try\s+it|actual(?:ly)?|compar\w+)\b",
        re.IGNORECASE,
    ),
    "craft": re.compile(
        r"\b(ship\w*|slice|thin\s+slice|simplif\w*|simpler|simple|delet\w*|trim\w*|fast(?:er)?|quick(?:ly)?|"
        r"reversible|pragmatic|draft|option(?:al|ally|s)?|opt[- ]in|flag|workaround|practical|"
        r"minimal|concrete|next\s+step|stranger|readable|prototyp\w*|iterat\w*|ergonomic\w*|usabilit\w*|"
        r"cut|lightweight|tuck|button|clean(?:ly)?|deploy\w*|working|immediately|skip\w*|bypass\w*|patch\w*|fix(?:es|ed)?|direct(?:ly)?|"
        r"shortcut|effortless|hands[- ]on|pick|trivial\w*|short[- ]circuit|tiny|concise|snippet|drop\w*|unblock|override|triage|"
        r"smallest|small|one[- ]line|three[- ]line|one\s+loop|one\s+pass|one\s+commit|one\s+constant|first\s+pass|undo|revert\w*|replace\w*|"
        r"start\s+with|keep\s+it|no\s+new|without\s+migrating|already\s+uses|as\s+it\s+is|for\s+now|hand[- ]off|right\s+away|monkeypatch\w*|hoist\w*)\b",
        re.IGNORECASE,
    ),
    "law": re.compile(
        r"(?<!non-)\b(contract\w*|fail[- ]closed|jurisdiction\w*|authorit\w*|invariant\w*|forbid\w*|never|"
        r"refus\w*|guard\w*|lock(?:s|ed|ing)?|breaking|backward[- ]compat\w*|consent|breach\w*|"
        r"liabilit\w*|irreversible|mandatory|binding|must|prohibit\w*|permission\w*|ratif\w*|"
        r"hold|freeze|quarantine\w*|enforc\w*|violation\w*|compliance|sign[- ]off|precondition\w*|"
        r"bound(?:ed|ary|aries)|unasserted|explicit\s+guard|reject\w*|disallow\w*|"
        r"allowlist|who\s+owns|who\s+gets\s+to|only\s+authority|unapproved|unverified|strict(?:ly)?|"
        r"outside\s+the\s+rules|cannot\s+silently|fail[- ]open)\b",
        re.IGNORECASE,
    ),
    "art": re.compile(
        r"\b(metaphor\w*|analog\w*|stor(?:y|ies)|refram\w*|mental\s+model\w*|unif\w*|shape|"
        r"framing|perspective\w*|higher[- ]order|dissolv\w*|step\s+up|zoom\s+out|whole|"
        r"abstraction\w*|architecture\w*|stakeholder\w*|tree(?:s)?|lens(?:es)?|prism|spectrum|"
        r"pattern\w*|paradigm\w*|narrative\w*|concept\w*|vision|tension\w*|root\s+cause|scaffold|"
        r"bigger\s+idea|bigger\s+picture|category\s+error|two\s+disguises|same\s+coin|two\s+sides|"
        r"seen\s+that\s+way|become\s+one|follow\s+one|under\s+one|separate\s+the\s+two|two\s+jobs|"
        r"rather\s+than|instead\s+of\s+treating|source\s+of\s+truth|time\s+bomb|hidden\s+input|"
        r"first[- ]class|align(?:s|ed|ing)?|masquerad\w*|same\s+thing|both\s+groups|common\s+thread|"
        r"equat(?:e|es|ing)|treat\w*\s+(?:a\s+|the\s+)?[a-z0-9_.-]+(?:\s+[a-z0-9_.-]+){0,3}\s+as\b|"
        r"second\s+dimension|semantic\s+intent|structural\s+equivalence|special\s+case)\b",
        re.IGNORECASE,
    ),
}

_POLE_TO_LENS: dict[str, tuple[str, ...]] = {
    "science": ("TRU", "MAG", "ORD"),
    "craft": ("TRN", "GEN", "END"),
    "law": ("BND", "ERR", "SEP"),
    "art": ("LNK", "SET"),
}

_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "because", "been", "before", "but", "by",
    "can", "do", "does", "for", "from", "get", "has", "have", "how", "i", "if", "in", "into",
    "is", "it", "its", "just", "make", "may", "more", "not", "now", "of", "on", "one", "only",
    "or", "our", "out", "should", "so", "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "to", "too", "up", "us", "use", "using", "we", "what",
    "when", "where", "which", "while", "who", "why", "will", "with", "without", "would", "you",
    "your", "about", "after", "all", "also", "any", "both", "each", "first", "keep", "need",
    "needs", "still", "very", "want", "wants", "way",
})

# Lens color & discipline labels stripped alongside cue words in short-basis copy detection
_LENS_LABEL_WORDS: frozenset[str] = frozenset({
    "blue", "amber", "violet", "magenta",
    "science", "craft", "law", "art",
    "empiricist", "builder", "formalist", "jurist", "synthesizer",
    "prism", "lens", "lenses", "band", "bands", "perspective", "perspectives",
    "modulated", "modulation", "channel", "voice", "spectrum",
})
_INLINE_MD_EMPH_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Balanced inline Markdown emphasis outside backticks & protected infix exponentiation atoms
    # (<=4 fixed-point passes, strictly O(N) per pass):
    # - `***...***` and `**...**` unwrap intraword (`SHA**256**`, `Q**4**2026`, `2**FA**`, `**HTTP**2`,
    #   `1:**1**`, `config.**json**`, `ap**prov**al`) while protected exponentiation atoms stay verbatim!
    # - Single `*...*` keeps digit/colon/dot guards so `No 1:* `, `No 1.* `, `**No 1:* ...**`, and `2*3*4` stay intact.
    re.compile(r"(?<!\*)\*\*\*(?![\s*])([^*]+(?<!\s))\*\*\*(?!\*)"),
    re.compile(r"(?<!\w)___(?![\s_])([^_]+(?<!\s))___(?!\w)"),
    re.compile(r"(?<!\*)\*\*(?![\s*])([^*]+(?<!\s))\*\*(?!\*)"),
    re.compile(r"\*\*(?![\s*])([^*]+(?<![:.\s]))\*\*"),
    re.compile(r"(?<!\w)__(?![\s_])([^_]+(?<!\s))__(?!\w)"),
    re.compile(r"(?<!~)~~(?![\s~])([^~]+(?<!\s))~~(?!~)"),
    re.compile(r"(?<![:.\d])(?<!\*)\*(?![\s*])([^*]+(?<!\s))\*(?!\*)(?!\d)"),
    re.compile(r"(?<![:.\d])\*(?![\s*])([^*]+(?<![:.\s]))\*(?!\d)"),
    re.compile(r"(?<!\w)_(?![\s_])([^_]+(?<!\s))_(?!\w)"),
)
_INLINE_BACKTICK_SPLIT_RX = re.compile(r"(`[^`]+`)")
# Zero-backtrack O(N) detector for genuine infix exponentiation atoms:
# - Numeric & scientific-notation bases (`10**-2`, `2**3**4`, `2**.5`, `1e3**2`, `2*3**4`)
# - Unicode & ASCII identifier bases (`x**2`, `α**2`, `β**3`, signed/fractional chains `x**2**-3`, `x**2**.5`)
# - Optional trailing `(\*\*)?` leaves CommonMark intraword bold numeric wraps (`SHA**256**`, `Q**4**2026`, `2**56**`)
#   unmasked with ZERO lookahead backtracking. Note: `<ident>**<unsigned-int>**<unsigned-int>` (like `Q**4**2026`)
#   intentionally resolves as CommonMark intraword bold, whereas numeric chains (`2**3**4`) and signed/fractional
#   identifier chains (`x**2**-3`, `x**2**.5`) stay verbatim math exponentiation.
_EXP_DIGITS_RX = r"\d+(?:_\d+)*"
_EXP_NUM_RX = rf"(?:{_EXP_DIGITS_RX}(?:\.{_EXP_DIGITS_RX})?|\.{_EXP_DIGITS_RX})(?:[eE][+-]?{_EXP_DIGITS_RX})?"
_EXP_BASE_NUM_RX = rf"{_EXP_DIGITS_RX}(?:\.{_EXP_DIGITS_RX})?(?:[eE][+-]?{_EXP_DIGITS_RX})?"
_INLINE_EXP_PROTECT_RX = re.compile(
    r"(?<!\w)(?:(_+)(?=[^\W\d_]|\d)|(?<!\*\*))(?:"
    + _EXP_BASE_NUM_RX
    + r"(?:\*\*[+-]?"
    + _EXP_NUM_RX
    + r")+"
    + r"|"
    + r"[^\W\d_]\w*\*\*[+-]?"
    + _EXP_NUM_RX
    + r"(?:\*\*(?:[+-]"
    + _EXP_NUM_RX
    + rf"|\.{_EXP_DIGITS_RX}(?:[eE][+-]?{_EXP_DIGITS_RX})?))*"
    + r")(\*\*)?"
)
# Bijective left-to-right O(N) restore: original `\x00` bytes are escaped as even `\x00\x00` pairs so
# `[0P]\x00M(\d+);0` (odd single `\x00` followed by `M<idx>;0`) can NEVER collide or be forged!
_INLINE_EXP_RESTORE_RX = re.compile(r"\x00\x00|[0P]\x00M(\d+);0")
_INLINE_BACKTICK_UNWRAP_RX = re.compile(r"(?<!`)`(?![\s`])([^`]+(?<!\s))`(?!`)")
_NO_LABEL_TAIL = (
    r"""["'\u201d\u2019]*\s*(?:—(?=\s|["'\u201c\u2018(\[]*[^\W\d_]|$)|[:.\-–](?=\s|[)\]]|$)|[)\]]|$)"""
)
_POLARITY_NEGATOR_RE = re.compile(
    rf"\b(not|never|no(?!\.\s*\d|\s*#\s*\d|\s+\d+(?:st|nd|rd|th)?{_NO_LABEL_TAIL})|none|neither|nor|cannot|can't|won't|don't|doesn't|didn't|"
    r"shouldn't|mustn't|wouldn't|without|unless|avoid(?:s|ed|ing)?|"
    r"forbid(?:s|den|ding)?|forbade|prohibit(?:s|ed|ing)?|refus(?:e|es|ed|ing)|"
    r"stop(?:s|ped|ping)?|halt(?:s|ed|ing)?|block(?:s|ed|ing)?|"
    r"den(?:y|ies|ied|ying)|reject(?:s|ed|ing)?)\b",
    re.IGNORECASE,
)
_LABEL_ORDINAL_RE = re.compile(
    rf"(?:\bno(?:\.\s*\d+(?:st|nd|rd|th)?\b|\s*#\s*\d+(?:st|nd|rd|th)?\b|\s+\d+(?:st|nd|rd|th)?(?={_NO_LABEL_TAIL}))|\b\d+(?:st|nd|rd|th)\b)",
    re.IGNORECASE,
)

# Technical 2-char identifiers preserved alongside >=3-char terms & Unicode/CJK words
_TECH_SHORT_TERMS: frozenset[str] = frozenset({
    "ac", "db", "ui", "ux", "io", "ci", "cd", "os", "id", "ip",
    "js", "ts", "py", "go", "ml", "ai", "qa", "pr", "1d", "2d", "3d",
})

# Deterministic Valence-0 5W1H + authority/reversibility presence markers (for zero-.ac lifting)
_VALENCE0_AXIS_PATTERNS: dict[str, tuple[str, re.Pattern[str]]] = {
    "who": (
        "Actors / roles / stakeholder trees",
        re.compile(
            r"\b(user|users|customer|customers|maintainer|maintainers|owner|owners|team|"
            r"employee|worker|client|clients|caller|callers|enterprise|vendor|contributor|"
            r"admin|operator|author|stakeholder|reviewer|on-call|engineer|developer|reader|stranger)\b",
            re.IGNORECASE,
        ),
    ),
    "why": (
        "Goal / purpose / intent",
        re.compile(
            r"\b(in order to|so that|because|goal|purpose|reason|to stop|to prevent|"
            r"to avoid|to fix|to reduce|to speed|to enable|to ensure|to protect|to guarantee|"
            r"objective|motivation|intent)\b",
            re.IGNORECASE,
        ),
    ),
    "when": (
        "Timing / deadline / lifecycle phase",
        re.compile(
            r"(?:\b\d+(?:\.\d+)?[\s-]*(?:mins?|secs?|ms|hrs?)\b|"
            r"\b(today|tomorrow|yesterday|friday|monday|tuesday|wednesday|thursday|saturday|sunday|"
            r"next week|deadline|before|after|release|major version|pre-1\.0|semver|urgent|now|until|"
            r"schedule|during|minute|minutes|second|seconds|hour|hours|day|days|week|weeks|month|months|"
            r"quarter|cutover|cutoff)\b)",
            re.IGNORECASE,
        ),
    ),
    "where": (
        "Scope / environment / blast radius",
        re.compile(
            r"\b(prod|production|staging|local|ui|frontend|backend|api|cli|library|repo|repository|"
            r"public|internal|downstream|upstream|browser|server|database|office|edge|cloud|cluster|"
            r"device|workstation|filesystem|network|container|sandbox)\b",
            re.IGNORECASE,
        ),
    ),
    "authority": (
        "Decision owner / jurisdiction / sign-off",
        re.compile(
            r"\b(approv\w*|sign[- ]off|authorit\w*|jurisdiction|maintainer|owner|permission|"
            r"governance|policy|ratif\w*|decision[- ]maker|owns? the call|merge rights|escalat\w*)\b",
            re.IGNORECASE,
        ),
    ),
    "reversibility": (
        "Reversibility / failure cost / rollback",
        re.compile(
            r"\b(reversib\w*|irreversib\w*|rollback|breaking|backward|delete|wipe|corrupt|"
            r"data loss|blast radius|opt[- ]in|feature flag|canary|hang\w*|timeout|outage|"
            r"migration|one[- ]way)\b",
            re.IGNORECASE,
        ),
    ),
}

_CONCRETE_CONSTRAINT_RE = re.compile(
    r"(?:'[^']{1,40}'|\"[^\"]{1,40}\""
    r"|\bv\d+(?:\.\d+){1,3}(?:-[A-Za-z0-9._-]+)?\b"
    r"|(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?:/\d+)?"
    r"(?:%"
    r"|(?:ms|us|ns|sec|secs|min|mins|hr|hrs|px|pt|em|rem|kb|mb|gb|tb|kib|mib|gib|hz|khz|mhz|ghz|deg|fps|rps|qps|bps|c|f|k|b|s|x)\b"
    r"|[\s-]+(?:ms|sec|secs|seconds?|min|mins|minutes?|hr|hrs|hours?|days?|weeks?|months?|years?|px|pt|kb|mb|gb|tb|kib|mib|gib|bytes?|tok|tokens?|hz|khz|mhz|ghz|usd)\b"
    r"|(?!\w)))",
    re.IGNORECASE,
)
_AC_DOMAIN_HEADER_RE = re.compile(r"^domain\s+[A-Za-z_]\w*$")
_AC_DOMAIN_INTENT_RE = re.compile(r"^domain\s+\S+$")
_AC_CLAUSE_LINE_RE = re.compile(r"^\s*(?:law|for|given|default|where|expect)\s+\S+", re.MULTILINE)
_AC_LAW_HEADER_RE = re.compile(r"^law\s+\S+$")
_MAX_AC_SKELETON_BYTES = 262_144
_AC_SUMMARY_BYTE_BUDGET = 3_600


def _extract_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def _iter_content_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for m in re.finditer(r"[^\W_]+(?:[_-][^\W_]+)*", str(text or "")):
        low = m.group(0).lower()
        if low in _STOPWORDS:
            continue
        if low in _TECH_SHORT_TERMS:
            tokens.append(low)
            continue
        if not any(ch.isalpha() for ch in low):
            continue
        if low.isascii():
            if len(low) >= 3:
                tokens.append(low)
        else:
            if len(low) >= 2:
                tokens.append(low)
    return tokens


def _content_words(text: str) -> set[str]:
    return set(_iter_content_tokens(text))


def _ranked_content_words(text: str, *, limit: int = 24) -> list[str]:
    counts: dict[str, int] = {}
    first_pos: dict[str, int] = {}
    for idx, tok in enumerate(_iter_content_tokens(text)):
        counts[tok] = counts.get(tok, 0) + 1
        if tok not in first_pos:
            first_pos[tok] = idx
    ranked = sorted(counts, key=lambda w: (-counts[w], first_pos[w]))
    return ranked[:limit]


def _is_cjk_char(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF
        or 0x3400 <= o <= 0x9FFF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


def _term_in_text(term: str, haystack_lower: str) -> bool:
    tl = term.lower()
    if not tl or not haystack_lower:
        return False
    if any(_is_cjk_char(ch) for ch in tl):
        return tl in haystack_lower
    return bool(re.search(rf"(?<!\w){re.escape(tl)}(?!\w)", haystack_lower))


# ---------------------------------------------------------------------------
# 2. SpectralStamp & O(1) Passive Stamper (`stamp_text`, `<1 ms`, 0 LLM calls)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpectralStamp:
    survey_version: str
    timestamp_utc: str
    agent_id: str
    model: str
    dominant_lens: str
    color: str
    wavelength_nm: str
    discipline: str
    watch_for: str
    purity: float
    lens_distribution: dict[str, float]
    probe_choices: dict[str, str]
    pole_distribution: dict[str, float]
    rework_risk_r: float
    bnd_pct: float
    raw_answers: dict[str, str]
    signal_strength: str = "measured"


def stamp_text(
    text: str,
    *,
    agent_id: str = "agent",
    model: str = "unknown",
    timestamp_utc: str | None = None,
) -> SpectralStamp:
    """O(1) zero-LLM passive stamper: score ANY response text directly into the 4-color lens + 12-pole space."""
    ts = timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = str(text or "").strip()
    spec = _stdlib_assess_spectrum(body, f"{agent_id}_stamp.md")
    pole_raw = spec.get("pole_shares") or {}
    pole_dist = {p: round(float(pole_raw.get(p, 0.0)), 4) for p in _POLES_12}

    # Normalize pole shares by each lens's pole count (art has 2 poles vs 3 for science/craft/law).
    pole_means: dict[str, float] = {}
    for k in LENS_ORDER:
        poles_k = _POLE_TO_LENS[k]
        pole_means[k] = sum(float(pole_raw.get(p, 0.0)) for p in poles_k) / max(1, len(poles_k))
    pole_mean_total = sum(pole_means.values())

    lens_raw: dict[str, float] = {}
    cue_counts: dict[str, int] = {}
    for k in LENS_ORDER:
        pole_share = (pole_means[k] / pole_mean_total) if pole_mean_total > 0.0 else 0.0
        matches = _PASSIVE_LENS_PATTERNS[k].findall(body)
        hits = len(matches)
        uniq = len({m.lower() if isinstance(m, str) else " ".join(m).lower() for m in matches})
        cue_counts[k] = hits
        # Diminishing returns (log1p) prevent a single repeated buzzword from steamrolling distinct cues.
        cue_weight = 0.85 * math.log1p(hits) + 0.70 * math.log1p(uniq)
        lens_raw[k] = 0.15 + 1.15 * pole_share + cue_weight

    total_w = sum(lens_raw.values()) or 1.0
    lens_dist = {k: round(lens_raw[k] / total_w, 4) for k in LENS_ORDER}
    dominant = max(LENS_ORDER, key=lambda k: (lens_dist[k], cue_counts[k], -LENS_ORDER.index(k)))
    purity = round(max(0.0, min(1.0, (lens_dist[dominant] - 0.25) / 0.75)), 3)
    signal_strength = (
        "unmeasured"
        if (not body or (sum(cue_counts.values()) == 0 and pole_mean_total <= 0.0) or purity == 0.0)
        else "measured"
    )

    meta = LENSES[dominant]
    return SpectralStamp(
        survey_version=STAMP_VERSION,
        timestamp_utc=ts,
        agent_id=agent_id,
        model=model,
        dominant_lens=dominant,
        color=meta["color"],
        wavelength_nm=meta["nm"],
        discipline=meta["discipline"],
        watch_for=meta["watch_for"],
        purity=purity,
        lens_distribution=lens_dist,
        probe_choices={"passive_cues": ",".join(f"{k}={cue_counts[k]}" for k in LENS_ORDER)},
        pole_distribution=pole_dist,
        rework_risk_r=float(spec.get("rework_risk_r", 0.0)),
        bnd_pct=float(spec.get("bnd_pct", 0.0)),
        raw_answers={"response": body},
        signal_strength=signal_strength,
    )


def compare_stamps(a: SpectralStamp, b: SpectralStamp) -> dict[str, Any]:
    """Compute Fisher-Rao Riemannian geodesic distance on both lens & 12-pole simplices."""
    va = [max(1e-6, float(a.lens_distribution.get(k, 0.0))) for k in LENS_ORDER]
    vb = [max(1e-6, float(b.lens_distribution.get(k, 0.0))) for k in LENS_ORDER]
    lens_fr = compute_fisher_rao_distance(va, vb)

    pa = [max(1e-6, float(a.pole_distribution.get(p, 0.0))) for p in _POLES_12]
    pb = [max(1e-6, float(b.pole_distribution.get(p, 0.0))) for p in _POLES_12]
    pole_fr = compute_fisher_rao_distance(pa, pb)

    return {
        "agent_a": f"{a.agent_id}:{a.model}",
        "agent_b": f"{b.agent_id}:{b.model}",
        "same_dominant_lens": a.dominant_lens == b.dominant_lens,
        "choice_agreement": None,
        "lens_fisher_rao_rad": round(lens_fr.fisher_rao_rad, 4),
        "lens_normalized_distance": round(lens_fr.normalized_distance, 4),
        "pole_fisher_rao_rad": round(pole_fr.fisher_rao_rad, 4),
        "pole_normalized_distance": round(pole_fr.normalized_distance, 4),
    }


# ---------------------------------------------------------------------------
# 3. Skeleton Extraction: Explicit `.ac` OR Zero-`.ac` Valence-0 Lifting
# ---------------------------------------------------------------------------


def _is_explicit_ac_path_str(val: str) -> bool:
    s = val.strip()
    if not s or "\n" in s or "\r" in s or len(s) >= 260 or "\x00" in s:
        return False
    if s.startswith(("domain ", "law ", "#")):
        return False
    return s.lower().endswith(".ac")


def _utf8_bytes(text: str) -> int:
    return len(text) if text.isascii() else len(text.encode("utf-8", "replace"))


def _clip_utf8_prefix(text: str, max_bytes: int, suffix: str = "...") -> str:
    if max_bytes <= 0:
        return ""
    if _utf8_bytes(text) <= max_bytes:
        return text
    suf_b = _utf8_bytes(suffix)
    if max_bytes <= suf_b:
        return suffix[:max_bytes]
    budget = max_bytes - suf_b
    raw = text.encode("utf-8", "replace")
    head = raw[:budget].decode("utf-8", "ignore").rstrip(" \t")
    res = f"{head}{suffix}"
    while _utf8_bytes(res) > max_bytes and head:
        head = head[:-1]
        res = f"{head}{suffix}"
    return res


def _clip_utf8_middle(text: str, max_bytes: int, sep: str = "...") -> str:
    if max_bytes <= 0:
        return ""
    if _utf8_bytes(text) <= max_bytes:
        return text
    sep_b = _utf8_bytes(sep)
    if max_bytes <= sep_b + 2:
        return _clip_utf8_prefix(text, max_bytes, suffix=sep)
    avail = max_bytes - sep_b
    head_b = max(1, (avail + 1) // 2)
    tail_b = max(1, avail - head_b)
    raw = text.encode("utf-8", "replace")
    head = raw[:head_b].decode("utf-8", "ignore").rstrip(" \t")
    tail = raw[-tail_b:].decode("utf-8", "ignore").lstrip(" \t")
    res = f"{head}{sep}{tail}"
    while _utf8_bytes(res) > max_bytes and (head or tail):
        if len(head) >= len(tail) and head:
            head = head[:-1]
        elif tail:
            tail = tail[1:]
        res = f"{head}{sep}{tail}"
    return res


def _build_unique_display_labels(names: Sequence[str], max_bytes: int = 32) -> dict[str, str]:
    """Map every distinct name to a compact ``<= max_bytes`` UTF-8 label with ZERO collisions."""
    unique_names = list(dict.fromkeys(names))
    base: dict[str, str] = {}
    groups: dict[str, list[str]] = {}
    for name in unique_names:
        lbl = name if _utf8_bytes(name) <= max_bytes else _clip_utf8_middle(name, max_bytes, sep="...")
        base[name] = lbl
        groups.setdefault(lbl, []).append(name)

    used: set[str] = {lbl for lbl, members in groups.items() if len(members) == 1}
    resolved: dict[str, str] = {
        members[0]: lbl for lbl, members in groups.items() if len(members) == 1
    }
    for lbl, members in groups.items():
        if len(members) == 1:
            continue
        for name in members:
            digest = hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()
            cand = ""
            for hlen in (4, 6, 8, 12):
                tag = f"~{digest[:hlen]}"
                body_b = max(4, max_bytes - _utf8_bytes(tag))
                cand = f"{_clip_utf8_middle(name, body_b, sep='...')}{tag}"
                if cand not in used:
                    break
            idx = 1
            while cand in used:
                tag = f"~{idx}"
                body_b = max(4, max_bytes - _utf8_bytes(tag))
                cand = f"{_clip_utf8_middle(name, body_b, sep='...')}{tag}"
                idx += 1
            resolved[name] = cand
            used.add(cand)
    return resolved


def _first_non_comment_line(text: str) -> str:
    for ln in split_source_lines(text):
        st = ln.strip()
        if st and not st.startswith("#"):
            return st
    return ""


def _extract_domain_law_blocks(
    lines: Sequence[str],
) -> list[tuple[str, list[str], list[str], list[str]]]:
    """Collect complete ``(law_name, givens, wheres, expects)`` blocks without duplicating shared guards across expects."""
    blocks: list[tuple[str, list[str], list[str], list[str]]] = []
    cur_law = ""
    cur_givens: list[str] = []
    cur_wheres: list[str] = []
    cur_expects: list[str] = []
    in_law = False
    for raw in lines:
        st = raw.strip()
        if st.startswith("law "):
            if in_law:
                blocks.append((cur_law, cur_givens, cur_wheres, cur_expects))
            parts = st.split()
            cur_law = parts[1] if len(parts) >= 2 else ""
            cur_givens = []
            cur_wheres = []
            cur_expects = []
            in_law = True
        elif in_law:
            if st.startswith("given "):
                cur_givens.append(st[6:].strip())
            elif st.startswith("where "):
                cur_wheres.append(st[6:].strip())
            elif st.startswith("expect "):
                cur_expects.append(st)
    if in_law:
        blocks.append((cur_law, cur_givens, cur_wheres, cur_expects))
    return blocks


def _extract_domain_equation_units(
    dname: str,
    lines: Sequence[str],
) -> list[tuple[str, list[str], list[str], str]]:
    """Extract complete atomic ``(law_name, givens, wheres, expect_line)`` units regardless of clause order."""
    units: list[tuple[str, list[str], list[str], str]] = []
    for lname, givens, wheres, expects in _extract_domain_law_blocks(lines):
        for exp in expects:
            units.append((lname, givens, wheres, exp))
    return units


def _guard_text_stats(givens: Sequence[str], wheres: Sequence[str]) -> tuple[int, int, int, int]:
    """Compute ``(guard_bytes, short_bytes, n_long, overhead_bytes)`` in O(len(clauses)) with ZERO string joins."""
    if not givens and not wheres:
        return (0, 0, 0, 0)
    g_lens = [_utf8_bytes(g) for g in givens]
    w_lens = [_utf8_bytes(w) for w in wheres]
    item_sum = sum(g_lens) + sum(w_lens)
    overhead = 0
    n_parts = 0
    if g_lens:
        overhead += 6 + 2 * (len(g_lens) - 1)  # "given " + ", "
        n_parts += 1
    if w_lens:
        if len(w_lens) == 1:
            overhead += 6  # "where "
        else:
            overhead += 6 + 2 * len(w_lens) + 5 * (len(w_lens) - 1)  # "where " + "()" + " and "
        n_parts += 1
    if n_parts == 2:
        overhead += 3  # " | "
    short_b = sum(n for n in g_lens if n <= 48) + sum(n for n in w_lens if n <= 48)
    n_long = sum(1 for n in g_lens if n > 48) + sum(1 for n in w_lens if n > 48)
    return (item_sum + overhead, short_b, n_long, overhead)


def _assemble_guard_text(givens: Sequence[str], wheres: Sequence[str]) -> str:
    guard_parts: list[str] = []
    if givens:
        guard_parts.append("given " + ", ".join(givens))
    if wheres:
        if len(wheres) == 1:
            guard_parts.append(f"where {wheres[0]}")
        else:
            guard_parts.append("where " + " and ".join(f"({w})" for w in wheres))
    return " | ".join(guard_parts)


def _clip_guard_clauses(
    givens: Sequence[str],
    wheres: Sequence[str],
    max_bytes: int,
    *,
    guard_stats: tuple[int, int, int, int] | None = None,
) -> str | None:
    """Clip ONLY oversized guard clauses (>48 B) while preserving ALL short policy clauses (`<= 48` B) 100% verbatim.

    Returns ``None`` (never mangling or dropping a short distinguishing clause!) if the short clauses plus
    at least 16 bytes per oversized clause cannot fit inside *max_bytes*.
    """
    guard_b, short_b, n_long, overhead = (
        guard_stats if guard_stats is not None else _guard_text_stats(givens, wheres)
    )
    if guard_b == 0:
        return ""
    if guard_b <= max_bytes:
        return _assemble_guard_text(givens, wheres)
    if max_bytes < 16 or n_long == 0:
        return None
    payload_budget = max_bytes - overhead
    if payload_budget < short_b + n_long * 16:
        return None

    g_list = list(givens)
    w_list = list(wheres)
    items = [*g_list, *w_list]
    item_lens = [_utf8_bytes(x) for x in items]
    long_idxs = sorted((i for i, n in enumerate(item_lens) if n > 48), key=lambda i: item_lens[i])
    caps = list(item_lens)
    rem_b = payload_budget - short_b
    for pos, idx in enumerate(long_idxs):
        left = len(long_idxs) - pos
        share = rem_b // left
        if item_lens[idx] <= share:
            caps[idx] = item_lens[idx]
            rem_b -= item_lens[idx]
        else:
            base, extra = divmod(rem_b, left)
            for j, ridx in enumerate(long_idxs[pos:]):
                caps[ridx] = base + (1 if j < extra else 0)
            break
    clipped = [
        items[i] if item_lens[i] <= caps[i] else _clip_utf8_middle(items[i], caps[i], sep="...")
        for i in range(len(items))
    ]
    n_g = len(g_list)
    cand = _assemble_guard_text(clipped[:n_g], clipped[n_g:])
    return cand if _utf8_bytes(cand) <= max_bytes else None


def _format_atomic_equation(
    dlabel: str,
    multi_law: bool,
    llabel: str,
    givens: Sequence[str],
    wheres: Sequence[str],
    exp_line: str,
    *,
    max_bytes: int | None = None,
    guard_stats: tuple[int, int, int, int] | None = None,
) -> str | None:
    """Format one atomic ``(given, where) => expect`` line strictly within *max_bytes* UTF-8 bytes; NEVER clip ``expect`` or short clauses."""
    pfx = f"{dlabel}.{llabel}" if (multi_law and llabel) else dlabel
    stats = guard_stats if guard_stats is not None else _guard_text_stats(givens, wheres)
    guard_b = stats[0]
    pfx_b = _utf8_bytes(pfx)
    exp_b = _utf8_bytes(exp_line)

    if guard_b > 0:
        full_b = pfx_b + 6 + guard_b + exp_b  # ": " + " => "
        if max_bytes is None or full_b <= max_bytes:
            return f"{pfx}: {_assemble_guard_text(givens, wheres)} => {exp_line}"
        avail_guard = max_bytes - (pfx_b + 6 + exp_b)
        if avail_guard >= 16:
            clipped_guard = _clip_guard_clauses(givens, wheres, avail_guard, guard_stats=stats)
            if clipped_guard is not None:
                cand = f"{pfx}: {clipped_guard} => {exp_line}"
                if _utf8_bytes(cand) <= max_bytes:
                    return cand
        return None

    full_b = pfx_b + 2 + exp_b
    if max_bytes is None or full_b <= max_bytes:
        return f"{pfx}: {exp_line}"
    return None


def _fair_budget_ac_equations(dom_map: Mapping[str, str], byte_budget: int) -> list[str]:
    """Emit comment-free `.ac` equations fairly across all domains strictly within *byte_budget* UTF-8 bytes.

    Guarantees:
      1. Line splitting uses ``split_source_lines`` + linear C-speed ``.strip()`` (matching ``prism.ac.syntax``
         at line edges for ``\\u00a0``/``\\u2028`` indent while preserving ``\\u2028``/``\\u2029`` inside strings/comments).
      2. Guarded `expect` clauses stay atomically paired with all `given`/`where` clauses (any order, parenthesized).
      3. Distinct domains (and laws) get collision-free display labels.
      4. O(1)-budget preflight computes exact guard byte costs ONCE per law block (zero quadratic string duplication)
         and short-circuits immediately when total bytes exceed *byte_budget*.
      5. When clipping IS needed, only oversized guard clauses (`> 48` B) clip; short policy clauses (`<= 48` B) and
         complete `expect` clauses are NEVER truncated (unfit equations are omitted honestly).
      6. Total rendered UTF-8 bytes (including `  ` indent + newlines + footer) stays `<= byte_budget`,
         and omission footers count EVERY domain missing `>= 1` equation.
    """
    per_dom_lines: list[tuple[str, list[str]]] = []
    for dname, dsrc in dom_map.items():
        code_lines = [
            ln.rstrip()
            for ln in split_source_lines(dsrc)
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        per_dom_lines.append((dname, code_lines))
    if not per_dom_lines or byte_budget <= 0:
        return []

    def _line_cost(ln: str) -> int:
        return _utf8_bytes(ln) + 3  # "\n  " + line

    # Step A: Exact verbatim contract if it fits inside byte_budget (short-circuits immediately).
    verbatim_b = 0
    verbatim_fits = True
    for _, lines in per_dom_lines:
        for ln in lines:
            verbatim_b += _line_cost(ln)
            if verbatim_b > byte_budget:
                verbatim_fits = False
                break
        if not verbatim_fits:
            break
    if verbatim_fits:
        out: list[str] = []
        for _, lines in per_dom_lines:
            out.extend(lines)
        return out

    # Extract law blocks ONCE per domain (shared guards computed ONCE per law — zero quadratic duplication!).
    dom_order = [d for d, _ in per_dom_lines]
    dom_labels = _build_unique_display_labels(dom_order, max_bytes=32)
    # Each domain entry holds flat references to law-level guard metadata + expect lines.
    # Tuple per equation reference: (dname, dlabel, multi_law, llabel, pfx_b, givens, wheres, guard_stats, exp_line, exp_b)
    per_dom_eqs: list[
        list[tuple[str, str, bool, str, int, list[str], list[str], tuple[int, int, int, int], str, int]]
    ] = []
    total_per_dom: dict[str, int] = {}
    total_eqs = 0
    total_lines = 0

    for dname, lines in per_dom_lines:
        dlabel = dom_labels[dname]
        dlabel_b = _utf8_bytes(dlabel)
        blocks = _extract_domain_law_blocks(lines)
        law_names = list(dict.fromkeys(b[0] for b in blocks if b[0] and b[3]))
        multi_law = len(law_names) > 1
        law_labels = _build_unique_display_labels(law_names, max_bytes=28) if multi_law else {}
        dom_refs: list[
            tuple[str, str, bool, str, int, list[str], list[str], tuple[int, int, int, int], str, int]
        ] = []
        for lname, givens, wheres, expects in blocks:
            if not expects:
                continue
            llabel = law_labels.get(lname, lname) if multi_law else ""
            pfx_b = dlabel_b + ((1 + _utf8_bytes(llabel)) if (multi_law and llabel) else 0)
            g_stats = _guard_text_stats(givens, wheres)
            for exp_line in expects:
                dom_refs.append(
                    (dname, dlabel, multi_law, llabel, pfx_b, givens, wheres, g_stats, exp_line, _utf8_bytes(exp_line))
                )
        per_dom_eqs.append(dom_refs)
        total_per_dom[dname] = len(dom_refs)
        total_eqs += len(dom_refs)
        total_lines += len(lines)

    # Step B: Zero-allocation preflight — check exact unclipped byte total and short-circuit immediately if > byte_budget!
    all_unclipped_bytes = 0
    all_unclipped_fit = True
    for dom_refs in per_dom_eqs:
        for _, _, _, _, pfx_b, _, _, g_stats, _, exp_b in dom_refs:
            guard_b = g_stats[0]
            eq_b = (pfx_b + 6 + guard_b + exp_b + 3) if guard_b > 0 else (pfx_b + 2 + exp_b + 3)
            all_unclipped_bytes += eq_b
            if all_unclipped_bytes > byte_budget:
                all_unclipped_fit = False
                break
        if not all_unclipped_fit:
            break

    max_rounds = max((len(dom_refs) for dom_refs in per_dom_eqs), default=0)

    def _iter_round_robin():
        for rnd in range(max_rounds):
            for dom_refs in per_dom_eqs:
                if rnd < len(dom_refs):
                    yield dom_refs[rnd]

    if all_unclipped_fit:
        unclipped: list[str] = []
        for _, dlabel, multi_law, llabel, _, givens, wheres, g_stats, exp_line, _ in _iter_round_robin():
            formatted = _format_atomic_equation(
                dlabel, multi_law, llabel, givens, wheres, exp_line, max_bytes=None, guard_stats=g_stats
            )
            if formatted is not None:
                unclipped.append(formatted)
        omitted_aux = max(0, total_lines - total_eqs)
        all_footer = (
            f"# ... ({omitted_aux} input/declaration line(s) omitted; all {total_eqs} equation(s) shown)"
            if omitted_aux > 0
            else ""
        )
        if all_footer and all_unclipped_bytes + _line_cost(all_footer) <= byte_budget:
            return [*unclipped, all_footer]
        return unclipped

    # Step C: Budget genuinely exceeded — lazy round-robin with clause-preserving guard clipping & exact omission footer.
    n_dom = len(per_dom_lines)
    worst_footer = f"# ... ({total_eqs} equation(s) across {n_dom} domain(s) omitted; budget={byte_budget} bytes)"
    omission_reserve = _line_cost(worst_footer)
    eq_cap = max(0, byte_budget - omission_reserve) if byte_budget > omission_reserve + 40 else byte_budget
    per_unit_guard_cap = max(240, eq_cap // max(1, min(total_eqs, 12))) if total_eqs > 1 else eq_cap

    out = []
    used = 0
    emitted_eqs = 0
    emitted_per_dom: dict[str, int] = {d: 0 for d in dom_order}
    skipped: list[
        tuple[str, str, bool, str, int, list[str], list[str], tuple[int, int, int, int], str, int]
    ] = []
    skipped_overflow = False

    for item in _iter_round_robin():
        dname, dlabel, multi_law, llabel, pfx_b, givens, wheres, g_stats, exp_line, exp_b = item
        rem_budget = eq_cap - used - 3
        guard_b, short_b, n_long, overhead = g_stats
        min_needed = (
            (pfx_b + 6 + exp_b + (guard_b if n_long == 0 else min(guard_b, overhead + short_b + n_long * 16)))
            if guard_b > 0
            else (pfx_b + 2 + exp_b)
        )
        if rem_budget < min_needed:
            if len(skipped) < 32:
                skipped.append(item)
            else:
                skipped_overflow = True
            continue
        slot_cap = (
            min(rem_budget, max(per_unit_guard_cap, exp_b + 160, min_needed))
            if guard_b > 0 and total_eqs > 1
            else rem_budget
        )
        entry = _format_atomic_equation(
            dlabel,
            multi_law,
            llabel,
            givens,
            wheres,
            exp_line,
            max_bytes=slot_cap,
            guard_stats=g_stats,
        )
        if entry is None:
            if len(skipped) < 32:
                skipped.append(item)
            else:
                skipped_overflow = True
            continue
        out.append(entry)
        used += _line_cost(entry)
        emitted_eqs += 1
        emitted_per_dom[dname] += 1

    # Reclaim omission_reserve ONLY if ALL skipped items fit cleanly inside full byte_budget (zero omissions!).
    if skipped and not skipped_overflow and eq_cap < byte_budget and len(skipped) * 10 <= byte_budget - used:
        trial_entries: list[tuple[str, str]] = []
        trial_used = used
        for dname, dlabel, multi_law, llabel, pfx_b, givens, wheres, g_stats, exp_line, exp_b in skipped:
            rem_full = byte_budget - trial_used - 3
            if rem_full < pfx_b + 2 + exp_b:
                trial_entries = []
                break
            entry = _format_atomic_equation(
                dlabel,
                multi_law,
                llabel,
                givens,
                wheres,
                exp_line,
                max_bytes=rem_full,
                guard_stats=g_stats,
            )
            if entry is None:
                trial_entries = []
                break
            trial_entries.append((dname, entry))
            trial_used += _line_cost(entry)
        if len(trial_entries) == len(skipped):
            for dname, entry in trial_entries:
                out.append(entry)
                emitted_eqs += 1
                emitted_per_dom[dname] += 1
            used = trial_used

    omitted_eqs = max(0, total_eqs - emitted_eqs)
    affected_doms = sum(1 for d in dom_order if emitted_per_dom[d] < total_per_dom[d])
    if omitted_eqs > 0:
        if affected_doms > 0:
            footer = f"# ... ({omitted_eqs} equation(s) across {affected_doms} domain(s) omitted; budget={byte_budget} bytes)"
        else:
            footer = f"# ... ({omitted_eqs} equation(s) omitted; budget={byte_budget} bytes)"
    else:
        omitted_aux = max(0, total_lines - emitted_eqs)
        footer = (
            f"# ... ({omitted_aux} input/declaration line(s) omitted; all {emitted_eqs} equation(s) shown)"
            if omitted_aux > 0
            else ""
        )
    if footer and used + _line_cost(footer) <= byte_budget:
        out.append(footer)
    return out


def _has_ac_contract_intent(raw_text: str, first_code: str, source_label: str) -> bool:
    """Detect whether *raw_text* is intended as a Prism `.ac` contract (even if empty, comment-only, or malformed)."""
    if source_label and str(source_label).strip().lower().endswith(".ac"):
        return True
    if not first_code:
        return False
    if _AC_DOMAIN_HEADER_RE.fullmatch(first_code):
        return True
    if _AC_DOMAIN_INTENT_RE.fullmatch(first_code):
        return True
    if first_code == "domain":
        return True
    if re.match(r"^domain(?:\s|$)", first_code) and _AC_CLAUSE_LINE_RE.search(raw_text):
        return True
    if re.match(r"^law(?:\s|$)", first_code) and re.search(
        r"^\s*(?:for|given|default|where|expect)\s+\S+", raw_text, re.MULTILINE
    ):
        return True
    return False


def extract_ac_skeleton(
    ac_source: str | Path,
    *,
    basis_answer: str = "",
    allow_file_read: bool = True,
    source_name: str | None = None,
) -> dict[str, Any]:
    """Extract an immutable AC domain skeleton (multi-domain `.ac` via `prism.ac.parse_domains`, or plain-English clauses)."""
    raw_text = ""
    source_label = (Path(source_name).name or source_name) if source_name else "inline"
    if not allow_file_read:
        if isinstance(ac_source, Path):
            raise ValueError("File reading is disabled (allow_file_read=False); pass inline .ac text.")
        raw_text = str(ac_source or "")
    elif isinstance(ac_source, Path):
        p = ac_source.expanduser()
        if not p.exists():
            raise FileNotFoundError(f"AC file not found: {ac_source}")
        loaded, _, err = safe_read_regular_file(
            p,
            max_bytes=_MAX_AC_SKELETON_BYTES,
            follow_symlink=True,
            strict_utf8=False,
        )
        if loaded is None:
            raise ValueError(err or f"Cannot read AC file: {ac_source}")
        raw_text = loaded
        source_label = str(p.name)
    elif isinstance(ac_source, str) and _is_explicit_ac_path_str(ac_source):
        p = Path(ac_source.strip()).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"AC file not found: {ac_source.strip()}")
        loaded, _, err = safe_read_regular_file(
            p,
            max_bytes=_MAX_AC_SKELETON_BYTES,
            follow_symlink=True,
            strict_utf8=False,
        )
        if loaded is None:
            raise ValueError(err or f"Cannot read AC file: {ac_source.strip()}")
        raw_text = loaded
        source_label = str(p.name)
    elif (
        isinstance(ac_source, str)
        and "\n" not in ac_source
        and "\r" not in ac_source
        and len(ac_source) < 260
        and ac_source.strip()
        and Path(ac_source.strip()).expanduser().is_file()
    ):
        p = Path(ac_source.strip()).expanduser()
        loaded, _, err = safe_read_regular_file(
            p,
            max_bytes=_MAX_AC_SKELETON_BYTES,
            follow_symlink=True,
            strict_utf8=False,
        )
        if loaded is None:
            raise ValueError(err or f"Cannot read contract file: {ac_source.strip()}")
        raw_text = loaded
        source_label = str(p.name)
    else:
        raw_text = str(ac_source or "")

    raw_text = raw_text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    basis_lower = str(basis_answer or "").lower()
    basis_sents = _extract_sentences(basis_answer) if basis_answer else []
    basis_claim = basis_sents[0] if basis_sents else ""

    first_code = _first_non_comment_line(raw_text)
    if _has_ac_contract_intent(raw_text, first_code, source_label):
        from prism import ac as prism_ac

        diag = prism_ac.diagnose_ac(raw_text, probe_limit=4)
        try:
            dom_map = prism_ac.parse_domains(raw_text)
        except ValueError as exc:
            first_f = (diag.get("findings") or [None])[0]
            hint = f" ({first_f['message']} Fix: {first_f['fix']})" if first_f else ""
            raise ValueError(f"Invalid .ac contract ({source_label}): {exc}{hint}") from exc
        domain_names = list(dom_map.keys())
        domain_field = domain_names[0] if len(domain_names) == 1 else ", ".join(domain_names)

        law_summaries: list[dict[str, Any]] = []
        domain_summaries: list[dict[str, Any]] = []
        out_freq: dict[str, int] = {}
        out_order: dict[str, int] = {}
        in_freq: dict[str, int] = {}
        in_order: dict[str, int] = {}
        seen_idx = 0

        for dname, dsrc in dom_map.items():
            drep = (diag.get("domains") or {}).get(dname) or {}
            d_inputs: list[str] = []
            d_outputs: list[str] = []
            try:
                _, laws = prism_ac.parse(dsrc)
            except ValueError as exc:
                dom_f = next(
                    (f for f in (diag.get("findings") or []) if f.get("domain") == dname and f.get("severity") == "FAIL"),
                    None,
                )
                hint = f" ({dom_f['message']} Fix: {dom_f['fix']})" if dom_f else ""
                raise ValueError(f"Invalid .ac domain {dname!r} ({source_label}): {exc}{hint}") from exc
            for law in laws:
                in_keys: list[str] = []
                exp_keys: list[str] = []
                in_samples: dict[str, list[str]] = {}
                for inp, exp in law.cases:
                    for k, v in inp.items():
                        if k not in in_keys:
                            in_keys.append(k)
                        if k not in d_inputs:
                            d_inputs.append(k)
                        in_freq[k] = in_freq.get(k, 0) + 1
                        if k not in in_order:
                            in_order[k] = seen_idx
                            seen_idx += 1
                        vals = in_samples.setdefault(k, [])
                        sv = str(v)
                        if sv not in vals and len(vals) < 6:
                            vals.append(sv)
                    for k in exp:
                        if k not in exp_keys:
                            exp_keys.append(k)
                        if k not in d_outputs:
                            d_outputs.append(k)
                        out_freq[k] = out_freq.get(k, 0) + 1
                        if k not in out_order:
                            out_order[k] = seen_idx
                            seen_idx += 1
                sample_in, sample_exp = law.cases[0] if law.cases else ({}, {})
                law_summaries.append({
                    "domain": dname,
                    "name": law.name,
                    "defaults": {k: str(v) for k, v in law.defaults.items()},
                    "case_count": len(law.cases),
                    "inputs": sorted(in_keys),
                    "input_samples": {k: in_samples[k] for k in sorted(in_samples)},
                    "expects": sorted(exp_keys),
                    "sample_case": {
                        "in": {k: str(v) for k, v in sample_in.items()},
                        "expect": {k: str(v) for k, v in sample_exp.items()},
                    },
                })
            postures = sorted({
                str(st.get("posture", ""))
                for st in (drep.get("outputs") or {}).values()
                if st.get("posture")
            })
            dom_codes = sorted({
                str(f["code"])
                for f in (diag.get("findings") or [])
                if f.get("domain") == dname and f.get("severity") in ("FAIL", "WARN")
            })
            domain_summaries.append({
                "domain": dname,
                "ok": bool(drep.get("ok", bool(laws))),
                "laws": len(laws),
                "records": int(drep.get("records", 0)),
                "inputs": d_inputs,
                "outputs": d_outputs,
                "postures": postures,
                "finding_codes": dom_codes,
            })

        # Structural + frequency/appearance-order vocabulary (outputs first, then inputs; no alpha clip).
        ranked_outs = sorted(out_freq, key=lambda k: (-out_freq[k], out_order[k]))
        ranked_ins = sorted(
            (k for k in in_freq if k not in out_freq),
            key=lambda k: (-in_freq[k], in_order[k]),
        )
        vocab = (ranked_outs + ranked_ins)[:64]
        covered = [v for v in vocab if _term_in_text(v, basis_lower)]
        untouched = [v for v in vocab if v not in covered]

        sm = diag.get("summary") or {}
        top_codes = sorted({
            str(f["code"])
            for f in (diag.get("findings") or [])
            if f.get("severity") in ("FAIL", "WARN")
        })
        doctor_summary = {
            "verdict": diag.get("verdict", "PASS"),
            "domains": int(sm.get("domains", len(domain_names))),
            "domains_ok": int(sm.get("domains_ok", len(domain_names))),
            "domains_failed": int(sm.get("domains_failed", 0)),
            "laws": int(sm.get("laws", len(law_summaries))),
            "records": int(sm.get("records", 0)),
            "holes": int(sm.get("holes", 0)),
            "top_codes": top_codes,
        }

        header_bits = (
            f"doctor={doctor_summary['verdict']}, "
            f"domains={doctor_summary['domains']}, "
            f"laws={doctor_summary['laws']}, "
            f"records={doctor_summary['records']}"
        )
        if top_codes:
            header_bits += f", codes={','.join(top_codes[:4])}"
        dom_disp_map = _build_unique_display_labels(domain_names, max_bytes=32)
        header_dom_raw = (
            dom_disp_map[domain_names[0]]
            if len(domain_names) == 1
            else (
                ", ".join(dom_disp_map[d] for d in domain_names)
                if len(domain_names) <= 6
                else f"{', '.join(dom_disp_map[d] for d in domain_names[:5])}, ... (+{len(domain_names) - 5} more)"
            )
        )
        header_dom = _clip_utf8_prefix(header_dom_raw, 32)
        source_disp = _clip_utf8_prefix(source_label, 24)
        header_line = _clip_utf8_prefix(f"AC Domain: {header_dom} ({source_disp}) | {header_bits}", 120)

        code_lines_raw = [
            ln.rstrip()
            for ln in split_source_lines(raw_text)
            if ln.strip() and not ln.lstrip().startswith("#")
        ]
        raw_code_bytes = sum(_utf8_bytes(ln) for ln in code_lines_raw) + max(0, len(code_lines_raw) - 1)
        # Strict <= 900-token (<= 3,600 UTF-8 byte) hard cap for BOTH single- and multi-domain contracts.
        total_cap = _AC_SUMMARY_BYTE_BUDGET
        if len(domain_names) > 1 and raw_code_bytes >= 1_200:
            total_cap = min(total_cap, raw_code_bytes)

        # Step 1: Allocate guarded equations FIRST so optional index rows NEVER crowd out real equations!
        fixed_overhead = _utf8_bytes(header_line) + 15  # "\nExact AC Laws:"
        eq_avail = max(0, total_cap - fixed_overhead)
        raw_eq_lines = _fair_budget_ac_equations(dom_map, eq_avail)
        eq_used = sum(_utf8_bytes(ln) + 3 for ln in raw_eq_lines)

        # Step 2: Add optional compact law index ONLY from leftover UTF-8 byte budget (skipping tiny contracts <= 500 bytes).
        index_lines: list[str] = []
        leftover = total_cap - fixed_overhead - eq_used
        if raw_code_bytes > 500 and len(law_summaries) <= 12 and leftover >= 120:
            index_cap = min(leftover, 1_000)
            idx_used = 0
            for ls in law_summaries:
                in_parts: list[str] = []
                for k in ls["inputs"][:6]:
                    svals = [
                        _clip_utf8_prefix(sv, 24)
                        for sv in ls["input_samples"].get(k, [])[:4]
                    ]
                    in_parts.append(f"{k}∈[{','.join(svals)}]")
                if len(ls["inputs"]) > 6:
                    in_parts.append(f"+{len(ls['inputs']) - 6} more")
                in_desc = ", ".join(in_parts)
                exp_desc = ", ".join(ls["expects"][:6])
                dom_pfx = f"{dom_disp_map[ls['domain']]}." if len(domain_names) > 1 else ""
                row = _clip_utf8_prefix(
                    f"  - law `{dom_pfx}{_clip_utf8_prefix(ls['name'], 28)}` ({ls['case_count']} cases): inputs({in_desc}) -> expect({exp_desc})",
                    180,
                )
                row_b = _utf8_bytes(row) + 1
                if idx_used + row_b > index_cap:
                    break
                index_lines.append(row)
                idx_used += row_b
                if ls["defaults"]:
                    drow = f"    defaults: {ls['defaults']}"
                    drow_b = _utf8_bytes(drow) + 1
                    if _utf8_bytes(drow) <= 160 and idx_used + drow_b <= index_cap:
                        index_lines.append(drow)
                        idx_used += drow_b

        lines = [header_line, *index_lines]
        if raw_eq_lines:
            lines.append("Exact AC Laws:")
            lines.extend(f"  {ln}" for ln in raw_eq_lines)
        return {
            "mode": "prism_ac",
            "source": source_label,
            "domain": domain_field,
            "domains": domain_names,
            "domain_summaries": domain_summaries,
            "doctor_summary": doctor_summary,
            "laws": law_summaries,
            "clauses": lines,
            "vocab": vocab,
            "covered_vocab": covered,
            "untouched_vocab": untouched,
            "missing_axes": [],
            "basis_claim": basis_claim,
            "summary_text": "\n".join(lines),
        }

    clauses = [ln.strip().lstrip("-*• ").strip() for ln in split_source_lines(raw_text) if ln.strip()]
    vocab = _ranked_content_words(raw_text, limit=24)
    covered = [v for v in vocab if _term_in_text(v, basis_lower)]
    untouched = [v for v in vocab if v not in covered]
    summary_lines = [f"AC Contract ({source_label}):"] + [f"  - {c}" for c in clauses]
    return {
        "mode": "prose_ac",
        "source": source_label,
        "domain": source_label,
        "domains": [],
        "domain_summaries": [],
        "doctor_summary": None,
        "laws": [],
        "clauses": clauses,
        "vocab": vocab,
        "covered_vocab": covered,
        "untouched_vocab": untouched,
        "missing_axes": [],
        "basis_claim": basis_claim,
        "summary_text": "\n".join(summary_lines),
    }


def extract_implicit_skeleton(
    question: str,
    *,
    basis_answer: str = "",
) -> dict[str, Any]:
    """Zero-.ac Valence-0 skeleton lifter (`<1 ms`, 0 LLM calls).

    When no `.ac` file is supplied, extracts stated facts/numbers/stakeholders from the bare
    question, detects which higher-order Valence-0 axes (`who / why / when / where / authority /
    reversibility`) are UNSTATED (and which ones the basis silently assumed), and flags thin
    boundary density (`BND`) in the basis answer so O(1) modulation has explicit rails.
    """
    q_text = str(question or "").strip()
    b_text = str(basis_answer or "").strip()
    empty_input = (not q_text) or (not b_text)
    q_words = _ranked_content_words(q_text, limit=24)
    b_lower = b_text.lower()

    stated_axes: dict[str, list[str]] = {}
    missing_axes: list[str] = []
    for axis, (_desc, pat) in _VALENCE0_AXIS_PATTERNS.items():
        hits = sorted({m.group(0).strip().lower() for m in pat.finditer(q_text) if m.group(0).strip()})
        if hits:
            stated_axes[axis] = hits[:6]
        else:
            missing_axes.append(axis)

    basis_assumed_axes: dict[str, list[str]] = {}
    if b_text:
        for axis in missing_axes:
            _, pat = _VALENCE0_AXIS_PATTERNS[axis]
            bhits = sorted({m.group(0).strip().lower() for m in pat.finditer(b_text) if m.group(0).strip()})
            if bhits:
                basis_assumed_axes[axis] = bhits[:6]

    # Extract concrete numeric/rational/semver/unit/quoted constraints stated in the question
    seen_c: dict[str, None] = {}
    for m in _CONCRETE_CONSTRAINT_RE.finditer(q_text):
        tok = m.group(0).strip()
        if tok and tok not in seen_c:
            seen_c[tok] = None
            if len(seen_c) >= 12:
                break
    concrete_constraints = list(seen_c.keys())

    covered = [w for w in q_words if _term_in_text(w, b_lower)]
    untouched = [w for w in q_words if w not in covered]
    basis_sents = _extract_sentences(b_text) if b_text else []
    basis_claim = basis_sents[0] if basis_sents else ""

    basis_bnd_pct = 0.0
    if b_text:
        spec = _stdlib_assess_spectrum(b_text, "implicit_basis.md")
        basis_bnd_pct = float(spec.get("bnd_pct", 0.0))

    lines = [
        "Auto-Lifted Valence-0 Skeleton (zero-.ac mode — inferred from question + basis):",
    ]
    if empty_input:
        missing_parts = [p for p, v in (("question", q_text), ("basis_answer", b_text)) if not v]
        lines.append(f"  - WARNING                     : empty input ({', '.join(missing_parts)})")
    lines.append(f"  - Stated concrete constraints : {', '.join(concrete_constraints) or '(none numeric/quoted)'}")
    if stated_axes:
        axes_str = "; ".join(f"{ax}=[{', '.join(vals)}]" for ax, vals in stated_axes.items())
        lines.append(f"  - Stated Valence-0 axes       : {axes_str}")
    if missing_axes:
        miss_desc = ", ".join(f"{ax} ({_VALENCE0_AXIS_PATTERNS[ax][0]})" for ax in missing_axes)
        lines.append(f"  - UNSTATED Valence-0 axes     : {miss_desc}")
    if basis_assumed_axes:
        ass_str = "; ".join(f"{ax}=[{', '.join(vals)}]" for ax, vals in basis_assumed_axes.items())
        lines.append(f"  - Basis silently assumed axes : {ass_str}")
    if b_text:
        bnd_flag = " [LOW BOUNDARY DENSITY -> Violet/Law must test silent assumptions!]" if basis_bnd_pct < 3.5 else ""
        lines.append(f"  - Basis boundary density (BND): {basis_bnd_pct:.1f}%{bnd_flag}")

    return {
        "mode": "implicit_valence0",
        "source": "auto-lifted",
        "domain": "implicit_valence0",
        "empty_input": empty_input,
        "laws": [],
        "clauses": lines,
        "vocab": q_words,
        "covered_vocab": covered,
        "untouched_vocab": untouched,
        "stated_axes": stated_axes,
        "missing_axes": missing_axes,
        "basis_assumed_axes": basis_assumed_axes,
        "concrete_constraints": concrete_constraints,
        "basis_bnd_pct": basis_bnd_pct,
        "basis_claim": basis_claim,
        "summary_text": "\n".join(lines),
    }


# ---------------------------------------------------------------------------
# 4. O(1) Harmonic Modulation Prompt, Parser & Mechanical Verification
# ---------------------------------------------------------------------------


def _normalize_boundary_probes(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [x.strip() for x in raw if isinstance(x, str) and x.strip()]
    if isinstance(raw, str) and raw.strip():
        out: list[str] = []
        for ln in raw.splitlines():
            cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", ln).strip()
            if cleaned:
                out.append(cleaned)
        return out
    return []


def build_modulation_prompt(
    question: str,
    basis_answer: str,
    basis_fp: SpectralStamp,
    ac_skeleton: Mapping[str, Any],
    *,
    membrane: Mapping[str, Any] | None = None,
    scope: str = "auto",
    include_boundary_probes: bool | None = None,
) -> tuple[str, list[str]]:
    """Build ONE O(1) structured prompt that modulates a single stamped basis into the 3 missing bands.

    Optional architectural Membrane (`E_M`, `∂M`, `I_M`), Valence-0 scope routing (`auto | surgical | wide`),
    and executable `boundary_probes` remain 100% opt-in so existing 4-argument callers stay unchanged.
    """
    missing_lenses = [k for k in LENS_ORDER if k != basis_fp.dominant_lens]
    is_zero_ac = ac_skeleton.get("mode") == "implicit_valence0"
    req_scope = str(scope or "auto").strip().lower()
    membrane_active = (membrane is not None) or (req_scope != "auto")
    probes_active = (
        bool(include_boundary_probes)
        if include_boundary_probes is not None
        else membrane_active
    )
    scope_info = (
        recommend_scope(question, membrane=membrane, requested_scope=req_scope)
        if membrane_active
        else None
    )

    keys_list = [
        *(["inferred_ac"] if is_zero_ac else []),
        *(["membrane_partition"] if membrane_active else []),
        *missing_lenses,
        "white_light",
        *(["boundary_probes"] if probes_active else []),
    ]

    def _schema_placeholder(key: str) -> str:
        if key == "inferred_ac":
            return '"inferred_ac": "3 concise lines: Stakeholders | Hard Invariants | Unstated Premise"'
        if key == "membrane_partition":
            return '"membrane_partition": "E_M (exterior seam) | dM (boundary ABI to preserve) | I_M (interior leaf guard)"'
        if key == "boundary_probes":
            return '"boundary_probes": ["concrete edge-case input/assertion 1", "concrete edge-case input/assertion 2"]'
        return f'"{key}": "2-4 crisp sentences..."'

    keys_example = ", ".join(_schema_placeholder(k) for k in keys_list)
    untouched = ", ".join(ac_skeleton.get("untouched_vocab") or []) or "(all explicit terms touched)"
    header_label = (
        "AUTO-LIFTED VALENCE-0 SKELETON (ZERO-.AC MODE)"
        if is_zero_ac
        else "IMMUTABLE AC DOMAIN SKELETON"
    )
    lines = [
        "You are a Prism O(1) Harmonic Spectrum Modulator.",
        "Instead of spawning 4 separate agents, you have ONE stamped basis answer and ONE problem skeleton.",
        "Copy the skeleton's exact structure and modulate the basis answer strictly into the 3 missing complementary bands.",
        "",
        "=== QUESTION ===",
        question.strip(),
        "",
        f"=== {header_label} ===",
        str(ac_skeleton.get("summary_text") or "").strip(),
        f"Question/AC terms untouched by basis: {untouched}",
    ]
    if membrane_active and scope_info is not None:
        mem_text = str(
            (membrane.get("rendered_block") or membrane.get("summary_text") or "")
            if isinstance(membrane, Mapping)
            else ""
        ).strip()
        if mem_text:
            lines.extend(["", mem_text])
        lines.extend(["", "=== VALENCE-0 SCOPE & MEMBRANE CONTRACT (E_M / ∂M / I_M) ==="])
        if scope_info["scope"] == "surgical":
            lines.append(
                f"Scope Mode: SURGICAL ({scope_info['reason']}) — narrow single-seam change: freeze ∂M "
                "signatures, existing error-message formats, and shared helpers unless explicitly required."
            )
        else:
            lines.append(
                f"Scope Mode: WIDE ({scope_info['reason']}) — cross-membrane architectural sweep permitted: "
                "update owning E_M base seams, shared registries, and coordinated call sites while keeping ∂M explicit."
            )
        lines.append(
            "Non-Suppression Rule: partitioning into E_M (exterior shared seam), ∂M (boundary ABI contract), "
            "and I_M (interior leaf residual) is additive — fixing E_M must NEVER weaken or bypass an I_M "
            "leaf guard, and keeping an I_M guard must NEVER silently break ∂M."
        )

    lines.extend([
        "",
        f"=== SINGLE-BAND BASIS (ALREADY STAMPED: [{basis_fp.color.upper()} · {basis_fp.discipline}]) ===",
        basis_answer.strip(),
        "",
        "=== REQUIRED COMPLEMENTARY MODULATIONS ===",
    ])
    if is_zero_ac:
        lines.append(
            "- `inferred_ac`: First lift a 3-line implicit AC contract BEFORE modulating: "
            "(1) Distinct stakeholder trees (`who`), (2) Hard invariants / failure modes that cannot silently break, "
            "(3) Open/unstated Valence-0 premises (`why / who owns the call / when`)."
        )
    if membrane_active:
        lines.append(
            "- `membrane_partition`: Partition the solution cleanly into `E_M` (exterior shared seam), "
            "`dM` (boundary ABI / public contract to preserve), and `I_M` (interior leaf edge-case guard)."
        )
    for k in missing_lenses:
        lines.append(f"- `{k}` ({LENSES[k]['color']} · {LENSES[k]['discipline']}): {_MODULATION_DIRECTIVES[k]}")
    if probes_active:
        lines.append(
            "- `boundary_probes`: List 2-3 concrete, executable edge-case inputs or assertions targeting "
            "silent `I_M` leaf defects (wrong type, empty/degenerate, extreme length) and `∂M` ABI contracts."
        )
    lines.extend([
        "",
        "Rules:",
        "1. Preserve every stated constraint/law—do NOT drift to a different problem.",
        "2. Do NOT repeat the basis answer's boilerplate; each modulated band MUST express ONLY the concrete delta, guard, simplification, or reframing unique to its lens.",
        "3. Keep channels strictly orthogonal: surface unstated higher-order premises in each band's OWN voice (never bleed Violet/Law contract jargon into Amber/Craft or Magenta/Art).",
        "4. `white_light` must be 4-6 crisp sentences: **Decision** (what holds across all 4 bands), **3 Band Deltas** tagged by `[Color/Lens]`, and **Missing Higher-Order Premise** (who/what/where/when/why/how).",
        f"5. Output STRICT JSON only (no markdown fences) with exact keys: {{{keys_example}}}",
    ])
    return "\n".join(lines), missing_lenses


def parse_modulation_json(raw_text: str, expected_lenses: Sequence[str]) -> dict[str, Any]:
    """Parse JSON returned by the O(1) modulator cleanly even with fences or trailing `{key}` prose."""
    txt = str(raw_text or "").strip()
    if not txt:
        return {}
    wanted_keys = ("inferred_ac", "membrane_partition", *expected_lenses, "white_light")
    lens_set = frozenset(expected_lenses)
    decoder = json.JSONDecoder()

    def _extract_fields(obj: Any) -> dict[str, Any]:
        if not isinstance(obj, dict):
            return {}
        out: dict[str, Any] = {}
        for k in wanted_keys:
            if k in obj and obj[k] is not None:
                val = obj[k]
                if isinstance(val, list):
                    s = "\n".join(str(x) for x in val).strip()
                elif isinstance(val, dict):
                    s = json.dumps(val, ensure_ascii=False).strip()
                else:
                    s = str(val).strip()
                if s:
                    out[k] = s
        if "boundary_probes" in obj and obj["boundary_probes"] is not None:
            probes = _normalize_boundary_probes(obj["boundary_probes"])
            if probes:
                out["boundary_probes"] = probes
        return out

    def _score(cand: Mapping[str, Any]) -> tuple[int, int, int]:
        lens_hits = sum(1 for k in lens_set if k in cand)
        has_wl = 1 if "white_light" in cand else 0
        return (lens_hits, has_wl, len(cand))

    best: dict[str, Any] = {}
    best_score = (0, 0, 0)
    search_pools: list[str] = []
    if "```" in txt:
        for blk in re.findall(r"```(?:json)?\s*(.*?)\s*```", txt, flags=re.DOTALL):
            if "{" in blk:
                search_pools.append(blk)
    search_pools.append(txt)

    for pool in search_pools:
        pos = 0
        n = len(pool)
        while pos < n:
            idx = pool.find("{", pos)
            if idx == -1:
                break
            try:
                obj, end_idx = decoder.raw_decode(pool, idx)
            except (json.JSONDecodeError, ValueError):
                pos = idx + 1
                continue
            cand = _extract_fields(obj)
            sc = _score(cand)
            if sc > best_score:
                best = cand
                best_score = sc
            pos = max(idx + 1, end_idx)
    return best


def _unwrap_inline_markdown(text: str, *, unwrap_backticks: bool = False) -> str:
    """Unwrap balanced inline Markdown spans in O(N) time (`<= 4` passes), protecting code spans & math exponentiation."""
    raw = str(text or "")
    if not any(ch in raw for ch in ("*", "_", "~", "`")):
        return raw
    parts = _INLINE_BACKTICK_SPLIT_RX.split(raw)
    for idx in range(0, len(parts), 2):
        seg = parts[idx]
        if not seg or not any(ch in seg for ch in ("*", "_", "~")):
            continue
        exp_masks: list[str] = []
        had_nul = False
        if "**" in seg:
            had_nul = "\x00" in seg
            if had_nul:
                seg = seg.replace("\x00", "\x00\x00")

            def _mask_exp(m: re.Match[str]) -> str:
                if m.group(2):
                    # Immediately followed by `**` (e.g. `SHA**256**`, `Q**4**2026`, `2**56**`): leave unmasked for bold!
                    return m.group(0)
                lead_u = m.group(1) or ""
                orig = m.group(0)[len(lead_u):]
                idx_m = len(exp_masks)
                exp_masks.append(orig)
                lead = "0" if orig[0].isdigit() else "P"
                return f"{lead_u}{lead}\x00M{idx_m};0"

            seg = _INLINE_EXP_PROTECT_RX.sub(_mask_exp, seg)
        for _ in range(4):
            nxt = seg
            for pat in _INLINE_MD_EMPH_PATTERNS:
                repl = r"\1\2" if pat.groups == 2 else r"\1"
                nxt = pat.sub(repl, nxt)
            if nxt == seg:
                break
            seg = nxt
        if exp_masks:
            seg = _INLINE_EXP_RESTORE_RX.sub(
                lambda m: "\x00" if m.group(1) is None else exp_masks[int(m.group(1))],
                seg,
            )
        elif had_nul:
            seg = seg.replace("\x00\x00", "\x00")
        parts[idx] = seg
    if unwrap_backticks:
        for idx in range(1, len(parts), 2):
            parts[idx] = _INLINE_BACKTICK_UNWRAP_RX.sub(r"\1", parts[idx])
    return "".join(parts)


def _strip_edge_nonword(text: str) -> str:
    """O(N) Unicode ``\\w``-exact equivalent of ``re.sub(r'^[^\\w]+|[^\\w]+$', '', text)`` (zero ReDoS)."""
    m_lo = re.search(r"\w", text)
    if m_lo is None:
        return ""
    m_hi = re.search(r"\w", text[::-1])
    assert m_hi is not None
    return text[m_lo.start() : len(text) - m_hi.start()]


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _kmp_prefix(pattern: str) -> list[int]:
    """Compute Knuth-Morris-Pratt longest-prefix-suffix table in strict O(len(pattern)) time."""
    n = len(pattern)
    lps = [0] * n
    k = 0
    for i in range(1, n):
        ch = pattern[i]
        while k > 0 and pattern[k] != ch:
            k = lps[k - 1]
        if pattern[k] == ch:
            k += 1
            lps[i] = k
    return lps


def _contains_bounded(needle: str, haystack: str) -> bool:
    """Strict worst-case O(len(haystack) + len(needle)) KMP containment with word-boundary checks."""
    if not needle or len(needle) > len(haystack) or needle not in haystack:
        return False
    need_pre = _is_word_char(needle[0])
    need_post = _is_word_char(needle[-1])
    if not need_pre and not need_post:
        return True
    nlen = len(needle)
    hlen = len(haystack)
    lps = _kmp_prefix(needle)
    j = 0
    for i, ch in enumerate(haystack):
        while j > 0 and needle[j] != ch:
            j = lps[j - 1]
        if needle[j] == ch:
            j += 1
            if j == nlen:
                start = i - nlen + 1
                end = i + 1
                pre_ok = (not need_pre) or start == 0 or not _is_word_char(haystack[start - 1])
                post_ok = (not need_post) or end == hlen or not _is_word_char(haystack[end])
                if pre_ok and post_ok:
                    return True
                j = lps[j - 1]
    return False


def _remove_bounded(needle: str, haystack: str) -> str:
    """Strict worst-case O(len(haystack) + len(needle)) KMP non-overlapping removal of word-bounded matches."""
    if not needle or len(needle) > len(haystack) or needle not in haystack:
        return haystack
    need_pre = _is_word_char(needle[0])
    need_post = _is_word_char(needle[-1])
    nlen = len(needle)
    hlen = len(haystack)
    lps = _kmp_prefix(needle)
    parts: list[str] = []
    last = 0
    j = 0
    for i, ch in enumerate(haystack):
        while j > 0 and needle[j] != ch:
            j = lps[j - 1]
        if needle[j] == ch:
            j += 1
            if j == nlen:
                start = i - nlen + 1
                end = i + 1
                pre_ok = (not need_pre) or start == 0 or not _is_word_char(haystack[start - 1])
                post_ok = (not need_post) or end == hlen or not _is_word_char(haystack[end])
                if pre_ok and post_ok and start >= last:
                    parts.append(haystack[last:start])
                    parts.append(" ")
                    last = end
                    j = 0
                else:
                    j = lps[j - 1]
    if not parts:
        return haystack
    parts.append(haystack[last:])
    return "".join(parts)


def _residual_substantive_tokens(text: str) -> set[str]:
    """Strip balanced inline Markdown, numbering (`No. 1`), passive lens cues, and lens labels (incl. hyphenated)."""
    rem = _LABEL_ORDINAL_RE.sub(" ", _unwrap_inline_markdown(text, unwrap_backticks=True))
    for pat in _PASSIVE_LENS_PATTERNS.values():
        rem = pat.sub(" ", rem)
    rem_split = re.sub(r"[-_/]+", " ", rem)
    for pat in _PASSIVE_LENS_PATTERNS.values():
        rem_split = pat.sub(" ", rem_split)
    return _content_words(rem_split) - _LENS_LABEL_WORDS


def _is_basis_copy(basis_text: str, mod_text: str) -> bool:
    """Detect cosmetic/buzzword-prefixed copies of *basis_text* inside *mod_text* (long or short)."""
    b_norm = " ".join(str(basis_text or "").lower().split())
    m_norm = " ".join(str(mod_text or "").lower().split())
    if not b_norm or not m_norm:
        return False
    # Unwrap balanced Markdown emphasis OUTSIDE backticks so cosmetic bold/italic copies
    # ("Require **approval**.") are caught while code spans (`__name__` vs `name`,
    # `owner_access_key` vs `owner_access_key_id`) stay verbatim and identifier-bounded!
    b_emph = " ".join(_unwrap_inline_markdown(b_norm, unwrap_backticks=False).split())
    m_emph = " ".join(_unwrap_inline_markdown(m_norm, unwrap_backticks=False).split())
    b_lbl = _unwrap_inline_markdown(b_norm, unwrap_backticks=True)
    m_lbl = _unwrap_inline_markdown(m_norm, unwrap_backticks=True)
    # True polarity/negation shift (adding or removing a negator/prohibitor) genuinely contradicts the basis:
    # return False IMMEDIATELY before substring, colon-prefix, or overlap copy checks!
    b_negs = {w.lower() for w in _POLARITY_NEGATOR_RE.findall(b_lbl)}
    m_negs = {w.lower() for w in _POLARITY_NEGATOR_RE.findall(m_lbl)}
    if b_negs != m_negs:
        return False
    if len(b_emph) >= 24 and _contains_bounded(b_emph, m_emph):
        return True
    b_core = _strip_edge_nonword(b_emph)
    m_core = _strip_edge_nonword(m_emph)
    if b_core and b_core == m_core:
        return True
    if b_core and not (b_core == b_emph and len(b_emph) >= 24) and _contains_bounded(b_core, m_emph):
        m_hi = re.search(r"\w", m_emph[::-1])
        m_end = (len(m_emph) - m_hi.start()) if m_hi is not None else 0
        if m_end >= len(b_core) and m_emph[:m_end].endswith(b_core):
            start_pos = m_end - len(b_core)
            if start_pos == 0 or not _is_word_char(m_emph[start_pos - 1]):
                before = m_emph[:start_pos].rstrip()
                if before.endswith(":"):
                    prefix = before[:-1]
                    pfx_unw = _unwrap_inline_markdown(prefix, unwrap_backticks=True)
                    pfx_parts = _content_words(re.sub(r"[-_/]+", " ", pfx_unw))
                    has_cue_or_label = bool(pfx_parts & _LENS_LABEL_WORDS) or any(
                        pat.search(pfx_unw) for pat in _PASSIVE_LENS_PATTERNS.values()
                    )
                    if has_cue_or_label and not _residual_substantive_tokens(prefix):
                        return True
        remainder = _remove_bounded(b_core, m_emph)
        if not _residual_substantive_tokens(remainder):
            return True
    b_toks = _content_words(b_emph)
    m_toks = _content_words(m_emph)
    if len(b_toks) < 4 or not m_toks:
        return False
    overlap = len(b_toks & m_toks)
    jaccard = overlap / max(1, len(b_toks | m_toks))
    containment = overlap / max(1, len(b_toks))
    if jaccard >= 0.72:
        return True
    if containment >= 0.85 and len(m_toks - b_toks) <= 4:
        return True
    return False


def audit_modulated_spectrum(
    question: str,
    basis_answer: str,
    basis_fp: SpectralStamp,
    ac_skeleton: Mapping[str, Any],
    parsed_mod: Mapping[str, Any],
    *,
    mod_agent: str = "modulator",
    mod_model: str = "unknown",
    membrane: Mapping[str, Any] | None = None,
    scope_info: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically stamp & Fisher-Rao verify a basis + 3 modulated bands (`<1 ms`, 0 LLM calls)."""
    missing_lenses = [k for k in LENS_ORDER if k != basis_fp.dominant_lens]
    bands: dict[str, dict[str, Any]] = {
        basis_fp.dominant_lens: {
            "role": "basis",
            "target_lens": basis_fp.dominant_lens,
            "fingerprint": basis_fp,
            "text": basis_answer.strip(),
            "shift_dfr": 0.0,
            "before_share": basis_fp.lens_distribution.get(basis_fp.dominant_lens, 0.0),
            "after_share": basis_fp.lens_distribution.get(basis_fp.dominant_lens, 0.0),
            "target_share_delta": 0.0,
            "took_hold": True,
        }
    }
    all_fps: list[SpectralStamp] = [basis_fp]
    swapped_bands: list[dict[str, str]] = []
    basis_copy_flags: list[str] = []
    for target in missing_lenses:
        txt = str(parsed_mod.get(target, "") or "").strip()
        if not txt:
            continue
        mfp = stamp_text(txt, agent_id=mod_agent, model=f"{mod_model}[mod:{target}]")
        all_fps.append(mfp)
        before_s = basis_fp.lens_distribution.get(target, 0.0)
        after_s = mfp.lens_distribution.get(target, 0.0)
        shift_dfr = compare_stamps(basis_fp, mfp)["lens_normalized_distance"]
        is_copy = _is_basis_copy(basis_answer, txt)
        if is_copy:
            basis_copy_flags.append(target)
        if mfp.dominant_lens != target:
            swapped_bands.append({"requested": target, "landed": mfp.dominant_lens})
        took_hold = (
            (not is_copy)
            and mfp.signal_strength == "measured"
            and (mfp.dominant_lens == target or (after_s - before_s) >= 0.20)
        )
        bands[target] = {
            "role": "modulated",
            "target_lens": target,
            "fingerprint": mfp,
            "text": txt,
            "shift_dfr": round(shift_dfr, 4),
            "before_share": round(before_s, 3),
            "after_share": round(after_s, 3),
            "target_share_delta": round(after_s - before_s, 3),
            "took_hold": took_hold,
            "basis_copy": is_copy,
        }

    # Build pool spectrum audit via prism.helix_spl.compute_spectral_spread (single source of truth)
    spread = compute_spectral_spread([fp.lens_distribution for fp in all_fps])
    pairs: list[dict[str, Any]] = []
    for i in range(len(all_fps)):
        for j in range(i + 1, len(all_fps)):
            pairs.append(compare_stamps(all_fps[i], all_fps[j]))
    mean_pole = sum(p["pole_normalized_distance"] for p in pairs) / len(pairs) if pairs else 0.0
    blind_keys = list(spread["blind_spots"])
    pool_spectrum = {
        "count": spread["count"],
        "verdict": spread["verdict"],
        "colors": list(spread["dominant_colors"]),
        "mean_lens_dfr": spread["mean_lens_dfr"],
        "mean_pole_dfr": round(mean_pole, 4),
        "pool_mix": dict(spread["pool_mix"]),
        "blind_spot_keys": blind_keys,
        "blind_spots": [f"{LENSES[k]['color']} ({k})" for k in blind_keys],
        "pairs": pairs,
    }

    requested_count = len(missing_lenses)
    present_count = sum(1 for k in missing_lenses if k in bands)
    took_hold_count = sum(1 for k in missing_lenses if k in bands and bands[k]["took_hold"])
    took_hold_ratio = round(took_hold_count / requested_count, 4) if requested_count else 1.0
    unmeasured_bands = [
        k for k in LENS_ORDER
        if k in bands and bands[k]["fingerprint"].signal_strength != "measured"
    ]
    alignment = {
        "took_hold_count": took_hold_count,
        "requested_count": requested_count,
        "present_count": present_count,
        "took_hold_ratio": took_hold_ratio,
        "swapped_bands": swapped_bands,
        "basis_copy_flags": basis_copy_flags,
        "unmeasured_bands": unmeasured_bands,
        "verified_full_spectrum": (
            pool_spectrum["verdict"] == "FULL_SPECTRUM"
            and not blind_keys
            and present_count == requested_count
            and took_hold_ratio == 1.0
            and not swapped_bands
            and not basis_copy_flags
            and not unmeasured_bands
        ),
    }

    combined_all = "\n".join(b["text"] for b in bands.values()).lower()
    vocab = list(ac_skeleton.get("vocab") or [])
    recovered = [
        v for v in (ac_skeleton.get("untouched_vocab") or [])
        if _term_in_text(v, combined_all)
    ]

    membrane_summary: dict[str, Any] | None = None
    if isinstance(membrane, Mapping):
        membrane_summary = {
            "ancestors": list(membrane.get("ancestors") or []),
            "abi_contracts": list(membrane.get("abi_contracts") or []),
            "exterior_methods": list(membrane.get("exterior_methods") or []),
            "shared_modules": list(membrane.get("shared_modules") or []),
            "hydrated_ids": list(membrane.get("hydrated_ids") or []),
            "scanned_files": membrane.get("scanned_files"),
            "focus_ids": list(membrane.get("focus_ids") or []),
            "summary_text": str(membrane.get("summary_text") or ""),
        }

    return {
        "question": question,
        "basis_lens": basis_fp.dominant_lens,
        "basis_fingerprint": basis_fp,
        "missing_lenses": missing_lenses,
        "ac_skeleton": dict(ac_skeleton),
        "inferred_ac": str(parsed_mod.get("inferred_ac", "") or "").strip(),
        "membrane_partition": str(parsed_mod.get("membrane_partition", "") or "").strip(),
        "boundary_probes": _normalize_boundary_probes(parsed_mod.get("boundary_probes")),
        "scope": dict(scope_info) if isinstance(scope_info, Mapping) else None,
        "membrane": membrane_summary,
        "modulator": f"{mod_agent}:{mod_model}",
        "bands": bands,
        "pool_spectrum": pool_spectrum,
        "alignment": alignment,
        "ac_vocab_recovered": recovered,
        "ac_vocab_total": len(vocab),
        "white_light": str(parsed_mod.get("white_light", "") or "").strip(),
    }


# ---------------------------------------------------------------------------
# 5. Live Cold CLI Runner (`claude`, `agy`, `codex`, `gemini`)
# ---------------------------------------------------------------------------


def parse_runner_spec(spec: str) -> tuple[str, str | None]:
    """Parse 'agy:gemini-4-neon-medium' or 'claude' into (runner, model)."""
    s = spec.strip()
    if ":" in s:
        r, m = s.split(":", 1)
        return r.strip().lower(), (m.strip() or None)
    return s.lower(), None


def _extract_codex_jsonl_text(raw_stdout: str) -> str:
    chunks: list[str] = []
    for line in str(raw_stdout or "").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict) and ev.get("type") == "item.completed":
            item = ev.get("item")
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                chunks.append(item["text"])
    return "\n".join(chunks).strip() or raw_stdout


def _extract_agy_stream_text(raw_stdout: str) -> tuple[str, str]:
    chunks: list[str] = []
    model_name = "agy"
    for line in str(raw_stdout or "").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict):
            if ev.get("model"):
                model_name = str(ev["model"])
            if ev.get("result") and isinstance(ev["result"], str):
                chunks.append(ev["result"])
            elif ev.get("type") in ("assistant", "message", "text", "content_block_delta"):
                msg = ev.get("message")
                if isinstance(msg, dict) and isinstance(msg.get("content"), list):
                    for blk in msg["content"]:
                        if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                            chunks.append(blk["text"])
                elif isinstance(ev.get("text"), str):
                    chunks.append(ev["text"])
                elif isinstance(ev.get("content"), str):
                    chunks.append(ev["content"])
                elif isinstance(ev.get("delta"), dict) and isinstance(ev["delta"].get("text"), str):
                    chunks.append(ev["delta"]["text"])
    return ("\n".join(chunks).strip() or raw_stdout), model_name


def invoke_cold_prompt(runner_spec: str, prompt: str, *, timeout_s: int = 90) -> tuple[str, str, str]:
    """Run one cold prompt in an isolated empty temp dir. Returns (agent_id, resolved_model, raw_text)."""
    from prism._tag_team_runners import (
        DEFAULT_CODEX_MODEL,
        parse_claude_json_output,
        parse_codex_jsonl_output,
    )

    name, model = parse_runner_spec(runner_spec)
    env = dict(os.environ)
    env.setdefault("TERM", "xterm-256color")

    with tempfile.TemporaryDirectory(prefix="prism_cold_mod_") as cold_dir:
        if name == "claude":
            argv = ["claude", "-p", "--output-format", "json", "--tools", "", "--permission-mode", "plan"]
            if model:
                argv.extend(["--model", model])
            proc = subprocess.run(
                argv, input=prompt, cwd=cold_dir, env=env,
                capture_output=True, text=True, timeout=timeout_s, check=False,
            )
            parsed = parse_claude_json_output(proc.stdout)
            if isinstance(parsed, dict) and parsed.get("is_error"):
                err_msg = parsed.get("result_text") or parsed.get("result") or proc.stderr.strip() or proc.stdout[:240]
                raise RuntimeError(f"claude returned error: {err_msg}")
            raw_text = str((parsed or {}).get("result_text") or (parsed or {}).get("result") or proc.stdout)
            resolved_model = str((parsed or {}).get("model") or model or "claude")
        elif name == "agy":
            argv = [
                "agy", "-p", prompt,
                "--output-format", "json",
                "--mode", "plan",
                "--sandbox",
                "--disable-slash-commands",
                "--print-timeout", f"{max(30, int(timeout_s))}s",
            ]
            if model:
                argv.extend(["--model", model])
            proc = subprocess.run(
                argv, cwd=cold_dir, env=env,
                capture_output=True, text=True, timeout=timeout_s, check=False,
            )
            raw_text = proc.stdout
            resolved_model = model or "agy-default"
            try:
                aj = json.loads(proc.stdout)
                if isinstance(aj, dict):
                    if isinstance(aj.get("result"), str):
                        raw_text = aj["result"]
                    elif isinstance(aj.get("response"), str):
                        raw_text = aj["response"]
                    elif isinstance(aj.get("text"), str):
                        raw_text = aj["text"]
                    if aj.get("model"):
                        resolved_model = str(aj["model"])
            except json.JSONDecodeError:
                raw_text, detected_m = _extract_agy_stream_text(proc.stdout)
                if not model and detected_m:
                    resolved_model = detected_m
        elif name == "gemini":
            argv = ["gemini", "-p", prompt, "--skip-trust", "-o", "json"]
            if model:
                argv.extend(["-m", model])
            proc = subprocess.run(
                argv, cwd=cold_dir, env=env,
                capture_output=True, text=True, timeout=timeout_s, check=False,
            )
            raw_text = proc.stdout
            resolved_model = model or "gemini"
            try:
                gj = json.loads(proc.stdout)
                if isinstance(gj, dict):
                    if isinstance(gj.get("response"), str):
                        raw_text = gj["response"]
                    stats = gj.get("stats") or {}
                    models = stats.get("models") if isinstance(stats, dict) else None
                    if isinstance(models, dict) and models:
                        resolved_model = next(iter(models.keys()))
            except json.JSONDecodeError:
                pass
        elif name == "codex":
            resolved_model = model or DEFAULT_CODEX_MODEL
            argv = [
                "codex", "exec",
                "--json",
                "--color", "never",
                "--sandbox", "read-only",
                "--skip-git-repo-check",
                "-c", 'web_search="disabled"',
                "-m", resolved_model,
                "-",
            ]
            proc = subprocess.run(
                argv, input=prompt, cwd=cold_dir, env=env,
                capture_output=True, text=True, timeout=timeout_s, check=False,
            )
            parsed = parse_codex_jsonl_output(proc.stdout, model=resolved_model)
            raw_text = str(
                (parsed or {}).get("result")
                or (parsed or {}).get("text")
                or _extract_codex_jsonl_text(proc.stdout)
            )
        else:
            raise ValueError(f"Unsupported runner {name!r}; choose claude, agy, gemini, or codex")

    if proc.returncode != 0 and not raw_text.strip():
        err_snip = (proc.stderr or proc.stdout or "").strip().splitlines()
        msg = " | ".join(err_snip[-3:])[:260]
        raise RuntimeError(f"{runner_spec} CLI exited {proc.returncode}: {msg}")
    return name, resolved_model, raw_text


def modulate_from_basis(
    question: str,
    basis_answer: str,
    ac_source: str | Path | None = None,
    *,
    basis_agent: str = "basis",
    basis_model: str = "single-band",
    modulator_spec: str = "agy:gemini-4-neon-medium",
    timeout_s: int = 90,
    membrane: Mapping[str, Any] | None = None,
    repo_path: str | Path | None = None,
    scope: str = "auto",
    include_boundary_probes: bool | None = None,
) -> dict[str, Any]:
    """O(1) Single-Band -> Full-Spectrum Modulator (supports `.ac`, zero-`.ac`, Membrane, and Scope routing)."""
    basis_fp = stamp_text(basis_answer, agent_id=basis_agent, model=basis_model)
    ac_skel = (
        extract_ac_skeleton(ac_source, basis_answer=basis_answer)
        if ac_source is not None and str(ac_source).strip()
        else extract_implicit_skeleton(question, basis_answer=basis_answer)
    )
    resolved_membrane: Mapping[str, Any] | None = membrane
    if resolved_membrane is None and repo_path is not None and str(repo_path).strip():
        resolved_membrane = extract_membrane_from_repo(repo_path, task=question)

    req_scope = str(scope or "auto").strip().lower()
    scope_info = (
        recommend_scope(question, membrane=resolved_membrane, requested_scope=req_scope)
        if (resolved_membrane is not None or req_scope != "auto")
        else None
    )
    probes_flag = (
        bool(include_boundary_probes)
        if include_boundary_probes is not None
        else (resolved_membrane is not None or scope_info is not None)
    )

    mod_prompt, missing_lenses = build_modulation_prompt(
        question,
        basis_answer,
        basis_fp,
        ac_skel,
        membrane=resolved_membrane,
        scope=req_scope,
        include_boundary_probes=probes_flag,
    )

    mod_agent, mod_model, raw_mod = invoke_cold_prompt(modulator_spec, mod_prompt, timeout_s=timeout_s)
    parsed = parse_modulation_json(raw_mod, missing_lenses)
    if not any(k in parsed for k in missing_lenses):
        raise RuntimeError(f"Modulator {modulator_spec} did not return valid band JSON: {raw_mod[:240]!r}")

    return audit_modulated_spectrum(
        question,
        basis_answer,
        basis_fp,
        ac_skel,
        parsed,
        mod_agent=mod_agent,
        mod_model=mod_model,
        membrane=resolved_membrane,
        scope_info=scope_info,
    )


# ---------------------------------------------------------------------------
# 6. Top-Down Formatters & CLI Entrypoint (`prism stamp` / `prism modulate`)
# ---------------------------------------------------------------------------


def format_stamp_card(fp: SpectralStamp) -> str:
    lens_bar = "  ".join(
        f"{LENSES[k]['color']}({k})={fp.lens_distribution[k]*100:.0f}%"
        for k in LENS_ORDER
    )
    return "\n".join([
        f"[{fp.color.upper()} · {fp.wavelength_nm} · {fp.discipline}]  agent={fp.agent_id} ({fp.model})",
        f"  Bias cue : {fp.watch_for}",
        f"  Mix      : {lens_bar}  (purity={fp.purity:.2f})",
        f"  Cues     : {fp.probe_choices.get('passive_cues', '')}  (O(1) passive stamp)",
        f"  Prose    : BND={fp.bnd_pct:.1f}%  ReworkR={fp.rework_risk_r:.2f}  ({fp.timestamp_utc})",
    ])


def format_modulation_report(result: Mapping[str, Any]) -> str:
    bfp: SpectralStamp = result["basis_fingerprint"]
    audit = result["pool_spectrum"]
    skel = result["ac_skeleton"]
    mix_str = "  ".join(
        f"{LENSES[k]['color']}={audit['pool_mix'][k]*100:.0f}%"
        for k in LENS_ORDER
    ) if audit.get("pool_mix") else ""
    lines = [
        "=== O(1) SINGLE-BAND -> FULL-SPECTRUM MODULATION ===",
        f"Basis Stamp : [{bfp.color.upper()} · {bfp.discipline}] ({bfp.agent_id}:{bfp.model})  "
        + "  ".join(f"{LENSES[k]['color']}={bfp.lens_distribution[k]*100:.0f}%" for k in LENS_ORDER),
        f"Skeleton    : {skel['domain']} ({skel['mode']}, {len(skel.get('vocab', []))} terms; "
        f"unstated axes: {', '.join(skel.get('missing_axes') or []) or 'none'})",
        *(
            [f"Scope       : {result['scope']['scope'].upper()} ({result['scope']['reason']})"]
            if isinstance(result.get("scope"), Mapping)
            else []
        ),
        *(
            [
                f"Membrane    : {len(result['membrane'].get('ancestors') or [])} inheritance edge(s), "
                f"{len(result['membrane'].get('abi_contracts') or [])} ∂M ABI contract(s), "
                f"{len(result['membrane'].get('exterior_methods') or [])} E_M seam(s), "
                f"{len(result['membrane'].get('shared_modules') or [])} shared module(s)"
            ]
            if isinstance(result.get("membrane"), Mapping)
            else []
        ),
        f"Modulator   : {result['modulator']}  (1 LLM call for 3 missing bands + White-Light)",
        "",
        f"POOL SPECTRUM [{audit['verdict']}] · {audit['count']} bands · flavors: {', '.join(audit['colors'])}",
        f"  Spread : mean_lens_dFR={audit['mean_lens_dfr']:.3f}  mean_prose_dFR={audit['mean_pole_dfr']:.3f}",
        f"  Mix    : {mix_str}",
        f"  Gaps   : {', '.join(audit['blind_spots']) or 'full 4-lens coverage'}",
    ]
    align = result.get("alignment") or {}
    if align:
        warn_bits: list[str] = []
        if align.get("swapped_bands"):
            sw = ", ".join(f"{s['requested']}->{s['landed']}" for s in align["swapped_bands"])
            warn_bits.append(f"swaps=[{sw}]")
        if align.get("basis_copy_flags"):
            warn_bits.append(f"basis_copies=[{', '.join(align['basis_copy_flags'])}]")
        if align.get("unmeasured_bands"):
            warn_bits.append(f"unmeasured=[{', '.join(align['unmeasured_bands'])}]")
        vtag = "VERIFIED" if align.get("verified_full_spectrum") else "UNVERIFIED"
        extra = f" | WARNING: {'; '.join(warn_bits)}" if warn_bits else ""
        lines.append(
            f"  Align  : {vtag} ({align.get('took_hold_count', 0)}/{align.get('requested_count', 0)} took hold){extra}"
        )
    if result.get("inferred_ac"):
        lines.extend(["", "=== AUTO-LIFTED IMPLICIT AC (ZERO-.AC MODE) ===", str(result["inferred_ac"])])
    if result.get("membrane_partition"):
        lines.extend(["", "=== MEMBRANE PARTITION (E_M / ∂M / I_M) ===", str(result["membrane_partition"])])
    lines.extend(["", "=== 4-BAND HARMONIC STACK (1 BASIS + 3 MODULATED) ==="])
    for k in LENS_ORDER:
        b = result["bands"].get(k)
        if not b:
            continue
        fp: SpectralStamp = b["fingerprint"]
        if b["role"] == "basis":
            tag = f"BASIS [{fp.color.upper()} · {fp.discipline}]"
        else:
            ok = "VERIFIED" if b["took_hold"] else "WEAK"
            tag = (
                f"MODULATED->{LENSES[k]['color'].upper()} [{ok} | landed={fp.color}:{fp.dominant_lens} "
                f"| {LENSES[k]['color']} {b['before_share']*100:.0f}%->{b['after_share']*100:.0f}% "
                f"| shift d_FR={b['shift_dfr']:.3f}]"
            )
        lines.append(f"\n{tag}")
        lines.append(f"  {b['text']}")
    if result.get("white_light"):
        lines.extend(["", "=== WHITE-LIGHT SYNTHESIS ===", str(result["white_light"])])
    if result.get("boundary_probes"):
        lines.extend(["", "=== EXECUTABLE BOUNDARY PROBES (I_M & ∂M) ==="])
        for idx, probe in enumerate(result["boundary_probes"], start=1):
            lines.append(f"  {idx}. {probe}")
    return "\n".join(lines)


def _json_safe_result(res: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(res)
    out["basis_fingerprint"] = asdict(res["basis_fingerprint"])
    bands_clean: dict[str, Any] = {}
    for k, b in res["bands"].items():
        bc = dict(b)
        bc["fingerprint"] = asdict(b["fingerprint"])
        bands_clean[k] = bc
    out["bands"] = bands_clean
    return out


def main(argv: Sequence[str] | None = None, *, default_subcmd: str | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] in ("reason", "lwr"):
        raw[0] = "modulate"
    if default_subcmd and (not raw or raw[0] not in ("stamp", "modulate")):
        raw = [default_subcmd, *raw]

    parser = argparse.ArgumentParser(
        prog="prism",
        description="O(1) Lost-Wax Reasoning (prism reason / prism lwr): Zero-LLM Stamper & Inverse-Mold Modulator",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stamp = sub.add_parser(
        "stamp",
        prog="prism stamp",
        help="O(1) zero-LLM passive flavor stamp on any response text or file",
        description="O(1) zero-LLM passive 4-color spectral stamp on any response text or file",
    )
    p_stamp.add_argument("text_or_path", help="Raw response text or path to a text file")
    p_stamp.add_argument("--agent", default="agent")
    p_stamp.add_argument("--model", default="unknown")
    p_stamp.add_argument("--json", action="store_true", dest="as_json")

    p_mod = sub.add_parser(
        "modulate",
        prog="prism reason",
        help="O(1) derive a full 4-band spectrum from 1 basis answer (optional --ac, --membrane, --repo, --scope)",
        description="O(1) Lost-Wax Reasoning (prism reason / prism lwr): inflate once, invert mold, cast missing bands",
    )
    p_mod.add_argument("question", help="The real question or decision")
    p_mod.add_argument(
        "--ac",
        default="",
        help="Optional path to a .ac file or inline contract (omit for zero-.ac Valence-0 auto-lift)",
    )
    p_mod.add_argument("--basis-text", default="", help="Existing single-band answer (total LLM cost = 1 call)")
    p_mod.add_argument(
        "--basis-runner",
        default="claude",
        help="Runner[:model] to produce the single basis answer when --basis-text is omitted",
    )
    p_mod.add_argument(
        "--modulator",
        default="agy:gemini-4-neon-medium",
        help="Runner[:model] to synthesize the 3 complementary bands + White-Light in 1 O(1) call",
    )
    p_mod.add_argument(
        "--membrane",
        action="store_true",
        help="Enable architectural Membrane partitioning (E_M / ∂M / I_M) and executable boundary probes",
    )
    p_mod.add_argument(
        "--repo",
        default="",
        help="Optional local Python repo path for zero-LLM pure-AST Membrane detection (implies --membrane)",
    )
    p_mod.add_argument(
        "--scope",
        choices=SCOPE_CHOICES,
        default="auto",
        help="Blast-radius scope mode: auto (default, fail-closed surgical), surgical, or wide",
    )
    p_mod.add_argument(
        "--probes",
        action="store_true",
        help="Always request 2-3 executable edge-case boundary_probes targeting I_M & ∂M",
    )
    p_mod.add_argument("--json", action="store_true", dest="as_json")

    args = parser.parse_args(raw)
    if args.cmd == "stamp":
        raw_arg = args.text_or_path
        body = Path(raw_arg).read_text(encoding="utf-8") if (len(raw_arg) < 260 and Path(raw_arg).is_file()) else raw_arg
        fp = stamp_text(body, agent_id=args.agent, model=args.model)
        if args.as_json:
            print(json.dumps(asdict(fp), indent=2, ensure_ascii=False))
        else:
            print(format_stamp_card(fp))
        return 0

    if args.cmd == "modulate":
        ac_arg = args.ac.strip() or None
        basis_txt = args.basis_text.strip()
        if basis_txt:
            b_agent, b_model = "basis", "provided"
        else:
            if ac_arg:
                ac_skel_pre = extract_ac_skeleton(ac_arg)
                basis_prompt = (
                    "Answer concisely (3-4 sentences max) grounded in this AC contract:\n\n"
                    f"{ac_skel_pre['summary_text']}\n\nQuestion: {args.question}"
                )
            else:
                basis_prompt = f"Answer concisely (3-4 sentences max) from your honest perspective:\n\n{args.question}"
            b_agent, b_model, basis_txt = invoke_cold_prompt(args.basis_runner, basis_prompt)
        repo_arg = args.repo.strip() or None
        mem_arg = {"summary_text": ""} if (args.membrane and not repo_arg) else None
        res = modulate_from_basis(
            args.question,
            basis_txt,
            ac_arg,
            basis_agent=b_agent,
            basis_model=b_model,
            modulator_spec=args.modulator,
            membrane=mem_arg,
            repo_path=repo_arg,
            scope=args.scope,
            include_boundary_probes=(True if args.probes else None),
        )
        if args.as_json:
            print(json.dumps(_json_safe_result(res), indent=2, ensure_ascii=False))
        else:
            print(format_modulation_report(res))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
