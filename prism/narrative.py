"""Prism Narrative — Zero-Dependency Literary & Prose Spectral Analysis Engine.

Opt-in, pure-stdlib narrative spectroscopy module isolated from Prism's code-compression
hot paths (zero import-time, runtime, or MCP-schema overhead unless explicitly invoked via
`prism narrative` or `import prism.narrative`).

Built directly from empirical falsification on literary prose (Jerome Bixby's *It's a Good
Life*), isolating the mathematical primitives that transfer cleanly from code to narrative
while stripping out code-biased homonym lexicons:

  1. **Blank-Line-Collapsed Paragraph 1D FFT (`analyze_paragraph_fft`)**:
     Computes a Hann-windowed radix-2 FFT over paragraph word-length waveforms (avoiding
     the synthetic 0.50 Hz Nyquist spike caused by double-spaced paragraph breaks in raw
     line-stream FFTs), paired with an exact shuffled-paragraph null control and Shannon
     effective-bin resolution `exp(H)` across 12 frequency bins.
  2. **Zero-Dictionary Graph Laplacian Structural Hubs (`analyze_structural_hubs`)**:
     Runs `prism.eidophone.blind_laplacian_poles` on the token co-occurrence graph to
     separate grammatical glue from localized narrative payload—surfacing *Content Hubs*
     (proper nouns or thematic anchors that fuse into the structural backbone near the
     Fiedler zero nodal line `|psi_1| ~ 0`).
  3. **Quoted-vs-Unquoted Subtext Phase Delta (`analyze_subtext_phase_delta`)**:
     Splits spoken dialogue (`"..."` / `“...”`) from narration/interiority and measures
     lexical Jensen-Shannon divergence (bits), generative-vs-prohibitive polarity flip,
     negation/interiority asymmetry, spatial narrative-time FFT phase shift, and the
     exact attenuated (spoken-only) vs. injected (unspoken-only) concept sets.
  4. **Exact Permutation-Normalized 20-Bin Fourier Phase Chords (`extract_narrative_chords`)**:
     Pure-stdlib sparse circular DFT (`O(k_bins * count)` per candidate word) normalized
     against exact uniform-shuffle expectation `k(N - k) / (N - 1)` with a live shuffled
     null control—recovering chronological scene/motif clusters with zero LLM and zero AST.
  5. **Narrative Spectral Arc & Lossless Scene Skeleton (`analyze_narrative_arc`,
     `extract_narrative_skeleton`)**:
     Tracks dialogue share, lexical novelty, negation/interiority density, punctuation
     rhythm, and distinctive TF-lift terms across narrative time, plus optional disjoint
     `SkeletonEvent` segmentation for headingless prose (100% lossless hydration).

100% pure Python 3.10+ standard library. Zero external dependencies.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import random
import re
from typing import Any, Mapping, Sequence

from prism.eidophone import blind_laplacian_poles
from prism.platonic_hz import SequenceFFTSpectrum, _fft_radix2, fft_bin_signal
from prism.skeleton_types import SkeletonEvent, _make_event, estimate_tokens, split_source_lines

__all__ = [
    "DialogueNarrationSplit",
    "ParagraphFFTSpectrum",
    "StructuralHubReport",
    "SubtextPhaseDelta",
    "NarrativeChord",
    "NarrativeChordReport",
    "NarrativeBandSpectrum",
    "NarrativeArcSlice",
    "NarrativeReport",
    "split_paragraphs",
    "split_dialogue_narration",
    "analyze_paragraph_fft",
    "analyze_structural_hubs",
    "analyze_subtext_phase_delta",
    "extract_narrative_chords",
    "compute_narrative_band_spectrum",
    "analyze_narrative_arc",
    "extract_narrative_skeleton",
    "analyze_narrative",
    "compare_narratives",
    "format_narrative_report",
    "format_narrative_comparison",
]

# ---------------------------------------------------------------------------
# Tokenizers & Transparent English Function/Register Sets (Zero Code Homonyms)
# ---------------------------------------------------------------------------

_WORD_RX = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
_PLAIN_WORD_RX = re.compile(r"[A-Za-z]+")
_NARRATIVE_TOK_RX = re.compile(
    r"--|—|\.\.\.|[A-Za-z]+(?:['’][A-Za-z]+)?|\d+(?:\.\d+)?|[^\sA-Za-z0-9]"
)

#: Standard English grammatical glue excluded when surfacing *Content Hubs* or thematic lift.
_FUNCTION_WORDS: frozenset[str] = frozenset(
    {
        "a", "an", "the", "and", "or", "but", "nor", "for", "yet", "so",
        "in", "on", "at", "to", "from", "by", "with", "of", "into", "onto",
        "out", "up", "down", "over", "under", "about", "above", "below",
        "between", "through", "during", "before", "after", "around", "across",
        "off", "near", "as", "than", "like", "until", "till", "upon", "within",
        "is", "am", "are", "was", "were", "be", "been", "being",
        "have", "has", "had", "do", "does", "did",
        "will", "would", "shall", "should", "can", "could", "may", "might", "must",
        "it", "its", "he", "him", "his", "she", "her", "hers", "they", "them", "their",
        "theirs", "we", "us", "our", "ours", "you", "your", "yours", "i", "me", "my", "mine",
        "this", "that", "these", "those", "there", "here", "where", "when", "why", "how",
        "who", "whom", "whose", "which", "what", "if", "then", "else", "while", "because",
        "though", "although", "since", "unless", "whether", "not", "no", "all", "any",
        "some", "each", "every", "both", "few", "more", "most", "other", "such", "own",
        "same", "too", "very", "just", "only", "now", "still", "even", "also", "back",
        "well", "way", "one", "two", "much", "many", "again", "once", "ever", "always",
        "never", "nothing", "something", "anything", "everything", "someone", "everyone",
        "everybody", "nobody", "somebody", "anybody", "s", "t", "d", "ll", "ve", "re", "m",
        "said", "says", "asked", "replied", "answered", "told", "went", "came", "come",
        "go", "going", "got", "get", "make", "made", "take", "took", "put", "set",
        "been", "were", "could", "would", "should", "didn", "don", "doesn", "wasn",
        "weren", "couldn", "wouldn", "shouldn", "isn", "aren", "hadn", "hasn", "haven",
        "won", "ain", "can't", "don't", "didn't", "doesn't", "wasn't", "weren't",
        "couldn't", "wouldn't", "shouldn't", "isn't", "aren't", "hadn't", "hasn't",
        "haven't", "won't", "it's", "that's", "there's", "he's", "she's", "i'm", "i've",
        "i'd", "i'll", "you're", "you've", "you'd", "you'll", "we're", "they're",
    }
)

_PRONOUN_VOICE_WORDS: frozenset[str] = frozenset(
    {
        "i", "me", "my", "mine", "myself",
        "we", "us", "our", "ours", "ourselves",
        "you", "your", "yours", "yourself", "yourselves",
        "he", "him", "his", "himself",
        "she", "her", "hers", "herself",
        "they", "them", "their", "theirs", "themselves",
    }
)

#: Affirmative / generative verbs & markers (aligned with Prism's polarity axis, prose-safe).
_GENERATIVE_MARKERS: frozenset[str] = frozenset(
    {
        "yes", "good", "fine", "nice", "wonderful", "lovely", "happy", "glad", "joy",
        "sweet", "swell", "pleasant", "cheerful", "bright", "warm", "kind", "dear",
        "love", "loved", "loving", "smile", "smiled", "smiling", "laugh", "laughed",
        "laughing", "play", "played", "playing", "sing", "sang", "singing", "create",
        "make", "build", "grow", "grew", "hope", "hoped", "hoping", "wish", "wished",
        "welcome", "please", "thank", "thanks", "bless", "blessed", "beautiful", "best",
        "right", "safe", "peace", "gentle", "comfort", "merry", "delight", "delighted",
        "sure", "okay", "alright", "true", "fun", "enjoy", "enjoyed", "imagine", "find",
        "sunshine", "goodness", "darling", "honey", "friends", "friend",
    }
)

#: Prohibitive, negation, and erasure markers.
_PROHIBITIVE_MARKERS: frozenset[str] = frozenset(
    {
        "no", "not", "never", "none", "nothing", "nowhere", "nobody", "neither", "nor",
        "without", "stop", "stopped", "cannot", "can't", "don't", "didn't", "doesn't",
        "won't", "wouldn't", "couldn't", "shouldn't", "wasn't", "weren't", "isn't",
        "aren't", "hadn't", "hasn't", "haven't", "ain't", "mustn't", "mightn't",
        "don", "didn", "doesn", "won", "wouldn", "couldn", "shouldn", "wasn", "weren",
        "isn", "aren", "hadn", "hasn", "haven", "ain", "forbid", "forbidden", "refuse",
        "refused", "deny", "denied", "hush", "quiet", "silence", "silent", "mute",
        "dead", "death", "die", "died", "dying", "kill", "killed", "killing", "murder",
        "grave", "nothingness", "empty", "void", "dark", "darkness", "darkened", "lost",
        "gone", "vanished", "disappeared", "destroyed", "ruin", "ruined", "broken",
    }
)

#: Cognitive / interiority markers (mental state, observation, hidden thought).
_INTERIORITY_MARKERS: frozenset[str] = frozenset(
    {
        "thought", "thoughts", "think", "thinking", "mind", "minds", "brain", "knew",
        "know", "knowing", "wonder", "wondered", "wondering", "felt", "feel", "feeling",
        "feelings", "remember", "remembered", "memory", "imagine", "imagined", "dream",
        "dreamed", "dreaming", "sense", "sensed", "senses", "realize", "realized",
        "suppose", "supposed", "believe", "believed", "doubt", "doubted", "suspect",
        "suspected", "afraid", "fear", "fears", "feared", "terror", "terrified",
        "fright", "frightened", "dread", "dreaded", "horror", "horrible", "panic",
        "anxious", "nervous", "mad", "madness", "insane", "sane", "calm", "calmly",
        "secret", "secretly", "eyes", "watched", "watching", "stared", "staring",
        "listened", "listening", "heard", "hearing", "mumble", "mumbled", "mumbling",
        "whisper", "whispered", "whispering", "soul", "heart", "conscience", "guilt",
    }
)

_EXPLICIT_SCENE_BREAK_RX = re.compile(
    r"^\s*(?:"
    r"(?:\*\s*){3,}"
    r"|(?:-\s*){3,}"
    r"|(?:_\s*){3,}"
    r"|#{1,3}\s+\S+"
    r"|(?:CHAPTER|PART|SECTION|ACT|SCENE|BOOK)\s+[A-Za-z0-9IVXLCDM]+\b.*"
    r"|[IVXLCDM]{1,6}\.?\s*$"
    r")\s*$"
)

# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DialogueNarrationSplit:
    """Clean separation of spoken dialogue (`"..."` / `“...”`) vs. narration/interiority."""

    paragraphs: tuple[str, ...]
    utterances: tuple[tuple[int, str], ...]
    dialogue_text: str
    narration_text: str
    total_words: int
    dialogue_words: int
    narration_words: int
    dialogue_word_share: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "paragraphs": len(self.paragraphs),
            "utterances": len(self.utterances),
            "total_words": self.total_words,
            "dialogue_words": self.dialogue_words,
            "narration_words": self.narration_words,
            "dialogue_word_share": round(self.dialogue_word_share, 4),
        }


@dataclass(frozen=True)
class ParagraphFFTSpectrum:
    """Blank-line-collapsed 1D paragraph rhythm FFT with shuffled null & effective-bin count."""

    spectrum: SequenceFFTSpectrum
    null_low_hz_share: float
    null_centroid_hz: float
    low_hz_excess: float
    dominant_period_paras: float
    effective_bins: float
    mean_para_words: float
    para_words_cv: float

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.spectrum.to_dict(),
            "null_low_hz_share": round(self.null_low_hz_share, 4),
            "null_centroid_hz": round(self.null_centroid_hz, 4),
            "low_hz_excess": round(self.low_hz_excess, 3),
            "dominant_period_paras": round(self.dominant_period_paras, 2),
            "effective_bins": round(self.effective_bins, 3),
            "mean_para_words": round(self.mean_para_words, 2),
            "para_words_cv": round(self.para_words_cv, 3),
        }


@dataclass(frozen=True)
class StructuralHubReport:
    """Zero-dictionary Graph Laplacian structural-backbone vs. payload-lobe decomposition."""

    fiedler_lambda: float
    blind_bnd_pct: float
    blind_ent_pct: float
    structural_tokens: tuple[dict[str, Any], ...]
    content_hubs: tuple[dict[str, Any], ...]
    payload_tokens: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "fiedler_lambda": round(self.fiedler_lambda, 4),
            "blind_bnd_pct": round(self.blind_bnd_pct, 2),
            "blind_ent_pct": round(self.blind_ent_pct, 2),
            "structural_tokens": list(self.structural_tokens),
            "content_hubs": list(self.content_hubs),
            "payload_tokens": list(self.payload_tokens),
        }


@dataclass(frozen=True)
class SubtextPhaseDelta:
    """Spoken Dialogue (Surface Mask) vs. Narration/Interiority (Unspoken Reality) Phase Delta."""

    mode: str  # "dual_track" | "monologue_only" | "dialogue_only"
    dialogue_words: int
    narration_words: int
    dialogue_share: float
    js_divergence_bits: float
    shared_content_overlap_pct: float
    polarity_dialogue: float
    polarity_narration: float
    polarity_shift: float  # polarity_dialogue - polarity_narration (positive = cheerier aloud)
    generative_per_1k_dialogue: float
    generative_per_1k_narration: float
    prohibitive_per_1k_dialogue: float
    prohibitive_per_1k_narration: float
    interiority_per_1k_dialogue: float
    interiority_per_1k_narration: float
    envelope_phase_delay_deg: float
    envelope_coherence: float
    subtext_tension: float
    transmitted_concepts: tuple[str, ...]
    attenuated_spoken_only: tuple[str, ...]
    injected_unspoken_only: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "dialogue_words": self.dialogue_words,
            "narration_words": self.narration_words,
            "dialogue_share": round(self.dialogue_share, 4),
            "js_divergence_bits": round(self.js_divergence_bits, 4),
            "shared_content_overlap_pct": round(self.shared_content_overlap_pct, 1),
            "polarity_dialogue": round(self.polarity_dialogue, 3),
            "polarity_narration": round(self.polarity_narration, 3),
            "polarity_shift": round(self.polarity_shift, 3),
            "generative_per_1k_dialogue": round(self.generative_per_1k_dialogue, 2),
            "generative_per_1k_narration": round(self.generative_per_1k_narration, 2),
            "prohibitive_per_1k_dialogue": round(self.prohibitive_per_1k_dialogue, 2),
            "prohibitive_per_1k_narration": round(self.prohibitive_per_1k_narration, 2),
            "interiority_per_1k_dialogue": round(self.interiority_per_1k_dialogue, 2),
            "interiority_per_1k_narration": round(self.interiority_per_1k_narration, 2),
            "envelope_phase_delay_deg": round(self.envelope_phase_delay_deg, 1),
            "envelope_coherence": round(self.envelope_coherence, 3),
            "subtext_tension": round(self.subtext_tension, 3),
            "transmitted_concepts": list(self.transmitted_concepts),
            "attenuated_spoken_only": list(self.attenuated_spoken_only),
            "injected_unspoken_only": list(self.injected_unspoken_only),
        }


@dataclass(frozen=True)
class NarrativeChord:
    """Chronologically localized Fourier phase-locked motif cluster."""

    position_pct: float
    mean_low_ratio: float
    members: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "position_pct": round(self.position_pct, 1),
            "mean_low_ratio": round(self.mean_low_ratio, 2),
            "members": list(self.members),
        }


@dataclass(frozen=True)
class NarrativeChordReport:
    """Zero-LLM 20-bin Fourier phase-locked narrative chords with shuffled null control."""

    k_bins: int
    total_tokens: int
    candidate_tokens: int
    chords: tuple[NarrativeChord, ...]
    null_chords_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "k_bins": self.k_bins,
            "total_tokens": self.total_tokens,
            "candidate_tokens": self.candidate_tokens,
            "chords_count": len(self.chords),
            "null_chords_count": self.null_chords_count,
            "chords": [c.to_dict() for c in self.chords],
        }


@dataclass(frozen=True)
class NarrativeBandSpectrum:
    """Permutation-normalized long-wavelength Wiener-Khinchin coherence across 4 prose bands."""

    total_tokens: int
    unique_tokens: int
    bands: Mapping[str, Mapping[str, float | int]]
    null_bands: Mapping[str, Mapping[str, float | int]]
    phase_label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_tokens": self.total_tokens,
            "unique_tokens": self.unique_tokens,
            "phase_label": self.phase_label,
            "bands": {k: dict(v) for k, v in self.bands.items()},
            "null_bands": {k: dict(v) for k, v in self.null_bands.items()},
        }


@dataclass(frozen=True)
class NarrativeArcSlice:
    """One chronological slice of the story's spectral/rhetorical trajectory."""

    index: int
    pct_start: float
    pct_end: float
    paragraphs: int
    words: int
    dialogue_pct: float
    polarity: float
    interiority_per_1k: float
    exclamations_per_1k: float
    dashes_per_1k: float
    lexical_novelty_pct: float
    distinctive_terms: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "pct_start": round(self.pct_start, 1),
            "pct_end": round(self.pct_end, 1),
            "paragraphs": self.paragraphs,
            "words": self.words,
            "dialogue_pct": round(self.dialogue_pct, 1),
            "polarity": round(self.polarity, 3),
            "interiority_per_1k": round(self.interiority_per_1k, 1),
            "exclamations_per_1k": round(self.exclamations_per_1k, 1),
            "dashes_per_1k": round(self.dashes_per_1k, 1),
            "lexical_novelty_pct": round(self.lexical_novelty_pct, 1),
            "distinctive_terms": list(self.distinctive_terms),
        }


@dataclass(frozen=True)
class NarrativeReport:
    """Complete zero-dependency Prism Narrative analysis report for a literary/prose text."""

    title: str
    path: str
    raw_tokens: int
    total_words: int
    paragraph_count: int
    split: DialogueNarrationSplit
    paragraph_fft: ParagraphFFTSpectrum
    structural_hubs: StructuralHubReport
    subtext_delta: SubtextPhaseDelta
    chords: NarrativeChordReport
    band_spectrum: NarrativeBandSpectrum
    arc: tuple[NarrativeArcSlice, ...]
    skeleton_events_count: int
    skeleton_compression_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "path": self.path,
            "raw_tokens": self.raw_tokens,
            "total_words": self.total_words,
            "paragraph_count": self.paragraph_count,
            "split": self.split.to_dict(),
            "paragraph_fft": self.paragraph_fft.to_dict(),
            "structural_hubs": self.structural_hubs.to_dict(),
            "subtext_delta": self.subtext_delta.to_dict(),
            "chords": self.chords.to_dict(),
            "band_spectrum": self.band_spectrum.to_dict(),
            "arc": [s.to_dict() for s in self.arc],
            "skeleton_events_count": self.skeleton_events_count,
            "skeleton_compression_ratio": round(self.skeleton_compression_ratio, 2),
        }


# ---------------------------------------------------------------------------
# 1. Paragraph Splitting & Dialogue/Narration Separation
# ---------------------------------------------------------------------------


def _normalize_quotes(text: str) -> str:
    return (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )


def split_paragraphs(text: str) -> tuple[str, ...]:
    """Collapse blank-line separators and return clean non-empty paragraphs.

    Supports both blank-line-separated prose (joining soft-wrapped lines inside a paragraph)
    and single-newline-per-paragraph files (falling back to non-empty lines when no blank
    lines exist).
    """
    if not text or not text.strip():
        return ()
    norm = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if re.search(r"\n[ \t]*\n", norm):
        blocks = re.split(r"\n[ \t]*\n+", norm)
        paras: list[str] = []
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if not lines:
                continue
            joined = " ".join(lines)
            if not _EXPLICIT_SCENE_BREAK_RX.match(joined):
                paras.append(joined)
        return tuple(paras)
    return tuple(
        ln.strip()
        for ln in norm.splitlines()
        if ln.strip() and not _EXPLICIT_SCENE_BREAK_RX.match(ln.strip())
    )


def _is_scare_quote(inner: str, before: str) -> bool:
    """Distinguish a 1-word inline scare-quote (`the afternoon "sun,"`) from spoken dialogue."""
    words = _PLAIN_WORD_RX.findall(inner)
    if len(words) != 1:
        return False
    stripped = inner.strip()
    # Spoken one-word utterances are usually capitalized ("No!", "Amy!") or end with !/?
    if stripped.endswith(("!", "?")):
        return False
    if before.strip() == "":
        return False
    return words[0][0].islower()


def split_dialogue_narration(text: str) -> DialogueNarrationSplit:
    """Split prose cleanly into Spoken Dialogue (`"..."` / `“...”`) vs. Narration/Interiority."""
    paras = split_paragraphs(text)
    dial_chunks: list[str] = []
    narr_chunks: list[str] = []
    utterances: list[tuple[int, str]] = []

    for idx, raw_p in enumerate(paras):
        p = _normalize_quotes(raw_p)
        # Handle standard English multi-paragraph continuation quotes (opening `"` with no closing `"`)
        if p.count('"') % 2 == 1:
            p = p.rstrip() + '"'
        parts = re.split(r'("[^"]*")', p)
        n_buf: list[str] = []
        prefix_so_far = ""
        for seg in parts:
            if seg.startswith('"') and seg.endswith('"') and len(seg) >= 2:
                inner = seg[1:-1].strip()
                if not inner:
                    continue
                if _is_scare_quote(inner, prefix_so_far):
                    n_buf.append(inner)
                else:
                    dial_chunks.append(inner)
                    utterances.append((idx, inner))
            else:
                if seg.strip():
                    n_buf.append(seg.strip())
            prefix_so_far += seg
        if n_buf:
            narr_chunks.append(" ".join(n_buf))

    dial_text = "\n".join(dial_chunks)
    narr_text = "\n".join(narr_chunks)
    d_words = len(_WORD_RX.findall(dial_text))
    n_words = len(_WORD_RX.findall(narr_text))
    tot = d_words + n_words
    return DialogueNarrationSplit(
        paragraphs=paras,
        utterances=tuple(utterances),
        dialogue_text=dial_text,
        narration_text=narr_text,
        total_words=tot,
        dialogue_words=d_words,
        narration_words=n_words,
        dialogue_word_share=(d_words / tot) if tot else 0.0,
    )


# ---------------------------------------------------------------------------
# 2. Blank-Line-Collapsed Paragraph 1D FFT & Effective Spectral Bins
# ---------------------------------------------------------------------------


def _effective_bins(bins: Sequence[float]) -> float:
    """Shannon effective bin count `exp(H)` over a non-negative spectral bin profile."""
    total = sum(max(0.0, float(v)) for v in bins)
    if total <= 1e-15:
        return 0.0
    h = 0.0
    for v in bins:
        p = max(0.0, float(v)) / total
        if p > 1e-15:
            h -= p * math.log(p)
    return math.exp(h)


def analyze_paragraph_fft(
    text: str,
    *,
    num_bins: int = 12,
    null_seed: int | None = 42,
) -> ParagraphFFTSpectrum:
    """Compute a 1D Hann-windowed FFT over blank-line-collapsed paragraph word lengths.

    Eliminates the synthetic `0.50 Hz` Nyquist oscillation triggered by blank lines
    separating paragraphs in standard prose files, and benchmarks low-frequency narrative
    waves against a deterministic shuffled-paragraph null control.
    """
    paras = split_paragraphs(text)
    lengths = [float(len(_WORD_RX.findall(p))) for p in paras]
    spec = fft_bin_signal(lengths, num_bins=num_bins)

    if len(lengths) >= 4:
        mean_len = sum(lengths) / len(lengths)
        var_len = sum((x - mean_len) ** 2 for x in lengths) / len(lengths)
        cv = math.sqrt(var_len) / mean_len if mean_len > 1e-9 else 0.0
    elif lengths:
        mean_len = sum(lengths) / len(lengths)
        cv = 0.0
    else:
        mean_len = 0.0
        cv = 0.0

    # Shuffled-paragraph null control (average of 5 deterministic permutations)
    if len(lengths) >= 4 and null_seed is not None:
        rng = random.Random(null_seed)
        null_lows: list[float] = []
        null_cents: list[float] = []
        buf = list(lengths)
        for _ in range(5):
            rng.shuffle(buf)
            ns = fft_bin_signal(buf, num_bins=num_bins)
            null_lows.append(ns.low_hz_share)
            null_cents.append(ns.spectral_centroid_hz)
        null_low = sum(null_lows) / len(null_lows)
        null_cent = sum(null_cents) / len(null_cents)
    else:
        null_low = spec.low_hz_share
        null_cent = spec.spectral_centroid_hz

    low_excess = (spec.low_hz_share / null_low) if null_low > 1e-9 else 1.0
    dom_period = (1.0 / spec.peak_hz) if spec.peak_hz > 1e-9 else 0.0
    eff_bins = _effective_bins(spec.bins_12)

    return ParagraphFFTSpectrum(
        spectrum=spec,
        null_low_hz_share=null_low,
        null_centroid_hz=null_cent,
        low_hz_excess=low_excess,
        dominant_period_paras=dom_period,
        effective_bins=eff_bins,
        mean_para_words=mean_len,
        para_words_cv=cv,
    )


# ---------------------------------------------------------------------------
# 3. Zero-Dictionary Graph Laplacian Structural Hubs
# ---------------------------------------------------------------------------


def analyze_structural_hubs(
    text: str,
    *,
    window: int = 2,
    max_vocab: int = 64,
) -> StructuralHubReport:
    """Run blind Graph Laplacian separation and identify Content Hubs fused into syntax."""
    raw = blind_laplacian_poles(_normalize_quotes(text), window=window, max_vocab=max_vocab)
    struct_toks = tuple(raw.get("structural_tokens", ()))
    payload_toks = tuple(raw.get("payload_tokens", ()))

    content_hubs: list[dict[str, Any]] = []
    for item in struct_toks:
        tok = str(item.get("token", "")).lower()
        if not tok or not tok[0].isalpha() or len(tok) < 3:
            continue
        if tok in _FUNCTION_WORDS:
            continue
        content_hubs.append(dict(item))

    return StructuralHubReport(
        fiedler_lambda=float(raw.get("fiedler_lambda", 0.0)),
        blind_bnd_pct=float(raw.get("blind_bnd_pct", 0.0)),
        blind_ent_pct=float(raw.get("blind_ent_pct", 0.0)),
        structural_tokens=struct_toks,
        content_hubs=tuple(content_hubs),
        payload_tokens=payload_toks,
    )


# ---------------------------------------------------------------------------
# 4. Quoted-vs-Unquoted Subtext Phase Delta (Pure Stdlib)
# ---------------------------------------------------------------------------


def _extract_lower_words(text: str) -> list[str]:
    return [w.lower() for w in _WORD_RX.findall(_normalize_quotes(text))]


def _extract_content_words(words: Sequence[str]) -> list[str]:
    return [w for w in words if len(w) >= 3 and w not in _FUNCTION_WORDS]


def _js_divergence_bits(ca: Counter[str], cb: Counter[str]) -> float:
    ta = sum(ca.values())
    tb = sum(cb.values())
    if ta == 0 or tb == 0:
        return 0.0
    vocab = set(ca) | set(cb)
    js = 0.0
    for w in vocab:
        pa = ca[w] / ta
        pb = cb[w] / tb
        pm = 0.5 * (pa + pb)
        if pa > 0.0:
            js += 0.5 * pa * math.log2(pa / pm)
        if pb > 0.0:
            js += 0.5 * pb * math.log2(pb / pm)
    return js


def _polarity_metrics(words: Sequence[str]) -> tuple[float, float, float, float]:
    """Return `(polarity, gen_per_1k, pro_per_1k, interiority_per_1k)`."""
    n = max(1, len(words))
    gen = sum(1 for w in words if w in _GENERATIVE_MARKERS)
    pro = sum(1 for w in words if w in _PROHIBITIVE_MARKERS)
    intr = sum(1 for w in words if w in _INTERIORITY_MARKERS)
    pol = (gen - pro) / max(1, gen + pro)
    return pol, 1000.0 * gen / n, 1000.0 * pro / n, 1000.0 * intr / n


def _spatial_envelope_phase(split: DialogueNarrationSplit, *, bins: int = 32) -> tuple[float, float]:
    """Measure fundamental-mode phase lag (deg) & cosine coherence between dialogue and
    narration activity envelopes across narrative time (power-of-two pure-stdlib FFT)."""
    n_paras = len(split.paragraphs)
    if n_paras < 4 or split.dialogue_words == 0 or split.narration_words == 0:
        return 0.0, 0.0
    fft_n = 1
    while fft_n < max(8, bins):
        fft_n <<= 1
    d_env = [0.0] * fft_n
    n_env = [0.0] * fft_n
    utt_by_para: Counter[int] = Counter()
    for p_idx, utt in split.utterances:
        utt_by_para[p_idx] += len(_WORD_RX.findall(utt))

    for p_idx, p in enumerate(split.paragraphs):
        b = min(fft_n - 1, int(p_idx * fft_n / n_paras))
        dw = utt_by_para[p_idx]
        tw = len(_WORD_RX.findall(p))
        d_env[b] += float(dw)
        n_env[b] += float(max(0, tw - dw))

    d_norm = math.sqrt(sum(v * v for v in d_env))
    n_norm = math.sqrt(sum(v * v for v in n_env))
    if d_norm <= 1e-12 or n_norm <= 1e-12:
        return 0.0, 0.0
    coherence = sum(a * b for a, b in zip(d_env, n_env)) / (d_norm * n_norm)

    d_mean = sum(d_env) / fft_n
    n_mean = sum(n_env) / fft_n
    fd = _fft_radix2([complex(v - d_mean, 0.0) for v in d_env])
    fn = _fft_radix2([complex(v - n_mean, 0.0) for v in n_env])
    if abs(fd[1]) <= 1e-12 or abs(fn[1]) <= 1e-12:
        return 0.0, coherence
    cross = fn[1] * fd[1].conjugate()
    phase_deg = -math.degrees(math.atan2(cross.imag, cross.real))
    return phase_deg, coherence


def analyze_subtext_phase_delta(
    text: str,
    *,
    bins: int = 32,
    top_k: int = 12,
) -> SubtextPhaseDelta:
    """Compare Spoken Dialogue (surface mask) against Narration/Interiority (unspoken reality)."""
    split = split_dialogue_narration(text)
    dw = _extract_lower_words(split.dialogue_text)
    nw = _extract_lower_words(split.narration_text)

    if split.dialogue_word_share < 0.02:
        mode = "monologue_only"
    elif split.dialogue_word_share > 0.98:
        mode = "dialogue_only"
    else:
        mode = "dual_track"

    pol_d, gen_d, pro_d, int_d = _polarity_metrics(dw)
    pol_n, gen_n, pro_n, int_n = _polarity_metrics(nw)
    pol_shift = pol_d - pol_n

    # Content-word counters (exclude grammar glue so real thematic mask/subtext pops)
    cd = Counter(_extract_content_words(dw))
    cn = Counter(_extract_content_words(nw))
    js_bits = _js_divergence_bits(cd, cn) if mode == "dual_track" else 0.0

    td = sum(cd.values())
    tn = sum(cn.values())
    if td > 0 and tn > 0:
        shared_mass = sum(cd[w] for w in cd if w in cn)
        overlap_pct = 100.0 * shared_mass / td
        transmitted = tuple(
            sorted((w for w in cd if w in cn), key=lambda w: -(cd[w] / td + cn[w] / tn))[:top_k]
        )
        # Attenuated = spoken-only (or dramatically over-represented in speech, >= 4x rate)
        attenuated = tuple(
            sorted(
                (w for w in cd if (cn[w] == 0 and cd[w] >= 2) or (cd[w] / td) >= 4.0 * ((cn[w] + 0.5) / tn)),
                key=lambda w: (-(cd[w] / td) / max(1e-6, (cn[w] + 0.5) / tn), -cd[w], w),
            )[:top_k]
        )
        # Injected = unspoken-only (present in narration/thought, absent or >= 4x sparser in speech)
        injected = tuple(
            sorted(
                (w for w in cn if (cd[w] == 0 and cn[w] >= 3) or (cn[w] / tn) >= 4.0 * ((cd[w] + 0.5) / td)),
                key=lambda w: (-(cn[w] / tn) / max(1e-6, (cd[w] + 0.5) / td), -cn[w], w),
            )[:top_k]
        )
    else:
        overlap_pct = 0.0
        transmitted = ()
        attenuated = ()
        injected = ()

    phase_deg, coh = _spatial_envelope_phase(split, bins=bins)

    if mode == "dual_track":
        # Subtext tension rises with polarity divergence (|pol_d - pol_n|), JS divergence,
        # and interiority concentration in unspoken narration.
        pol_term = min(1.0, abs(pol_shift) / 1.2)
        js_term = min(1.0, js_bits / 0.85)
        intr_ratio = (int_n + 1.0) / (int_d + 1.0)
        intr_term = min(1.0, max(0.0, math.log2(max(1.0, intr_ratio)) / 2.5))
        tension = 0.45 * pol_term + 0.35 * js_term + 0.20 * intr_term
    else:
        tension = 0.0

    return SubtextPhaseDelta(
        mode=mode,
        dialogue_words=len(dw),
        narration_words=len(nw),
        dialogue_share=split.dialogue_word_share,
        js_divergence_bits=js_bits,
        shared_content_overlap_pct=overlap_pct,
        polarity_dialogue=pol_d,
        polarity_narration=pol_n,
        polarity_shift=pol_shift,
        generative_per_1k_dialogue=gen_d,
        generative_per_1k_narration=gen_n,
        prohibitive_per_1k_dialogue=pro_d,
        prohibitive_per_1k_narration=pro_n,
        interiority_per_1k_dialogue=int_d,
        interiority_per_1k_narration=int_n,
        envelope_phase_delay_deg=phase_deg,
        envelope_coherence=coh,
        subtext_tension=tension,
        transmitted_concepts=transmitted,
        attenuated_spoken_only=attenuated,
        injected_unspoken_only=injected,
    )


# ---------------------------------------------------------------------------
# 5. Pure-Stdlib 20-Bin Fourier Phase-Locked Narrative Chords
# ---------------------------------------------------------------------------


def _sparse_low_dft_chords(
    words: Sequence[str],
    *,
    k_bins: int = 20,
    min_count: int = 4,
    min_low_ratio: float = 2.0,
    min_cosine: float = 0.68,
) -> tuple[int, tuple[NarrativeChord, ...]]:
    """Compute exact permutation-normalized sparse circular DFT at bins `m = 1..k_bins`."""
    n = len(words)
    if n < 64:
        return 0, ()

    positions: dict[str, list[int]] = {}
    for idx, w in enumerate(words):
        if len(w) >= 3 and w not in _FUNCTION_WORDS:
            positions.setdefault(w, []).append(idx)

    k_eff = max(3, min(k_bins, n // 120))
    two_pi_over_n = 2.0 * math.pi / n
    localized: list[dict[str, Any]] = []

    candidates = 0
    for tok, pos_list in positions.items():
        k = len(pos_list)
        if k < min_count or k > n // 3:
            continue
        candidates += 1
        # Exact permutation null power at any nonzero frequency m >= 1: k(N - k)/(N - 1)
        exp_perm = (k * (n - k)) / max(1, n - 1)
        if exp_perm <= 1e-12:
            continue
        re_vec: list[float] = []
        im_vec: list[float] = []
        power_sum = 0.0
        for m in range(1, k_eff + 1):
            ang_step = two_pi_over_n * m
            sr = 0.0
            si = 0.0
            for t in pos_list:
                a = ang_step * t
                sr += math.cos(a)
                si -= math.sin(a)
            re_vec.append(sr)
            im_vec.append(si)
            power_sum += sr * sr + si * si

        low_ratio = (power_sum / k_eff) / exp_perm
        if low_ratio < min_low_ratio:
            continue

        norm = math.sqrt(power_sum) or 1.0
        # Interleave real and imaginary components for phase-sensitive real cosine similarity
        vec = [c / norm for pair in zip(re_vec, im_vec) for c in pair]
        median_pos = pos_list[k // 2]
        localized.append(
            {
                "token": tok,
                "count": k,
                "low_ratio": low_ratio,
                "median_pos": median_pos,
                "pos_pct": 100.0 * median_pos / n,
                "vec": vec,
            }
        )

    localized.sort(key=lambda d: (-d["low_ratio"], d["token"]))

    # Greedy phase-locked clustering (deterministic order)
    used: set[int] = set()
    chords: list[NarrativeChord] = []
    for i, seed in enumerate(localized):
        if i in used:
            continue
        cluster = [seed]
        used.add(i)
        sv = seed["vec"]
        for j in range(i + 1, len(localized)):
            if j in used:
                continue
            cand = localized[j]
            cos = sum(a * b for a, b in zip(sv, cand["vec"]))
            if cos >= min_cosine:
                cluster.append(cand)
                used.add(j)
        if len(cluster) >= 2:
            cluster.sort(key=lambda d: (-d["low_ratio"], d["token"]))
            pos_pct = sum(d["pos_pct"] for d in cluster) / len(cluster)
            mean_lr = sum(d["low_ratio"] for d in cluster) / len(cluster)
            chords.append(
                NarrativeChord(
                    position_pct=pos_pct,
                    mean_low_ratio=mean_lr,
                    members=tuple(
                        {
                            "token": d["token"],
                            "count": d["count"],
                            "low_ratio": round(d["low_ratio"], 2),
                            "position_pct": round(d["pos_pct"], 1),
                        }
                        for d in cluster[:10]
                    ),
                )
            )

    chords.sort(key=lambda c: c.position_pct)
    return candidates, tuple(chords)


def extract_narrative_chords(
    text: str,
    *,
    k_bins: int = 20,
    min_count: int = 4,
    min_low_ratio: float = 2.0,
    min_cosine: float = 0.68,
    null_seed: int | None = 42,
) -> NarrativeChordReport:
    """Recover chronological phase-locked scene/motif clusters via pure-stdlib 20-bin DFT."""
    words = _extract_lower_words(text)
    candidates, chords = _sparse_low_dft_chords(
        words,
        k_bins=k_bins,
        min_count=min_count,
        min_low_ratio=min_low_ratio,
        min_cosine=min_cosine,
    )
    null_count = 0
    if null_seed is not None and len(words) >= 64:
        rng = random.Random(null_seed)
        shuf = list(words)
        rng.shuffle(shuf)
        _, null_chords = _sparse_low_dft_chords(
            shuf,
            k_bins=k_bins,
            min_count=min_count,
            min_low_ratio=min_low_ratio,
            min_cosine=min_cosine,
        )
        null_count = len(null_chords)

    return NarrativeChordReport(
        k_bins=k_bins,
        total_tokens=len(words),
        candidate_tokens=candidates,
        chords=chords,
        null_chords_count=null_count,
    )


# ---------------------------------------------------------------------------
# 6. Pure-Stdlib 4-Band Narrative Wiener-Khinchin Macro Coherence
# ---------------------------------------------------------------------------


def _classify_prose_band(tok: str) -> str:
    low = tok.lower()
    if not low[0].isalnum():
        return "punctuation"
    if low in _PRONOUN_VOICE_WORDS:
        return "pronoun_voice"
    if low in _FUNCTION_WORDS:
        return "function"
    return "content_violet"


def _macro_band_coherence(
    tokens: Sequence[str],
    *,
    max_freq_bin: int = 24,
) -> dict[str, dict[str, float | int]]:
    """Compute exact permutation-normalized macro-wavelength coherence (`m = 1..max_freq_bin`)
    weighted by squared unigram self-information `I(v)^2` in pure Python stdlib."""
    n = len(tokens)
    bands = ("punctuation", "function", "pronoun_voice", "content_violet")
    if n < 32:
        return {b: {"tokens": 0, "unique": 0, "macro_coherence": 1.0} for b in bands}

    positions: dict[str, list[int]] = {}
    band_counts: Counter[str] = Counter()
    for idx, t in enumerate(tokens):
        low = t.lower()
        positions.setdefault(low, []).append(idx)
        band_counts[_classify_prose_band(low)] += 1

    m_max = max(3, min(max_freq_bin, n // 120))
    two_pi_over_n = 2.0 * math.pi / n

    num: dict[str, float] = {b: 0.0 for b in bands}
    den: dict[str, float] = {b: 0.0 for b in bands}
    uniq: Counter[str] = Counter()

    for tok, pos_list in positions.items():
        b = _classify_prose_band(tok)
        uniq[b] += 1
        k = len(pos_list)
        if k < 2 or k >= n:
            continue
        exp_perm = (k * (n - k)) / max(1, n - 1)
        info = -math.log2(k / n)
        w = info * info
        p_sum = 0.0
        for m in range(1, m_max + 1):
            step = two_pi_over_n * m
            sr = 0.0
            si = 0.0
            for t in pos_list:
                a = step * t
                sr += math.cos(a)
                si -= math.sin(a)
            p_sum += sr * sr + si * si
        num[b] += w * (p_sum / m_max)
        den[b] += w * exp_perm

    out: dict[str, dict[str, float | int]] = {}
    for b in bands:
        coh = (num[b] / den[b]) if den[b] > 1e-12 else 1.0
        out[b] = {
            "tokens": band_counts[b],
            "unique": uniq[b],
            "macro_coherence": round(coh, 3),
        }
    return out


def compute_narrative_band_spectrum(
    text: str,
    *,
    null_seed: int | None = 42,
) -> NarrativeBandSpectrum:
    """Measure permutation-normalized macro coherence across 4 prose-native optical bands."""
    toks = _NARRATIVE_TOK_RX.findall(_normalize_quotes(text))
    real = _macro_band_coherence(toks)
    if null_seed is not None and len(toks) >= 32:
        rng = random.Random(null_seed)
        shuf = list(toks)
        rng.shuffle(shuf)
        null = _macro_band_coherence(shuf)
    else:
        null = {b: {"tokens": v["tokens"], "unique": v["unique"], "macro_coherence": 1.0} for b, v in real.items()}

    v_coh = float(real["content_violet"]["macro_coherence"])
    p_coh = float(real["punctuation"]["macro_coherence"])
    if v_coh < 1.10 and p_coh < 1.25:
        label = "White Gas / Uniform"
    elif v_coh >= 1.80:
        label = "Clustered Conceptual Cloud"
    elif p_coh >= 2.20:
        label = "Structured Rhythm Fluid"
    else:
        label = "Diffuse Semantic Fluid"

    return NarrativeBandSpectrum(
        total_tokens=len(toks),
        unique_tokens=len(set(t.lower() for t in toks)),
        bands=real,
        null_bands=null,
        phase_label=label,
    )


# ---------------------------------------------------------------------------
# 7. Chronological Narrative Arc
# ---------------------------------------------------------------------------


def analyze_narrative_arc(
    text: str,
    *,
    segments: int = 8,
) -> tuple[NarrativeArcSlice, ...]:
    """Track dialogue share, polarity, interiority, punctuation, and lexical novelty over time."""
    paras = split_paragraphs(text)
    if not paras:
        return ()

    n_seg = max(1, min(segments, len(paras)))
    total_words_all = sum(len(_WORD_RX.findall(p)) for p in paras) or 1

    # Partition paragraphs into `n_seg` balanced word-budget slices
    target_per_seg = total_words_all / n_seg
    slices_paras: list[list[str]] = []
    cur: list[str] = []
    cur_w = 0
    for idx, p in enumerate(paras):
        cur.append(p)
        cur_w += len(_WORD_RX.findall(p))
        remaining_paras = len(paras) - idx - 1
        remaining_segs = n_seg - len(slices_paras) - 1
        if remaining_segs > 0 and (cur_w >= target_per_seg or remaining_paras == remaining_segs):
            slices_paras.append(cur)
            cur = []
            cur_w = 0
    if cur:
        slices_paras.append(cur)

    # Whole-story content-word rate for distinctive-term lift
    all_content = Counter(_extract_content_words(_extract_lower_words(text)))
    all_content_total = sum(all_content.values()) or 1

    seen_content: set[str] = set()
    cum_words = 0
    out: list[NarrativeArcSlice] = []
    for s_idx, sp in enumerate(slices_paras, 1):
        stxt = "\n\n".join(sp)
        sp_split = split_dialogue_narration(stxt)
        sw = _extract_lower_words(stxt)
        n_w = max(1, len(sw))
        pol, _, _, intr_1k = _polarity_metrics(sw)
        excl_1k = 1000.0 * stxt.count("!") / n_w
        dash_1k = 1000.0 * (stxt.count("--") + stxt.count("\u2014")) / n_w

        sc = Counter(_extract_content_words(sw))
        sc_tot = sum(sc.values()) or 1
        uniq_sc = set(sc)
        new_terms = uniq_sc - seen_content
        novelty_pct = 100.0 * len(new_terms) / max(1, len(uniq_sc))
        seen_content.update(uniq_sc)

        # Distinctive terms: words occurring >= 2 times in this slice with highest lift over story rate
        scored = []
        for w, cnt in sc.items():
            if cnt < 2:
                continue
            rate_slice = cnt / sc_tot
            rate_story = all_content[w] / all_content_total
            lift = rate_slice / max(1e-6, rate_story)
            scored.append((lift * math.log1p(cnt), cnt, w))
        scored.sort(key=lambda t: (-t[0], -t[1], t[2]))
        distinctive = tuple(w for _, _, w in scored[:5])

        pct_start = 100.0 * cum_words / total_words_all
        cum_words += len(sw)
        pct_end = min(100.0, 100.0 * cum_words / total_words_all)

        out.append(
            NarrativeArcSlice(
                index=s_idx,
                pct_start=pct_start,
                pct_end=pct_end,
                paragraphs=len(sp),
                words=len(sw),
                dialogue_pct=100.0 * sp_split.dialogue_word_share,
                polarity=pol,
                interiority_per_1k=intr_1k,
                exclamations_per_1k=excl_1k,
                dashes_per_1k=dash_1k,
                lexical_novelty_pct=novelty_pct,
                distinctive_terms=distinctive,
            )
        )
    return tuple(out)


# ---------------------------------------------------------------------------
# 8. Lossless Scene/Act Skeleton Extractor for Headingless Prose
# ---------------------------------------------------------------------------


def extract_narrative_skeleton(
    source: str,
    path: str = "<narrative>",
    *,
    max_sections: int = 8,
) -> tuple[SkeletonEvent, ...]:
    """Segment prose into disjoint, 100%-losslessly-hydratable `SkeletonEvent` spans.

    Uses explicit scene/chapter breaks (`CHAPTER`, `I.`, `***`, `---`, `# Heading`) when
    present; otherwise segments headingless prose at paragraph boundaries where adjacent
    vocabulary cosine drops lowest (spectral change-point boundaries).
    """
    lines = split_source_lines(source)
    if not lines:
        return ()

    # Locate explicit scene breaks first
    break_lines: list[int] = []
    for idx, ln in enumerate(lines, 1):
        if _EXPLICIT_SCENE_BREAK_RX.match(ln):
            break_lines.append(idx)

    starts: list[tuple[int, str]] = []
    if len(break_lines) >= 2:
        if break_lines[0] > 1 and any(ln.strip() for ln in lines[: break_lines[0] - 1]):
            starts.append((1, "Opening"))
        for bl in break_lines:
            hdr = lines[bl - 1].strip()
            starts.append((bl, hdr))
    else:
        # Collect physical paragraph line ranges `(start_1based, end_1based)`
        para_ranges: list[tuple[int, int]] = []
        p_start: int | None = None
        for idx, ln in enumerate(lines, 1):
            if ln.strip():
                if p_start is None:
                    p_start = idx
            else:
                if p_start is not None:
                    para_ranges.append((p_start, idx - 1))
                    p_start = None
        if p_start is not None:
            para_ranges.append((p_start, len(lines)))

        if len(para_ranges) <= 1 or estimate_tokens(source) <= 450:
            starts = [(1, "Narrative")]
        else:
            # Choose up to `max_sections` balanced change-points by lowest local lexical overlap
            n_target = max(2, min(max_sections, max(2, estimate_tokens(source) // 900)))
            n_p = len(para_ranges)
            if n_p <= n_target:
                starts = [(s, f"Beat {i + 1}") for i, (s, _) in enumerate(para_ranges)]
            else:
                # Score boundary `i` (between para i-1 and para i) by 2-para window cosine dissimilarity
                p_sets = [
                    set(_extract_content_words(_extract_lower_words("\n".join(lines[s - 1 : e]))))
                    for s, e in para_ranges
                ]
                scores: list[tuple[float, int]] = []
                min_gap = max(2, n_p // (n_target * 2))
                for b in range(min_gap, n_p - min_gap + 1):
                    left = set().union(*p_sets[max(0, b - 3) : b])
                    right = set().union(*p_sets[b : min(n_p, b + 3)])
                    denom = math.sqrt(max(1, len(left)) * max(1, len(right)))
                    sim = len(left & right) / denom
                    scores.append((1.0 - sim, b))
                scores.sort(key=lambda t: (-t[0], t[1]))
                chosen: list[int] = [0]
                for _, b in scores:
                    if len(chosen) >= n_target:
                        break
                    if all(abs(b - c) >= min_gap for c in chosen):
                        chosen.append(b)
                chosen.sort()
                starts = [(para_ranges[c][0], f"Beat {i + 1}") for i, c in enumerate(chosen)]

    events: list[SkeletonEvent] = []
    for idx, (st, label) in enumerate(starts):
        en = starts[idx + 1][0] - 1 if idx + 1 < len(starts) else len(lines)
        if en < st:
            continue
        span_lines = lines[st - 1 : en]
        body_text = "\n".join(span_lines)
        raw_toks = estimate_tokens(body_text)
        # Compact opening contour + top distinctive words for the stub signature
        first_prose = next((ln.strip() for ln in span_lines if ln.strip() and not _EXPLICIT_SCENE_BREAK_RX.match(ln)), label)
        if len(first_prose) > 100:
            first_prose = first_prose[:97].rstrip() + "..."
        sig = f"{label}: {first_prose}" if label not in first_prose else first_prose
        eid = f"{path}#scene-{idx + 1}"
        events.append(_make_event(path, eid, "scene", st, en, sig, lines, "DOMAIN"))
    return tuple(events)


# ---------------------------------------------------------------------------
# 9. Unified Entry Point, Cross-Work Comparison & Formatting
# ---------------------------------------------------------------------------


def analyze_narrative(
    text: str,
    *,
    title: str = "",
    path: str = "<text>",
    segments: int = 8,
    hub_vocab: int = 64,
    include_null: bool = True,
) -> NarrativeReport:
    """Run the full pure-stdlib Prism Narrative spectroscopy suite on a prose text."""
    null_seed = 42 if include_null else None
    split = split_dialogue_narration(text)
    para_fft = analyze_paragraph_fft(text, null_seed=null_seed)
    hubs = analyze_structural_hubs(text, window=2, max_vocab=hub_vocab)
    subtext = analyze_subtext_phase_delta(text)
    chords = extract_narrative_chords(text, null_seed=null_seed)
    band_spec = compute_narrative_band_spectrum(text, null_seed=null_seed)
    arc = analyze_narrative_arc(text, segments=segments)
    evs = extract_narrative_skeleton(text, path=path)

    raw_toks = estimate_tokens(text)
    stub_toks = sum(e.stub_tokens for e in evs) or raw_toks
    ratio = raw_toks / max(1, stub_toks)

    resolved_title = title or (path if path != "<text>" else "Untitled Narrative")
    return NarrativeReport(
        title=resolved_title,
        path=path,
        raw_tokens=raw_toks,
        total_words=split.total_words,
        paragraph_count=len(split.paragraphs),
        split=split,
        paragraph_fft=para_fft,
        structural_hubs=hubs,
        subtext_delta=subtext,
        chords=chords,
        band_spectrum=band_spec,
        arc=arc,
        skeleton_events_count=len(evs),
        skeleton_compression_ratio=ratio,
    )


def compare_narratives(reports: Sequence[NarrativeReport]) -> list[dict[str, Any]]:
    """Build a compact cross-work comparison table across multiple `NarrativeReport` objects."""
    rows: list[dict[str, Any]] = []
    for r in reports:
        hub_names = [h["token"] for h in r.structural_hubs.content_hubs[:3]]
        rows.append(
            {
                "title": r.title,
                "words": r.total_words,
                "paragraphs": r.paragraph_count,
                "dialogue_pct": round(100.0 * r.split.dialogue_word_share, 1),
                "mode": r.subtext_delta.mode,
                "polarity_dialogue": round(r.subtext_delta.polarity_dialogue, 2),
                "polarity_narration": round(r.subtext_delta.polarity_narration, 2),
                "polarity_shift": round(r.subtext_delta.polarity_shift, 2),
                "js_bits": round(r.subtext_delta.js_divergence_bits, 3),
                "subtext_tension": round(r.subtext_delta.subtext_tension, 3),
                "content_hubs": hub_names,
                "fiedler_lambda": round(r.structural_hubs.fiedler_lambda, 3),
                "fft_low_excess": round(r.paragraph_fft.low_hz_excess, 2),
                "fft_eff_bins": round(r.paragraph_fft.effective_bins, 2),
                "chords": len(r.chords.chords),
                "null_chords": r.chords.null_chords_count,
                "violet_macro": r.band_spectrum.bands["content_violet"]["macro_coherence"],
                "phase": r.band_spectrum.phase_label,
            }
        )
    return rows


def format_narrative_report(report: NarrativeReport) -> str:
    """Render a crisp, scannable plain-text report for terminal output."""
    lines: list[str] = []
    lines.append(
        f"PRISM NARRATIVE · {report.title} "
        f"({report.total_words:,} words · {report.paragraph_count} paras · "
        f"{report.raw_tokens:,} est tok · zero deps)"
    )
    lines.append("=" * 78)

    # 1. Structure & Paragraph Rhythm FFT
    pf = report.paragraph_fft
    lines.append("1. PARAGRAPH RHYTHM FFT & SCENE SKELETON (Blank-Line Collapsed)")
    lines.append(
        f"   Paragraphs        : {report.paragraph_count} "
        f"(mean {pf.mean_para_words:.1f} w/para, CV={pf.para_words_cv:.2f})"
    )
    lines.append(
        f"   1D FFT (12-bin)   : centroid={pf.spectrum.spectral_centroid_hz:.4f} cyc/para | "
        f"low={pf.spectrum.low_hz_share:.3f} vs null={pf.null_low_hz_share:.3f} "
        f"({pf.low_hz_excess:.2f}x) | eff_bins={pf.effective_bins:.2f}/12"
    )
    lines.append(
        f"   Dominant wave     : peak={pf.spectrum.peak_hz:.4f} cyc/para "
        f"(period={pf.dominant_period_paras:.1f} paras) | "
        f"scene skeleton={report.skeleton_events_count} beats ({report.skeleton_compression_ratio:.1f}x stub)"
    )

    # 2. Blind Graph Laplacian Structural Hubs
    hb = report.structural_hubs
    lines.append("\n2. BLIND GRAPH LAPLACIAN STRUCTURAL HUBS (Zero Dictionary)")
    lines.append(
        f"   Fiedler lambda_1  : {hb.fiedler_lambda:.4f} "
        f"(structural={hb.blind_bnd_pct:.1f}% / payload={hb.blind_ent_pct:.1f}%)"
    )
    if hb.content_hubs:
        hub_str = ", ".join(
            f"{h['token']} (deg={h['deg']}, |psi1|={abs(float(h['fiedler'])):.3f})"
            for h in hb.content_hubs[:5]
        )
        lines.append(f"   Content hubs      : {hub_str}")
    else:
        lines.append("   Content hubs      : (none fused into top structural grammar hubs)")
    pay_str = ", ".join(
        f"{p['token']} ({float(p['fiedler']):+.2f})" for p in hb.payload_tokens[:6]
    )
    lines.append(f"   Payload lobes     : {pay_str}")

    # 3. Subtext Phase Delta
    sd = report.subtext_delta
    lines.append("\n3. QUOTED-VS-UNQUOTED SUBTEXT PHASE DELTA (Spoken Mask vs. Narration)")
    lines.append(
        f"   Track balance     : {sd.mode} | dialogue={100*sd.dialogue_share:.1f}% "
        f"({sd.dialogue_words:,} w) vs narration={100*(1-sd.dialogue_share):.1f}% ({sd.narration_words:,} w)"
    )
    if sd.mode == "dual_track":
        lines.append(
            f"   Polarity shift    : dialogue={sd.polarity_dialogue:+.2f} -> "
            f"narration={sd.polarity_narration:+.2f} (delta={sd.polarity_shift:+.2f}) | "
            f"JS={sd.js_divergence_bits:.3f} bits | tension={sd.subtext_tension:.3f}"
        )
        lines.append(
            f"   Register / 1k w   : gen={sd.generative_per_1k_dialogue:.1f} vs {sd.generative_per_1k_narration:.1f} | "
            f"pro={sd.prohibitive_per_1k_dialogue:.1f} vs {sd.prohibitive_per_1k_narration:.1f} | "
            f"interior={sd.interiority_per_1k_dialogue:.1f} vs {sd.interiority_per_1k_narration:.1f}"
        )
        lines.append(
            f"   Envelope phase    : delay={sd.envelope_phase_delay_deg:+.1f} deg | "
            f"coherence={sd.envelope_coherence:.3f}"
        )
        lines.append(f"   Spoken-only mask  : {', '.join(sd.attenuated_spoken_only[:10]) or '(none)'}")
        lines.append(f"   Unspoken reality  : {', '.join(sd.injected_unspoken_only[:10]) or '(none)'}")
    else:
        lines.append(
            f"   Single-track voice: polarity={sd.polarity_narration:+.2f} | "
            f"prohibitive={sd.prohibitive_per_1k_narration:.1f}/1k | "
            f"interiority={sd.interiority_per_1k_narration:.1f}/1k"
        )

    # 4. Wiener-Khinchin & 20-Bin Phase Chords
    bs = report.band_spectrum
    ch = report.chords
    lines.append(f"\n4. PROSE SPECTROSCOPY & 20-BIN PHASE CHORDS ({bs.phase_label})")
    b_parts = [
        f"{k}={v['macro_coherence']:.2f}x(null {bs.null_bands[k]['macro_coherence']:.2f}x)"
        for k, v in bs.bands.items()
    ]
    lines.append("   Macro coherence   : " + " | ".join(b_parts))
    lines.append(
        f"   Phase chords      : {len(ch.chords)} real vs {ch.null_chords_count} shuffled null "
        f"(candidates={ch.candidate_tokens})"
    )
    for idx, c in enumerate(ch.chords[:8], 1):
        mems = ", ".join(m["token"] for m in c.members[:6])
        lines.append(
            f"     #{idx:2d} @ {c.position_pct:5.1f}% (low={c.mean_low_ratio:4.2f}x): {mems}"
        )

    # 5. Narrative Arc
    if report.arc:
        lines.append("\n5. CHRONOLOGICAL NARRATIVE ARC")
        for s in report.arc:
            terms = ", ".join(s.distinctive_terms[:4]) or "—"
            lines.append(
                f"   [{s.pct_start:4.0f}-{s.pct_end:3.0f}%] dial={s.dialogue_pct:4.1f}% "
                f"pol={s.polarity:+.2f} intr={s.interiority_per_1k:4.1f} "
                f"nov={s.lexical_novelty_pct:4.1f}% | {terms}"
            )
    return "\n".join(lines)


def format_narrative_comparison(reports: Sequence[NarrativeReport]) -> str:
    """Render a compact multi-work comparison table."""
    rows = compare_narratives(reports)
    header = (
        f"{'Title':28s} | {'Words':6s} | {'Dial%':5s} | {'Pol D->N':12s} | "
        f"{'JS':5s} | {'Tens':5s} | {'LowX':5s} | {'Chd':5s} | {'Content Hubs'}"
    )
    lines = ["PRISM NARRATIVE CORPUS COMPARISON", "=" * len(header), header, "-" * len(header)]
    for r in rows:
        pol_s = (
            f"{r['polarity_dialogue']:+.2f}->{r['polarity_narration']:+.2f}"
            if r["mode"] == "dual_track"
            else f"mono {r['polarity_narration']:+.2f}"
        )
        chd_s = f"{r['chords']}/{r['null_chords']}"
        hubs_s = ", ".join(r["content_hubs"]) or "—"
        lines.append(
            f"{str(r['title'])[:28]:28s} | {r['words']:6d} | {r['dialogue_pct']:5.1f} | "
            f"{pol_s:12s} | {r['js_bits']:5.3f} | {r['subtext_tension']:5.3f} | "
            f"{r['fft_low_excess']:4.2f}x | {chd_s:5s} | {hubs_s}"
        )
    return "\n".join(lines)
