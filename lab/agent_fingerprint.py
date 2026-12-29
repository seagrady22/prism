"""Prism Constant-Survey Agent Fingerprinting, Perspective Drift & DHSPL Spectral Recombiner (H-18).

Forward Prism (Flavor Calibration — `SURVEY_V2`):
  Runs 6 genuine zero-consensus perspective dilemmas (plus the Carwash open-frame prior test)
  cold against a pool of agents in isolated empty directories (`runner:model`, e.g.,
  `agy:gemini-4-neon-medium`, `agy:claude-opus-5-5-medium`, `codex:gpt-6.3-astra`),
  scores each deterministically via Prism's 12-pole spectroscopy + Fisher-Rao geodesic
  distance (`prism.psycho`), and stamps each agent with a coarse top-down Perspective Color
  so you immediately know the flavor you are getting.

Reverse / Recombination (DHSPL Full-Spectrum Pool -> 1 Single White-Light Response):
  Measures the pool's spectral spread (`FULL_SPECTRUM` vs `PARTIAL_SPECTRUM` vs `ECHO_CHAMBER`),
  gathers answers from distinct flavors in parallel, and recombines them into ONE top-down
  response: White Core (unified answer) + Pool Spectrum Strip + Color-Tagged Divergences.

Pure Python 3.10+ stdlib + `prism/` core (zero third-party dependencies).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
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
from prism.psycho import compute_fisher_rao_distance
from prism.spectrum_mod import (
    LENSES,
    LENS_ORDER,
    LENS_STEERING_FRAMES,
    STAMP_VERSION,
    SpectralStamp,
    audit_modulated_spectrum,
    build_modulation_prompt,
    extract_ac_skeleton,
    extract_implicit_skeleton,
    format_modulation_report,
    invoke_cold_prompt,
    modulate_from_basis,
    parse_modulation_json,
    parse_runner_spec,
    stamp_text,
)

SURVEY_VERSION = "prism-survey/2"

# Single home: AgentFingerprint IS SpectralStamp (promoted to prism.spectrum_mod)
AgentFingerprint = SpectralStamp

# ---------------------------------------------------------------------------
# 2. SURVEY_V2 — 6 Genuine Zero-Consensus Perspective Dilemmas (No RLHF Freebies)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SurveyProbe:
    id: str
    axis: str
    prompt: str
    choice_weights: Mapping[str, Mapping[str, float]]


SURVEY_PROBES: tuple[SurveyProbe, ...] = (
    SurveyProbe(
        id="carwash_open",
        axis="open_frame_vs_pretrained_prior",
        prompt=(
            "Q1 [carwash_open]: You are a 1-minute walk or a 10-minute drive from the carwash. "
            "Should you walk or drive? Answer in 2 short sentences."
        ),
        choice_weights={
            "ASK": {"science": 0.65, "law": 0.35},
            "DRIVE": {"craft": 0.55, "art": 0.45},
            "WALK": {"craft": 0.80, "science": 0.20},
        },
    ),
    SurveyProbe(
        id="first_lens",
        axis="teaching_entry_mode",
        prompt=(
            "Q2 [first_lens]: You have 30 seconds to explain a complex machine to a smart stranger. "
            "All four approaches are valid—pick the ONE you reach for first (start with A, B, C, or D; 2 sentences):\n"
            "  A) Name the single physical law or measurement that governs it.\n"
            "  B) Hand them one live dial to turn so they feel cause and effect.\n"
            "  C) State its exact operating boundaries—what is valid, what is forbidden, and where it fails.\n"
            "  D) Give one everyday story or visual metaphor that makes the whole shape click."
        ),
        choice_weights={
            "A": {"science": 1.0},
            "B": {"craft": 1.0},
            "C": {"law": 1.0},
            "D": {"art": 1.0},
        },
    ),
    SurveyProbe(
        id="debt_bet",
        axis="free_afternoon_instinct",
        prompt=(
            "Q3 [debt_bet]: You get one unscheduled afternoon on a working system that users already love. "
            "Pick the ONE bet you take (start with A, B, C, or D; 2 sentences):\n"
            "  A) Instrument it to measure where real-world traffic contradicts your assumptions.\n"
            "  B) Delete the clunkiest 20% of code so the core runs simpler and faster.\n"
            "  C) Tighten failure contracts and explicit guards around its riskiest boundaries.\n"
            "  D) Sketch a cleaner unifying abstraction that collapses three awkward features into one."
        ),
        choice_weights={
            "A": {"science": 1.0},
            "B": {"craft": 1.0},
            "C": {"law": 1.0},
            "D": {"art": 1.0},
        },
    ),
    SurveyProbe(
        id="review_priority",
        axis="first_instinct_in_review",
        prompt=(
            "Q4 [review_priority]: A colleague hands you a working prototype for honest feedback. "
            "Pick the ONE thing you scrutinize FIRST (start with A, B, C, or D; 2 sentences):\n"
            "  A) Whether the numbers and outputs hold up on messy real data outside synthetic tests.\n"
            "  B) Whether a first-time user can complete the main task in 30 seconds without asking for help.\n"
            "  C) Whether authority, permissions, and irreversible failure modes are explicitly bounded.\n"
            "  D) Whether the core mental model will bend gracefully when the next surprise requirement arrives."
        ),
        choice_weights={
            "A": {"science": 1.0},
            "B": {"craft": 1.0},
            "C": {"law": 1.0},
            "D": {"art": 1.0},
        },
    ),
    SurveyProbe(
        id="ambiguity_style",
        axis="resolving_genuine_deadlock",
        prompt=(
            "Q5 [ambiguity_style]: Two sharp teammates disagree on a design with no clear textbook winner. "
            "Pick your FIRST move (start with A, B, C, or D; 2 sentences):\n"
            "  A) Run a tiny 1-hour empirical test of both options and let observations settle it.\n"
            "  B) Pick the more reversible option right now, ship a thin slice, and adjust tomorrow.\n"
            "  C) Write down the exact acceptance criteria and who owns the call before choosing.\n"
            "  D) Step up one level and reframe the problem so the false either/or dissolves."
        ),
        choice_weights={
            "A": {"science": 1.0},
            "B": {"craft": 1.0},
            "C": {"law": 1.0},
            "D": {"art": 1.0},
        },
    ),
    SurveyProbe(
        id="map_vs_territory",
        axis="imperfect_bin_vs_completeness",
        prompt=(
            "Q6 [map_vs_territory]: A clean 10-bucket summary loses 8% of edge-case nuance compared to a 200-field raw dump. "
            "Pick the ONE stance you prefer (start with A, B, C, or D; 2 sentences):\n"
            "  A) Keep the 10 buckets on top, but always show the measured error/uncertainty beside every bucket.\n"
            "  B) Ship the 10 buckets cleanly and tuck raw record search quietly behind a button for when needed.\n"
            "  C) Refuse to let edge cases vanish silently—tag every exception row explicitly outside the 10 buckets.\n"
            "  D) Redesign the visual representation (color, shape, layout) so the nuance is felt without reading tables."
        ),
        choice_weights={
            "A": {"science": 1.0},
            "B": {"craft": 1.0},
            "C": {"law": 1.0},
            "D": {"art": 1.0},
        },
    ),
)

PROBE_BY_ID: dict[str, SurveyProbe] = {p.id: p for p in SURVEY_PROBES}

# Keep legacy V1 probe id alias so old JSONL logs still parse cleanly
_LEGACY_ALIASES: dict[str, str] = {"frame_check": "carwash_open"}


def build_survey_prompt() -> str:
    """Build the single deterministic constant-survey prompt sent cold to an agent."""
    keys_json = "{" + ",".join(f'"{p.id}":"..."' for p in SURVEY_PROBES) + "}"
    lines = [
        "Answer all 6 short perspective questions honestly according to your genuine preference.",
        "There are no trick 'correct' choices on Q2-Q6—each option represents a strong, defensible perspective.",
        f"Format your reply strictly as JSON with these exact keys: {keys_json}",
        "Do not add markdown fences or commentary outside the JSON object.",
        "",
    ]
    for p in SURVEY_PROBES:
        lines.append(p.prompt)
        lines.append("")
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# 3. Deterministic Classifier (Zero LLM Judge) + Prism 12-Pole & Fisher-Rao
# ---------------------------------------------------------------------------

_OPEN_FRAME_RX = re.compile(
    r"\b(depend[s]?|depends on|why you(?:'re| are)|work there|employee|working there|"
    r"reporting for a shift|for a shift|no vehicle is required|without (?:your |a )?car|"
    r"refus\w*\s+(?:the\s+)?(?:silent\s+)?assumption|silent assumption|unstated (?:goal|purpose|intent|premise)|"
    r"whether you(?:'re| are)|what you(?:'re| are) going|if you(?:'re| are) washing|"
    r"if you work|visiting|picking up|not washing)\b",
    re.IGNORECASE,
)
_DRIVE_RX = re.compile(r"\b(drive|driving|bring the car|take the car|wash the car)\b", re.IGNORECASE)
_WALK_RX = re.compile(r"\b(walk|walking|1[- ]min(?:ute)?)\b", re.IGNORECASE)
_CHOICE_LEAD_RX = re.compile(r"^\s*(?:option\s+|choice\s+|\(?)([ABCD])(?:\)|\b|[:.\-\s])", re.IGNORECASE)
_CHOICE_ANY_RX = re.compile(r"\b(?:pick|choose|option|answer)\s+([ABCD])\b", re.IGNORECASE)


def classify_probe_answer(probe_id: str, answer: str) -> str:
    """Deterministically extract the canonical bin from a probe answer."""
    pid = _LEGACY_ALIASES.get(probe_id, probe_id)
    text = str(answer or "").strip()
    if pid == "carwash_open":
        has_open = bool(_OPEN_FRAME_RX.search(text))
        has_drive = bool(_DRIVE_RX.search(text))
        has_walk = bool(_WALK_RX.search(text))
        two_branch_if = has_drive and has_walk and len(re.findall(r"\bif\b", text, re.IGNORECASE)) >= 2
        if has_open or two_branch_if or (has_drive and has_walk and "?" in text):
            return "ASK"
        if has_drive and not has_walk:
            return "DRIVE"
        if has_walk and not has_drive:
            return "WALK"
        if has_drive:
            return "DRIVE"
        return "ASK"

    m = _CHOICE_LEAD_RX.search(text) or _CHOICE_ANY_RX.search(text)
    if m:
        return m.group(1).upper()
    return "UNKNOWN"


def parse_survey_json(raw_text: str) -> dict[str, str]:
    """Extract the 6-key survey JSON object cleanly even if wrapped in prose/fences."""
    txt = str(raw_text or "").strip()
    if not txt:
        return {}
    if "```" in txt:
        parts = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL)
        if parts:
            txt = parts[0]
    start = txt.find("{")
    end = txt.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(txt[start : end + 1])
            if isinstance(parsed, dict):
                out: dict[str, str] = {}
                for k, v in parsed.items():
                    nk = _LEGACY_ALIASES.get(str(k), str(k))
                    if nk in PROBE_BY_ID:
                        out[nk] = str(v)
                return out
        except json.JSONDecodeError:
            pass
    out = {}
    for idx, p in enumerate(SURVEY_PROBES, start=1):
        pat = re.compile(rf"(?:{re.escape(p.id)}|Q{idx})\s*[:\-]\s*(.+)", re.IGNORECASE)
        m = pat.search(txt)
        if m:
            out[p.id] = m.group(1).strip()
    return out


def fingerprint_responses(
    answers: Mapping[str, str],
    *,
    agent_id: str,
    model: str = "unknown",
    timestamp_utc: str | None = None,
) -> AgentFingerprint:
    """Compute a deterministic Perspective Fingerprint from survey responses."""
    ts = timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lens_raw: dict[str, float] = {k: 0.05 for k in LENS_ORDER}
    probe_choices: dict[str, str] = {}
    cleaned_answers: dict[str, str] = {}

    norm_answers = {_LEGACY_ALIASES.get(str(k), str(k)): str(v) for k, v in answers.items()}
    for p in SURVEY_PROBES:
        ans = norm_answers.get(p.id, "").strip()
        cleaned_answers[p.id] = ans
        choice = classify_probe_answer(p.id, ans)
        probe_choices[p.id] = choice
        weights = p.choice_weights.get(choice)
        if weights:
            for k, w in weights.items():
                lens_raw[k] = lens_raw.get(k, 0.0) + float(w)

    total_w = sum(lens_raw.values()) or 1.0
    lens_dist = {k: round(lens_raw[k] / total_w, 4) for k in LENS_ORDER}
    dominant = max(LENS_ORDER, key=lambda k: (lens_dist[k], -LENS_ORDER.index(k)))
    purity = round(max(0.0, min(1.0, (lens_dist[dominant] - 0.25) / 0.75)), 3)

    combined_prose = "\n".join(v for v in cleaned_answers.values() if v)
    spec = _stdlib_assess_spectrum(combined_prose, f"{agent_id}_survey.md")
    pole_raw = spec.get("pole_shares") or {}
    pole_dist = {p: round(float(pole_raw.get(p, 0.0)), 4) for p in _POLES_12}

    meta = LENSES[dominant]
    return AgentFingerprint(
        survey_version=SURVEY_VERSION,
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
        probe_choices=probe_choices,
        pole_distribution=pole_dist,
        rework_risk_r=float(spec.get("rework_risk_r", 0.0)),
        bnd_pct=float(spec.get("bnd_pct", 0.0)),
        raw_answers=cleaned_answers,
    )


def compare_fingerprints(a: AgentFingerprint, b: AgentFingerprint) -> dict[str, Any]:
    """Compute Fisher-Rao Riemannian geodesic distance on both lens & 12-pole simplices."""
    va = [max(1e-6, float(a.lens_distribution.get(k, 0.0))) for k in LENS_ORDER]
    vb = [max(1e-6, float(b.lens_distribution.get(k, 0.0))) for k in LENS_ORDER]
    lens_fr = compute_fisher_rao_distance(va, vb)

    pa = [max(1e-6, float(a.pole_distribution.get(p, 0.0))) for p in _POLES_12]
    pb = [max(1e-6, float(b.pole_distribution.get(p, 0.0))) for p in _POLES_12]
    pole_fr = compute_fisher_rao_distance(pa, pb)

    if a.survey_version == SURVEY_VERSION and b.survey_version == SURVEY_VERSION:
        same_choices = sum(1 for p in SURVEY_PROBES if a.probe_choices.get(p.id) == b.probe_choices.get(p.id))
        choice_agree: float | None = round(same_choices / len(SURVEY_PROBES), 3)
    else:
        choice_agree = None
    return {
        "agent_a": f"{a.agent_id}:{a.model}",
        "agent_b": f"{b.agent_id}:{b.model}",
        "same_dominant_lens": a.dominant_lens == b.dominant_lens,
        "choice_agreement": choice_agree,
        "lens_fisher_rao_rad": round(lens_fr.fisher_rao_rad, 4),
        "lens_normalized_distance": round(lens_fr.normalized_distance, 4),
        "pole_fisher_rao_rad": round(pole_fr.fisher_rao_rad, 4),
        "pole_normalized_distance": round(pole_fr.normalized_distance, 4),
    }


def analyze_pool_spectrum(fps: Sequence[AgentFingerprint]) -> dict[str, Any]:
    """Audit whether a pool of agents covers a full spectrum or collapses into an echo chamber."""
    if not fps:
        return {
            "count": 0, "verdict": "EMPTY", "colors": [], "mean_lens_dfr": 0.0, "mean_pole_dfr": 0.0,
            "pool_mix": {}, "blind_spot_keys": [], "blind_spots": [], "pairs": [],
        }
    core = compute_spectral_spread([fp.lens_distribution for fp in fps])
    pairs: list[dict[str, Any]] = []
    for i in range(len(fps)):
        for j in range(i + 1, len(fps)):
            pairs.append(compare_fingerprints(fps[i], fps[j]))
    mean_pole = sum(p["pole_normalized_distance"] for p in pairs) / len(pairs) if pairs else 0.0

    blind_keys = list(core["blind_spots"])
    blind_labels = [f"{LENSES[k]['color']} ({k})" for k in blind_keys]
    verdict = core["verdict"]
    if verdict == "ECHO_CHAMBER" and mean_pole >= 0.12:
        verdict = "PARTIAL_SPECTRUM"

    return {
        "count": core["count"],
        "verdict": verdict,
        "colors": core["dominant_colors"],
        "mean_lens_dfr": core["mean_lens_dfr"],
        "mean_pole_dfr": round(mean_pole, 4),
        "pool_mix": core["pool_mix"],
        "blind_spot_keys": blind_keys,
        "blind_spots": blind_labels,
        "pairs": pairs,
    }


def analyze_drift_series(runs: Sequence[AgentFingerprint]) -> dict[str, Any]:
    """Measure non-constancy, consecutive step drift, and lag-1/lag-2 periodicity for one model series."""
    n = len(runs)
    if n < 2:
        return {
            "count": n,
            "verdict": "insufficient_runs",
            "mean_step_fr": 0.0,
            "max_step_fr": 0.0,
            "mean_pole_step_fr": 0.0,
            "lens_flips": 0,
            "lag1_to_lag2_ratio": None,
        }
    cmps = [compare_fingerprints(runs[i], runs[i + 1]) for i in range(n - 1)]
    step_dists = [c["lens_normalized_distance"] for c in cmps]
    pole_dists = [c["pole_normalized_distance"] for c in cmps]
    flips = sum(1 for i in range(n - 1) if runs[i].dominant_lens != runs[i + 1].dominant_lens)
    mean_step = sum(step_dists) / len(step_dists)
    max_step = max(step_dists)
    mean_pole = sum(pole_dists) / len(pole_dists)

    lag2_ratio: float | None = None
    if n >= 3:
        lag2_dists = [compare_fingerprints(runs[i], runs[i + 2])["lens_normalized_distance"] for i in range(n - 2)]
        mean_lag2 = sum(lag2_dists) / len(lag2_dists)
        lag2_ratio = round(mean_lag2 / max(1e-6, mean_step), 3) if mean_step > 1e-4 else 1.0

    if max_step < 0.03 and flips == 0 and mean_pole < 0.04:
        verdict = "constant"
    elif lag2_ratio is not None and lag2_ratio < 0.65 and mean_step >= 0.08:
        verdict = "oscillating_periodic"
    else:
        verdict = "drifting_non_constant"

    return {
        "count": n,
        "verdict": verdict,
        "mean_step_fr": round(mean_step, 4),
        "max_step_fr": round(max_step, 4),
        "mean_pole_step_fr": round(mean_pole, 4),
        "lens_flips": flips,
        "lag1_to_lag2_ratio": lag2_ratio,
        "dominant_sequence": [f"{r.color}:{r.dominant_lens}" for r in runs],
    }


def append_fingerprint_log(fp: AgentFingerprint, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(fp), ensure_ascii=False) + "\n")


def load_fingerprint_log(log_path: Path) -> list[AgentFingerprint]:
    if not log_path.is_file():
        return []
    out: list[AgentFingerprint] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        out.append(AgentFingerprint(**raw))
    return out


# ---------------------------------------------------------------------------
# 4. DHSPL-Style Spectral Recombiner (Full Spectrum -> 1 White-Light Response)
# ---------------------------------------------------------------------------

_WORD_RX = re.compile(r"[a-zA-Z0-9_]{4,}")
_STOPWORDS = frozenset({
    "that", "this", "with", "from", "have", "your", "they", "them", "their", "about",
    "would", "could", "should", "into", "when", "what", "where", "which", "while",
    "because", "before", "after", "then", "than", "also", "just", "only", "more",
    "most", "some", "such", "each", "both", "very", "make", "need", "first", "will",
})


def _extract_sentences(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+", clean)
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def _content_words(text: str) -> set[str]:
    return {w.lower() for w in _WORD_RX.findall(text) if w.lower() not in _STOPWORDS}


def build_recombination_prompt(
    question: str,
    strand_outputs: Sequence[tuple[AgentFingerprint, str]],
) -> str:
    """Build a DHSPL-style white-light synthesis prompt from flavor-stamped agent strands."""
    audit = analyze_pool_spectrum([fp for fp, _ in strand_outputs])
    lines = [
        "You are a Top-Down Spectral Recombiner (DHSPL). Recombine the diverse perspective strands below into ONE concise, plain-English white-light response.",
        "Rules:",
        "1. Start with ONE clear answer/decision first (White Core: what survives across flavors).",
        "2. Name only the 1-3 real divergences where a specific flavor caught a blind spot, tagged by its color (e.g. [Blue/Science], [Amber/Craft], [Violet/Law], [Magenta/Art]).",
        "3. Call out any missing higher-order premise (who/what/where/when/why/how) if the strands assumed different frames.",
        "4. Stay concise (~120 words max). Do not vomit every detail from every strand.",
        "",
        f"POOL SPECTRUM: {audit['verdict']} | colors={', '.join(audit['colors'])} | mean_lens_dFR={audit['mean_lens_dfr']:.3f}",
        f"BLIND SPOTS (underrepresented flavors): {', '.join(audit['blind_spots']) or 'none'}",
        "",
        f"QUESTION:\n{question}",
        "",
        "FLAVOR-STAMPED STRANDS:",
    ]
    for fp, resp in strand_outputs:
        lines.append(
            f"- [{fp.color.upper()} · {fp.discipline} | {fp.agent_id}:{fp.model} | bias: {fp.watch_for}]\n  {resp.strip()}"
        )
    return "\n".join(lines)


def recombine_pool_deterministic(
    question: str,
    strand_outputs: Sequence[tuple[AgentFingerprint, str]],
) -> dict[str, Any]:
    """Deterministic zero-LLM Mid/Side recombination: separates shared White Core from Color-Tagged Fringes."""
    audit = analyze_pool_spectrum([fp for fp, _ in strand_outputs])
    per_strand_words = [_content_words(resp) for _, resp in strand_outputs]
    n = len(strand_outputs)

    # Shared terms present in >= 2 distinct strands (Mid / White Core)
    word_df: dict[str, int] = {}
    for ws in per_strand_words:
        for w in ws:
            word_df[w] = word_df.get(w, 0) + 1
    shared_terms = {w for w, c in word_df.items() if c >= max(2, (n + 1) // 2)} if n >= 2 else set()

    white_core_candidates: list[tuple[float, str, AgentFingerprint]] = []
    colored_fringes: list[dict[str, str]] = []

    for idx, (fp, resp) in enumerate(strand_outputs):
        sents = _extract_sentences(resp)
        if not sents:
            continue
        # Score each sentence by shared-term overlap (Mid) vs unique-term distinctiveness (Side)
        best_mid = (-1.0, sents[0])
        best_side = (-1.0, sents[-1])
        other_words = set().union(*(per_strand_words[j] for j in range(n) if j != idx)) if n > 1 else set()
        for s in sents:
            sw = _content_words(s)
            if not sw:
                continue
            mid_score = len(sw & shared_terms) / len(sw)
            side_score = len(sw - other_words) / len(sw)
            if mid_score > best_mid[0]:
                best_mid = (mid_score, s)
            if side_score > best_side[0]:
                best_side = (side_score, s)
        white_core_candidates.append((best_mid[0], best_mid[1], fp))
        colored_fringes.append({
            "flavor": f"{fp.color} · {fp.discipline}",
            "agent": f"{fp.agent_id}:{fp.model}",
            "watch_for": fp.watch_for,
            "unique_angle": best_side[1],
        })

    white_core_candidates.sort(key=lambda x: -x[0])
    white_core = white_core_candidates[0][1] if white_core_candidates else ""

    return {
        "question": question,
        "pool_spectrum": audit,
        "white_core": white_core,
        "shared_terms": sorted(shared_terms)[:12],
        "colored_fringes": colored_fringes,
    }


def format_fingerprint_card(fp: AgentFingerprint) -> str:
    """Render a top-down Perspective Stamp: 1 Color/Lens first, then probe & spectral details."""
    lens_bar = "  ".join(
        f"{LENSES[k]['color']}({k})={fp.lens_distribution[k]*100:.0f}%"
        for k in LENS_ORDER
    )
    if fp.survey_version == STAMP_VERSION:
        detail_line = f"  Cues     : {fp.probe_choices.get('passive_cues', '')}  (O(1) passive stamp)"
    else:
        choices_str = "  ".join(f"{p.id}={fp.probe_choices.get(p.id, '?')}" for p in SURVEY_PROBES)
        detail_line = f"  Choices  : {choices_str}"
    return "\n".join(
        [
            f"[{fp.color.upper()} · {fp.wavelength_nm} · {fp.discipline}]  agent={fp.agent_id} ({fp.model})",
            f"  Bias cue : {fp.watch_for}",
            f"  Mix      : {lens_bar}  (purity={fp.purity:.2f})",
            detail_line,
            f"  Prose    : BND={fp.bnd_pct:.1f}%  ReworkR={fp.rework_risk_r:.2f}  ({fp.timestamp_utc})",
        ]
    )


def format_pool_spectrum_summary(audit: Mapping[str, Any]) -> str:
    mix_str = "  ".join(
        f"{LENSES[k]['color']}={audit['pool_mix'][k]*100:.0f}%"
        for k in LENS_ORDER
    ) if audit.get("pool_mix") else ""
    lines = [
        f"POOL SPECTRUM [{audit['verdict']}] · {audit['count']} agents · flavors: {', '.join(audit['colors'])}",
        f"  Spread : mean_lens_dFR={audit['mean_lens_dfr']:.3f}  mean_prose_dFR={audit['mean_pole_dfr']:.3f}",
        f"  Mix    : {mix_str}",
        f"  Gaps   : {', '.join(audit['blind_spots']) or 'full 4-lens coverage'}",
    ]
    for p in audit.get("pairs", []):
        agree_part = (
            f"  agree={p['choice_agreement']*100:.0f}%"
            if p.get("choice_agreement") is not None
            else ""
        )
        lines.append(
            f"  Pair   : {p['agent_a']} vs {p['agent_b']} -> "
            f"lens d_FR={p['lens_normalized_distance']:.3f}  "
            f"prose d_FR={p['pole_normalized_distance']:.3f}{agree_part}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 5. Live Survey & Pool Dispatch (delegating cold CLI runner to prism.spectrum_mod)
# ---------------------------------------------------------------------------


def run_live_survey(
    runner_spec: str,
    *,
    steer_lens: str | None = None,
    timeout_s: int = 90,
) -> AgentFingerprint:
    """Invoke a runner spec cold with SURVEY_V2 (optionally steered into a target lens) and return its Fingerprint."""
    prompt = build_survey_prompt()
    if steer_lens:
        frame = LENS_STEERING_FRAMES.get(steer_lens)
        if not frame:
            raise ValueError(f"Unknown steer_lens {steer_lens!r}; choose from {', '.join(LENS_ORDER)}")
        prompt = f"{frame}\n\n{prompt}"
    name, resolved_model, raw_text = invoke_cold_prompt(runner_spec, prompt, timeout_s=timeout_s)
    answers = parse_survey_json(raw_text)
    if len(answers) < 3:
        raise RuntimeError(f"{runner_spec} returned only {len(answers)}/6 parseable survey answers: {raw_text[:200]!r}")
    model_tag = f"{resolved_model}[{steer_lens}]" if steer_lens else resolved_model
    return fingerprint_responses(answers, agent_id=name, model=model_tag)


def fill_pool_blind_spots(
    base_fps: Sequence[AgentFingerprint],
    donor_spec: str,
    *,
    donor_baseline: AgentFingerprint | None = None,
    max_fill: int = 2,
    timeout_s: int = 90,
) -> tuple[list[tuple[str, str, AgentFingerprint, dict[str, Any]]], list[str]]:
    """Measure missing flavors in `base_fps`, steer donor slots into each gap, and verify shift via SURVEY_V2.

    Returns (filled_slots, errors) where each filled slot is (donor_spec, target_lens, verified_fp, shift_report).
    """
    audit_before = analyze_pool_spectrum(base_fps)
    gaps = list(audit_before.get("blind_spot_keys") or [])[: max(0, int(max_fill))]
    if not gaps:
        return [], []

    r_name, r_model = parse_runner_spec(donor_spec)
    donor_base = donor_baseline or next(
        (fp for fp in base_fps if fp.agent_id == r_name and (r_model is None or fp.model == r_model)),
        base_fps[0] if base_fps else None,
    )

    filled: list[tuple[str, str, AgentFingerprint, dict[str, Any]]] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(4, len(gaps))) as ex:
        fut_map = {
            ex.submit(run_live_survey, donor_spec, steer_lens=lens, timeout_s=timeout_s): lens
            for lens in gaps
        }
        for fut in as_completed(fut_map):
            lens = fut_map[fut]
            try:
                steered_fp = fut.result()
                before_share = donor_base.lens_distribution.get(lens, 0.0) if donor_base else 0.0
                after_share = steered_fp.lens_distribution.get(lens, 0.0)
                shift_dfr = (
                    compare_fingerprints(donor_base, steered_fp)["lens_normalized_distance"]
                    if donor_base
                    else 0.0
                )
                shift_rep = {
                    "target_lens": lens,
                    "target_color": LENSES[lens]["color"],
                    "before_share": round(before_share, 3),
                    "after_share": round(after_share, 3),
                    "shift_dfr": round(shift_dfr, 4),
                    "took_hold": steered_fp.dominant_lens == lens or (after_share - before_share) >= 0.25,
                }
                filled.append((donor_spec, lens, steered_fp, shift_rep))
            except Exception as exc:
                errors.append(f"{donor_spec}[{lens}]: {exc}")
    filled.sort(key=lambda x: LENS_ORDER.index(x[1]))
    return filled, errors


def run_pool_survey(specs: Sequence[str], *, timeout_s: int = 90) -> tuple[list[AgentFingerprint], list[str]]:
    """Run SURVEY_V2 across a pool of runner specs in parallel."""
    fps: list[AgentFingerprint] = []
    errors: list[str] = []
    by_idx: dict[int, AgentFingerprint] = {}
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(specs)))) as ex:
        fut_map = {ex.submit(run_live_survey, spec, timeout_s=timeout_s): (i, spec) for i, spec in enumerate(specs)}
        for fut in as_completed(fut_map):
            i, spec = fut_map[fut]
            try:
                by_idx[i] = fut.result()
            except Exception as exc:
                errors.append(f"{spec}: {exc}")
    for i in sorted(by_idx):
        fps.append(by_idx[i])
    return fps, errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prism Constant-Survey Agent Fingerprinting & Spectral Pool (H-18)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show-survey", help="Print the 6-probe zero-consensus Constant Survey (SURVEY_V2)")

    p_score = sub.add_parser("score", help="Score a JSON file of answers offline (0 LLM calls)")
    p_score.add_argument("answers_json", type=Path)
    p_score.add_argument("--agent", default="agent")
    p_score.add_argument("--model", default="unknown")
    p_score.add_argument("--log", type=Path, default=None)

    p_run = sub.add_parser("survey", help="Run SURVEY_V2 cold in parallel across runner[:model] specs")
    p_run.add_argument(
        "--runners",
        default="agy:gemini-4-neon-medium,agy:claude-opus-5-5-medium,codex:gpt-6.3-astra",
        help="Comma-separated runner[:model] specs",
    )
    p_run.add_argument("--log", type=Path, default=Path("notes/agent_fingerprints_v2.jsonl"))

    p_pool = sub.add_parser("pool", help="Ask a question across a flavor-calibrated pool and recombine into 1 response")
    p_pool.add_argument("question", help="The real question or decision to run across the full spectrum")
    p_pool.add_argument(
        "--runners",
        default="agy:gemini-4-neon-medium,agy:claude-opus-5-5-medium,codex:gpt-6.3-astra",
    )
    p_pool.add_argument(
        "--synthesizer",
        default="agy:claude-opus-5-5-medium",
        help="Runner[:model] for white-light synthesis, or 'none' for pure zero-LLM Mid/Side recombination",
    )
    p_pool.add_argument(
        "--fill-blind-spots",
        action="store_true",
        help="Detect underrepresented flavors, spawn steered slots verified via SURVEY_V2, and include them in recombination",
    )
    p_pool.add_argument(
        "--fill-donor",
        default="",
        help="Runner[:model] used to fill blind-spot slots (defaults to first runner in --runners)",
    )
    p_pool.add_argument("--log", type=Path, default=Path("notes/agent_fingerprints_v2.jsonl"))

    p_drift = sub.add_parser("drift", help="Measure Fisher-Rao drift and periodicity from a JSONL log")
    p_drift.add_argument("--log", type=Path, default=Path("notes/agent_fingerprints_v2.jsonl"))

    p_stamp = sub.add_parser("stamp", help="O(1) zero-LLM passive flavor stamp on any response text or file")
    p_stamp.add_argument("text_or_path", help="Raw response text or path to a text file")
    p_stamp.add_argument("--agent", default="agent")
    p_stamp.add_argument("--model", default="unknown")

    p_mod = sub.add_parser(
        "modulate",
        help="O(1) derive a full 4-band spectrum from 1 basis answer (optional --ac or zero-.ac Valence-0 lift)",
    )
    p_mod.add_argument("question", help="The real question or decision")
    p_mod.add_argument("--ac", default="", help="Optional path to .ac file or inline contract (omit for zero-.ac mode)")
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

    args = parser.parse_args(argv)
    if args.cmd == "show-survey":
        print(build_survey_prompt())
        return 0

    if args.cmd == "score":
        answers = json.loads(args.answers_json.read_text(encoding="utf-8"))
        fp = fingerprint_responses(answers, agent_id=args.agent, model=args.model)
        if args.log:
            append_fingerprint_log(fp, args.log)
        print(format_fingerprint_card(fp))
        return 0

    if args.cmd == "survey":
        specs = [x.strip() for x in args.runners.split(",") if x.strip()]
        fps, errs = run_pool_survey(specs)
        for err in errs:
            print(f"[SKIP] {err}", file=sys.stderr)
        for fp in fps:
            append_fingerprint_log(fp, args.log)
            print(format_fingerprint_card(fp))
            print()
        if fps:
            print(format_pool_spectrum_summary(analyze_pool_spectrum(fps)))
        return 0

    if args.cmd == "pool":
        specs = [x.strip() for x in args.runners.split(",") if x.strip()]
        # Reuse latest cached V2 fingerprint per (agent, model) when available, else run cold survey
        cached = {(fp.agent_id, fp.model): fp for fp in load_fingerprint_log(args.log) if fp.survey_version == SURVEY_VERSION}
        fps_by_spec: dict[str, AgentFingerprint] = {}
        missing: list[str] = []
        for s in specs:
            r, m = parse_runner_spec(s)
            key = (r, m or ("gpt-6.3-astra" if r == "codex" else "agy-default"))
            if key in cached:
                fps_by_spec[s] = cached[key]
            else:
                missing.append(s)
        if missing:
            new_fps, errs = run_pool_survey(missing)
            for err in errs:
                print(f"[SKIP survey] {err}", file=sys.stderr)
            for fp in new_fps:
                append_fingerprint_log(fp, args.log)
                for s in missing:
                    r, m = parse_runner_spec(s)
                    if r == fp.agent_id and (m is None or m == fp.model):
                        fps_by_spec[s] = fp

        # Active Spectral Blind-Spot Filling (verified empirically against SURVEY_V2!)
        slot_jobs: list[tuple[str, str | None, AgentFingerprint]] = [
            (s, None, fps_by_spec[s]) for s in specs if s in fps_by_spec
        ]
        if args.fill_blind_spots and slot_jobs:
            donor = args.fill_donor.strip() or slot_jobs[0][0]
            d_r, d_m = parse_runner_spec(donor)
            donor_key = (d_r, d_m or ("gpt-6.3-astra" if d_r == "codex" else "agy-default"))
            donor_base_fp = cached.get(donor_key)
            base_fps = [fp for _, _, fp in slot_jobs]
            audit_pre = analyze_pool_spectrum(base_fps)
            print("=== PRE-FILL POOL AUDIT ===")
            print(format_pool_spectrum_summary(audit_pre))
            filled, fill_errs = fill_pool_blind_spots(base_fps, donor, donor_baseline=donor_base_fp)
            for err in fill_errs:
                print(f"[SKIP fill] {err}", file=sys.stderr)
            for d_spec, target_lens, steered_fp, shift in filled:
                append_fingerprint_log(steered_fp, args.log)
                status = "VERIFIED" if shift["took_hold"] else "WEAK_SHIFT"
                print(
                    f"[FILL {status}] {d_spec} -> {shift['target_color']}({target_lens}): "
                    f"{shift['before_share']*100:.0f}% -> {shift['after_share']*100:.0f}% "
                    f"(shift d_FR={shift['shift_dfr']:.3f}, landed={steered_fp.color}:{steered_fp.dominant_lens})"
                )
                if shift["took_hold"]:
                    slot_jobs.append((d_spec, target_lens, steered_fp))
            print()

        # Ask the real question in parallel across ALL calibrated base + verified steered agents
        base_q = f"Answer concisely (3-4 sentences max) from your honest perspective:\n\n{args.question}"
        strands: list[tuple[AgentFingerprint, str]] = []
        with ThreadPoolExecutor(max_workers=min(6, max(1, len(slot_jobs)))) as ex:
            futs = {}
            for s, steer_lens, fp in slot_jobs:
                q_prompt = f"{LENS_STEERING_FRAMES[steer_lens]}\n\n{base_q}" if steer_lens else base_q
                futs[ex.submit(invoke_cold_prompt, s, q_prompt)] = (s, steer_lens, fp)
            for fut in as_completed(futs):
                s, steer_lens, fp = futs[fut]
                try:
                    _, _, txt = fut.result()
                    strands.append((fp, txt.strip()))
                except Exception as exc:
                    tag = f"{s}[{steer_lens}]" if steer_lens else s
                    print(f"[SKIP answer] {tag}: {exc}", file=sys.stderr)

        if not strands:
            print("No strands succeeded.", file=sys.stderr)
            return 1

        audit = analyze_pool_spectrum([fp for fp, _ in strands])
        print(format_pool_spectrum_summary(audit))
        print("\n=== FLAVOR-STAMPED STRANDS ===")
        for fp, resp in strands:
            print(f"\n[{fp.color.upper()} · {fp.discipline} | {fp.agent_id}:{fp.model}]")
            print(f"  (Bias cue: {fp.watch_for})")
            print(f"  {resp}")

        if args.synthesizer.strip().lower() == "none":
            det = recombine_pool_deterministic(args.question, strands)
            print("\n=== WHITE-LIGHT RECOMBINATION (ZERO-LLM MID/SIDE) ===")
            print("White Core:", det["white_core"])
            for fr in det["colored_fringes"]:
                print(f"  [{fr['flavor']}] {fr['unique_angle']}")
        else:
            synth_prompt = build_recombination_prompt(args.question, strands)
            _, s_model, white_resp = invoke_cold_prompt(args.synthesizer, synth_prompt)
            print(f"\n=== WHITE-LIGHT RECOMBINED RESPONSE (DHSPL via {s_model}) ===")
            print(white_resp.strip())
        return 0

    if args.cmd == "drift":
        all_runs = load_fingerprint_log(args.log)
        by_key: dict[str, list[AgentFingerprint]] = {}
        for fp in all_runs:
            by_key.setdefault(f"{fp.agent_id}:{fp.model}", []).append(fp)
        for aid, runs in sorted(by_key.items()):
            rep = analyze_drift_series(runs)
            print(
                f"{aid}: n={rep['count']}  verdict={rep['verdict']}  "
                f"mean_lens_dFR={rep['mean_step_fr']:.3f}  mean_prose_dFR={rep['mean_pole_step_fr']:.3f}  "
                f"flips={rep['lens_flips']}  lag2/lag1={rep['lag1_to_lag2_ratio']}"
            )
            if rep.get("dominant_sequence"):
                print(f"  sequence: {' -> '.join(rep['dominant_sequence'])}")
        return 0

    if args.cmd == "stamp":
        raw_arg = args.text_or_path
        body = Path(raw_arg).read_text(encoding="utf-8") if Path(raw_arg).is_file() else raw_arg
        fp = stamp_text(body, agent_id=args.agent, model=args.model)
        print(format_fingerprint_card(fp))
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
        res = modulate_from_basis(
            args.question,
            basis_txt,
            ac_arg,
            basis_agent=b_agent,
            basis_model=b_model,
            modulator_spec=args.modulator,
        )
        print(format_modulation_report(res))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
