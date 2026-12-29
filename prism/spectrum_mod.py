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
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence

from prism.bands import _POLES_12, _stdlib_assess_spectrum
from prism.helix_spl import compute_spectral_spread
from prism.membrane import (
    SCOPE_CHOICES,
    extract_membrane,
    extract_membrane_from_repo,
    recommend_scope,
)
from prism.psycho import compute_fisher_rao_distance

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
        r"investigat\w*|instrument\w*|unknown\w*|premise\w*|assum\w+|real[- ]world|semver|impact|git\s+history)\b",
        re.IGNORECASE,
    ),
    "craft": re.compile(
        r"\b(ship\w*|slice|thin\s+slice|simplif\w*|simpler|simple|delete\w*|trim\w*|fast(?:er)?|quick(?:ly)?|"
        r"reversible|pragmatic|draft|option(?:al|ally|s)?|opt[- ]in|flag|workaround|practical|"
        r"minimal|concrete|next\s+step|stranger|readable|prototyp\w*|iterat\w*|ergonomic\w*|usabilit\w*|"
        r"cut|lightweight|tuck|button|clean(?:ly)?|deploy\w*|working|immediately|skip|bypass|patch|fix|direct(?:ly)?|"
        r"shortcut|effortless|hands[- ]on|pick|trivial|short[- ]circuit|tiny|concise|snippet|drop|unblock|override|triage)\b",
        re.IGNORECASE,
    ),
    "law": re.compile(
        r"(?<!non-)\b(contract\w*|fail[- ]closed|jurisdiction\w*|authorit\w*|invariant\w*|forbid\w*|never|"
        r"refus\w*|guard\w*|lock(?:s|ed|ing)?|breaking|backward[- ]compat\w*|consent|breach\w*|"
        r"liabilit\w*|irreversible|mandatory|binding|must|prohibit\w*|permission\w*|ratif\w*|"
        r"hold|freeze|quarantine\w*|enforc\w*|violation\w*|compliance|sign[- ]off|precondition\w*|"
        r"bound(?:ed|ary|aries)|unasserted|explicit\s+guard|reject\w*|disallow\w*)\b",
        re.IGNORECASE,
    ),
    "art": re.compile(
        r"\b(metaphor\w*|analog\w*|stor(?:y|ies)|refram\w*|mental\s+model\w*|unif\w*|shape|"
        r"framing|perspective\w*|higher[- ]order|dissolv\w*|step\s+up|zoom\s+out|whole|"
        r"abstraction\w*|architecture\w*|stakeholder\w*|tree(?:s)?|lens(?:es)?|prism|spectrum|"
        r"pattern\w*|paradigm\w*|narrative\w*|concept\w*|vision|tension\w*|root\s+cause|scaffold)\b",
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

# Deterministic Valence-0 5W1H + authority/reversibility presence markers (for zero-.ac lifting)
_VALENCE0_AXIS_PATTERNS: dict[str, tuple[str, re.Pattern[str]]] = {
    "who": (
        "Actors / roles / stakeholder trees",
        re.compile(
            r"\b(user|users|customer|customers|maintainer|maintainers|owner|owners|team|"
            r"employee|worker|client|clients|caller|callers|enterprise|vendor|contributor|"
            r"admin|operator|author|stakeholder|reviewer|on-call)\b",
            re.IGNORECASE,
        ),
    ),
    "why": (
        "Goal / purpose / intent",
        re.compile(
            r"\b(in order to|so that|because|goal|purpose|reason|why|to stop|to prevent|"
            r"to avoid|to fix|to wash|to reduce|to speed|to enable|objective)\b",
            re.IGNORECASE,
        ),
    ),
    "when": (
        "Timing / deadline / lifecycle phase",
        re.compile(
            r"\b(today|tomorrow|friday|monday|next week|deadline|before|after|release|"
            r"major version|v\d+|pre-1\.0|semver|urgent|now|until|schedule|minute|min|second|sec|hour|day)\b",
            re.IGNORECASE,
        ),
    ),
    "where": (
        "Scope / environment / blast radius",
        re.compile(
            r"\b(prod|production|staging|local|ui|frontend|backend|api|cli|library|repo|"
            r"public|internal|downstream|upstream|browser|server|database|carwash|office|edge)\b",
            re.IGNORECASE,
        ),
    ),
    "authority": (
        "Decision owner / jurisdiction / sign-off",
        re.compile(
            r"\b(approv\w*|sign[- ]off|authorit\w*|jurisdiction|maintainer|owner|permission|"
            r"governance|policy|ratif\w*|decision[- ]maker|owns? the call|merge rights)\b",
            re.IGNORECASE,
        ),
    ),
    "reversibility": (
        "Reversibility / failure cost / rollback",
        re.compile(
            r"\b(reversib\w*|irreversib\w*|rollback|breaking|backward|delete|wipe|corrupt|"
            r"data loss|blast radius|opt[- ]in|feature flag|canary|hang\w*|timeout|outage)\b",
            re.IGNORECASE,
        ),
    ),
}


def _extract_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def _content_words(text: str) -> set[str]:
    return {
        w.lower()
        for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", str(text or ""))
        if w.lower() not in _STOPWORDS
    }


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

    non_ent_total = sum(float(pole_raw.get(p, 0.0)) for p in _POLES_12 if p != "ENT") or 1.0
    lens_raw: dict[str, float] = {}
    cue_counts: dict[str, int] = {}
    for k in LENS_ORDER:
        pole_share = sum(float(pole_raw.get(p, 0.0)) for p in _POLE_TO_LENS[k]) / non_ent_total
        hits = len(_PASSIVE_LENS_PATTERNS[k].findall(body))
        cue_counts[k] = hits
        lens_raw[k] = 0.15 + 1.2 * pole_share + 1.0 * float(hits)

    total_w = sum(lens_raw.values()) or 1.0
    lens_dist = {k: round(lens_raw[k] / total_w, 4) for k in LENS_ORDER}
    dominant = max(LENS_ORDER, key=lambda k: (lens_dist[k], cue_counts[k], -LENS_ORDER.index(k)))
    purity = round(max(0.0, min(1.0, (lens_dist[dominant] - 0.25) / 0.75)), 3)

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


def extract_ac_skeleton(
    ac_source: str | Path,
    *,
    basis_answer: str = "",
) -> dict[str, Any]:
    """Extract an immutable AC domain skeleton (`.ac` law file/text via `prism.ac.parse`, or plain-English clauses)."""
    raw_text = ""
    source_label = "inline"
    if isinstance(ac_source, Path) or (
        isinstance(ac_source, str)
        and "\n" not in ac_source
        and len(ac_source) < 260
        and Path(ac_source).expanduser().is_file()
    ):
        p = Path(ac_source).expanduser()
        raw_text = p.read_text(encoding="utf-8")
        source_label = str(p.name)
    else:
        raw_text = str(ac_source or "").strip()

    basis_lower = str(basis_answer or "").lower()
    basis_sents = _extract_sentences(basis_answer) if basis_answer else []
    basis_claim = basis_sents[0] if basis_sents else ""

    stripped = raw_text.lstrip()
    if stripped.startswith(("domain ", "law ")):
        from prism import ac as prism_ac

        domain_name, laws = prism_ac.parse(raw_text)
        law_summaries: list[dict[str, Any]] = []
        vocab: set[str] = set()
        for law in laws:
            in_keys: set[str] = set()
            exp_keys: set[str] = set()
            in_samples: dict[str, list[str]] = {}
            for inp, exp in law.cases:
                for k, v in inp.items():
                    in_keys.add(k)
                    vocab.add(k)
                    vals = in_samples.setdefault(k, [])
                    sv = str(v)
                    if sv not in vals and len(vals) < 6:
                        vals.append(sv)
                for k in exp:
                    exp_keys.add(k)
                    vocab.add(k)
            sample_in, sample_exp = law.cases[0] if law.cases else ({}, {})
            law_summaries.append({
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
        covered = sorted(v for v in vocab if re.search(rf"\b{re.escape(v.lower())}\b", basis_lower))
        untouched = sorted(v for v in vocab if v not in covered)
        lines = [f"AC Domain: {domain_name} ({source_label})"]
        for ls in law_summaries:
            in_desc = ", ".join(f"{k}∈[{','.join(ls['input_samples'].get(k, []))}]" for k in ls["inputs"])
            exp_desc = ", ".join(ls["expects"])
            lines.append(f"  - law `{ls['name']}` ({ls['case_count']} cases): inputs({in_desc}) -> expect({exp_desc})")
            if ls["defaults"]:
                lines.append(f"    defaults: {ls['defaults']}")
        raw_eq_lines = [ln.rstrip() for ln in raw_text.splitlines() if ln.strip()][:40]
        if raw_eq_lines:
            lines.append("Exact AC Laws:")
            lines.extend(f"  {ln}" for ln in raw_eq_lines)
        return {
            "mode": "prism_ac",
            "source": source_label,
            "domain": domain_name,
            "laws": law_summaries,
            "clauses": lines,
            "vocab": sorted(vocab),
            "covered_vocab": covered,
            "untouched_vocab": untouched,
            "missing_axes": [],
            "basis_claim": basis_claim,
            "summary_text": "\n".join(lines),
        }

    clauses = [ln.strip().lstrip("-*• ").strip() for ln in raw_text.splitlines() if ln.strip()]
    vocab = sorted(_content_words(raw_text))[:24]
    covered = sorted(v for v in vocab if re.search(rf"\b{re.escape(v)}\b", basis_lower))
    untouched = sorted(v for v in vocab if v not in covered)
    summary_lines = [f"AC Contract ({source_label}):"] + [f"  - {c}" for c in clauses]
    return {
        "mode": "prose_ac",
        "source": source_label,
        "domain": source_label,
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
    reversibility`) are UNSTATED, and flags thin boundary density (`BND`) in the basis answer
    so O(1) modulation has explicit rails to push against instead of drifting into generic prose.
    """
    q_text = str(question or "").strip()
    b_text = str(basis_answer or "").strip()
    q_words = sorted(_content_words(q_text))[:24]
    b_lower = b_text.lower()

    stated_axes: dict[str, list[str]] = {}
    missing_axes: list[str] = []
    for axis, (_desc, pat) in _VALENCE0_AXIS_PATTERNS.items():
        hits = sorted({m.group(0).lower() for m in pat.finditer(q_text)})
        if hits:
            stated_axes[axis] = hits[:6]
        else:
            missing_axes.append(axis)

    # Extract concrete numeric/quoted constraints stated in the question
    concrete_constraints = sorted({
        m.group(0).strip()
        for m in re.finditer(
            r"(?:'[^']{1,40}'|\"[^\"]{1,40}\"|\b\d+(?:\.\d+)?[\s-]*(?:%|s|sec|ms|min|minutes?|hr|hours?|days?|[a-zA-Z]+)?\b)",
            q_text,
            re.IGNORECASE,
        )
        if m.group(0).strip()
    })[:12]

    covered = sorted(w for w in q_words if re.search(rf"\b{re.escape(w)}\b", b_lower))
    untouched = sorted(w for w in q_words if w not in covered)
    basis_sents = _extract_sentences(b_text) if b_text else []
    basis_claim = basis_sents[0] if basis_sents else ""

    basis_bnd_pct = 0.0
    if b_text:
        spec = _stdlib_assess_spectrum(b_text, "implicit_basis.md")
        basis_bnd_pct = float(spec.get("bnd_pct", 0.0))

    lines = [
        "Auto-Lifted Valence-0 Skeleton (zero-.ac mode — inferred from question + basis):",
        f"  - Stated concrete constraints : {', '.join(concrete_constraints) or '(none numeric/quoted)'}",
    ]
    if stated_axes:
        axes_str = "; ".join(f"{ax}=[{', '.join(vals)}]" for ax, vals in stated_axes.items())
        lines.append(f"  - Stated Valence-0 axes       : {axes_str}")
    if missing_axes:
        miss_desc = ", ".join(f"{ax} ({_VALENCE0_AXIS_PATTERNS[ax][0]})" for ax in missing_axes)
        lines.append(f"  - UNSTATED Valence-0 axes     : {miss_desc}")
    if b_text:
        bnd_flag = " [LOW BOUNDARY DENSITY -> Violet/Law must test silent assumptions!]" if basis_bnd_pct < 3.5 else ""
        lines.append(f"  - Basis boundary density (BND): {basis_bnd_pct:.1f}%{bnd_flag}")

    return {
        "mode": "implicit_valence0",
        "source": "auto-lifted",
        "domain": "implicit_valence0",
        "laws": [],
        "clauses": lines,
        "vocab": q_words,
        "covered_vocab": covered,
        "untouched_vocab": untouched,
        "stated_axes": stated_axes,
        "missing_axes": missing_axes,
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
        return [str(x).strip() for x in raw if str(x).strip()]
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
    include_boundary_probes: bool = False,
) -> tuple[str, list[str]]:
    """Build ONE O(1) structured prompt that modulates a single stamped basis into the 3 missing bands.

    Optional architectural Membrane (`E_M`, `∂M`, `I_M`), Valence-0 scope routing (`auto | surgical | wide`),
    and executable `boundary_probes` remain 100% opt-in so existing 4-argument callers stay unchanged.
    """
    missing_lenses = [k for k in LENS_ORDER if k != basis_fp.dominant_lens]
    is_zero_ac = ac_skeleton.get("mode") == "implicit_valence0"
    req_scope = str(scope or "auto").strip().lower()
    membrane_active = (membrane is not None) or (req_scope != "auto")
    probes_active = bool(include_boundary_probes or membrane_active)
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
    """Parse JSON returned by the O(1) modulator cleanly even if wrapped in fences."""
    txt = str(raw_text or "").strip()
    if "```" in txt:
        parts = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL)
        if parts:
            txt = parts[0]
    start = txt.find("{")
    end = txt.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(txt[start : end + 1])
            if isinstance(obj, dict):
                out: dict[str, Any] = {}
                for k in ("inferred_ac", "membrane_partition", *expected_lenses, "white_light"):
                    if k in obj and str(obj[k]).strip():
                        val = obj[k]
                        out[k] = "\n".join(str(x) for x in val).strip() if isinstance(val, list) else str(val).strip()
                if "boundary_probes" in obj:
                    probes = _normalize_boundary_probes(obj["boundary_probes"])
                    if probes:
                        out["boundary_probes"] = probes
                return out
        except json.JSONDecodeError:
            pass
    return {}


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
    for target in missing_lenses:
        txt = str(parsed_mod.get(target, "") or "").strip()
        if not txt:
            continue
        mfp = stamp_text(txt, agent_id=mod_agent, model=f"{mod_model}[mod:{target}]")
        all_fps.append(mfp)
        before_s = basis_fp.lens_distribution.get(target, 0.0)
        after_s = mfp.lens_distribution.get(target, 0.0)
        shift_dfr = compare_stamps(basis_fp, mfp)["lens_normalized_distance"]
        bands[target] = {
            "role": "modulated",
            "target_lens": target,
            "fingerprint": mfp,
            "text": txt,
            "shift_dfr": round(shift_dfr, 4),
            "before_share": round(before_s, 3),
            "after_share": round(after_s, 3),
            "target_share_delta": round(after_s - before_s, 3),
            "took_hold": mfp.dominant_lens == target or (after_s - before_s) >= 0.20,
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

    combined_all = "\n".join(b["text"] for b in bands.values()).lower()
    vocab = list(ac_skeleton.get("vocab") or [])
    recovered = sorted(
        v for v in (ac_skeleton.get("untouched_vocab") or [])
        if re.search(rf"\b{re.escape(v.lower())}\b", combined_all)
    )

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
