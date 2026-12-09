"""Prism-12 — A Token-Fundamental Spectral Language Built on 12 Graph-Derived Concepts.

Separates every utterance cleanly into TWO orthogonal halves so meaning never silently
stretches to fit a foreign surface structure:

  1. Base Chord (12-Concept Spectral Coordinates):
     Built from the 12 fundamental graph poles (ENT, SET, BND | GEN, TRN, END |
     LNK, SEP, ORD | MAG, TRU, ERR). Invariant across human languages (EN/ES/DE)
     and across synonym additions/removals!
  2. Explicit Phase / Structure Modifiers:
     - `@axis`   (`@tok` | `@time` | `@graph` | `@event`): independent variable!
     - `~scale`  (`~1` micro | `~2` meso | `~3` macro): children's novel <-> 8-book series!
     - `polarity` (`+gen` generative | `=spec` exact | `-bnd` prohibitive)
     - `Δ`       (stretch angle in degrees when projecting between two structures)

Wire format example:
    P12[@tok ~2 +gen | TRN:.52 SEP:.48 TRU:.41 MAG:.29 | Δ=0.0°]
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

from prism.graph_basis import (
    BASE_INDEX,
    BASE_KEYS,
    LexicalGraph,
    build_language_graph,
)

__all__ = [
    "PrismExpression",
    "StretchDelta",
    "PrismLanguage",
]

_WORD_RX = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,}")

# Lightweight morphological root aliases mapping inflected forms -> base dictionary words
_MORPH_MAP: dict[str, str] = {
    "tokens": "token", "words": "word", "nodes": "node", "parts": "part", "tools": "tool",
    "groups": "group", "networks": "network", "streams": "stream", "languages": "language",
    "edges": "edge", "walls": "wall", "limits": "limit", "frames": "frame", "rules": "rule",
    "shapes": "shape", "guards": "guard", "guardrails": "guard", "boundaries": "edge",
    "boundary": "edge", "building": "build", "built": "build", "starting": "start",
    "growing": "grow", "emitting": "emit", "writing": "write", "written": "write",
    "shifting": "shift", "flowing": "flow", "translating": "translate", "translated": "translate",
    "mistranslating": "stretch", "stretching": "stretch", "mapping": "map", "mappings": "map",
    "mapped": "map", "bending": "bend", "compressing": "compress", "compression": "compress",
    "stopping": "stop", "cutting": "cut", "dropping": "drop", "closing": "close",
    "blocking": "block", "holding": "hold", "links": "link", "linked": "link",
    "causes": "cause", "matching": "match", "bridges": "bridge", "bridging": "bridge",
    "echoes": "echo", "joining": "join", "splitting": "split", "separate": "split",
    "separating": "split", "filtered": "filter", "filtering": "filter", "colors": "color",
    "waves": "wave", "rhythms": "rhythm", "phases": "phase", "phasing": "phase",
    "steps": "step", "scales": "scale", "cycles": "cycle", "binned": "scale", "binning": "scale",
    "resolution": "scale", "timeline": "time", "weights": "weight", "counts": "count",
    "costs": "cost", "signals": "signal", "proofs": "proof", "known": "know",
    "fidelity": "truth", "determinism": "exact", "errors": "wrong", "gaps": "gap",
    "guessing": "guess", "modify": "shift", "modifiers": "shift", "modifies": "shift",
    "structure": "frame", "structures": "frame", "semantic": "word", "semantically": "word",
    "meaning": "truth", "meanings": "truth", "pattern": "rhythm", "patterns": "rhythm",
    "spectrogram": "prism", "spectrograms": "prism", "spectrum": "prism", "fft": "wave",
    "palabras": "palabra", "fichas": "ficha", "nodos": "nodo", "corrientes": "corriente",
    "idiomas": "idioma", "reglas": "regla", "ondas": "onda", "colores": "matiz",
    "worte": "wort", "woerter": "wort", "wellen": "welle", "farben": "farbe", "regeln": "regel",
}

_AXIS_HINTS: tuple[tuple[str, frozenset[str]], ...] = (
    ("@graph", frozenset({"graph", "node", "nodes", "thesaurus", "neighbor", "neighbors", "edge", "edges", "dictionary", "network", "red", "netzwerk", "nodo", "knoten"})),
    ("@time",  frozenset({"timeline", "time", "clock", "minute", "minutes", "daily", "weekly", "monthly", "history", "tiempo", "zeit"})),
    ("@tok",   frozenset({"token", "tokens", "stream", "streams", "spectrogram", "prism", "fft", "compress", "ficha", "zeichen", "sprache", "idioma"})),
)

_PROHIB_HINTS = frozenset({"never", "not", "no", "stop", "block", "refuse", "guard", "wall", "close", "detener", "bloquear", "stoppen", "sperren"})
_GEN_HINTS = frozenset({"build", "create", "start", "grow", "write", "emit", "open", "explore", "study", "construir", "comenzar", "bauen", "beginnen"})


@dataclass(frozen=True)
class PrismExpression:
    """A compact, language-invariant Prism-12 spectral expression."""
    vector: tuple[float, ...]          # 12 unit-normalized weights matching BASE_KEYS
    axis: str                          # @tok | @time | @graph | @event
    scale: int                         # 1 (micro) | 2 (meso) | 3 (macro)
    mode: str                          # +gen | =spec | -bnd
    matched_words: tuple[str, ...]
    source_lang: str

    def format(self, top_k: int = 5) -> str:
        """Render the compact Prism-12 wire notation."""
        pairs = sorted(
            ((BASE_KEYS[i], self.vector[i]) for i in range(12) if self.vector[i] >= 0.14),
            key=lambda kv: -kv[1],
        )[:top_k]
        chord = " ".join(f"{k}:{v:.2f}" for k, v in pairs) or "ZERO"
        return f"P12[{self.axis} ~{self.scale} {self.mode} | {chord}]"


@dataclass(frozen=True)
class StretchDelta:
    """Quantifies how far meaning stretched when moving from Expression A -> Expression B."""
    base_angle_deg: float              # Rotation of the 12-concept semantic core (0 = identical!)
    axis_mismatch: bool
    mode_flip: bool
    scale_shift: int
    total_stretch_score: float         # 0.0 = zero stretch; 1.0 = total orthogonal distortion
    dominant_shifts: tuple[tuple[str, float], ...]


class PrismLanguage:
    """Multi-language encoder/decoder anchored to the 12-concept graph spectral baseline."""

    def __init__(self, graphs: Mapping[str, LexicalGraph] | None = None) -> None:
        if graphs is None:
            graphs = {
                "en": build_language_graph("en", cross_lang_jitter=0.0),
                "es": build_language_graph("es", cross_lang_jitter=0.18),
                "de": build_language_graph("de", cross_lang_jitter=0.18),
            }
        self.graphs = dict(graphs)
        self._word_index: dict[str, dict[str, int]] = {
            lang: g.word_to_index() for lang, g in self.graphs.items()
        }

    def _detect_lang(self, words: Sequence[str], hint: str | None = None) -> str:
        if hint and hint in self.graphs:
            return hint
        best_lang, best_hits = "en", -1
        for lang, wmap in self._word_index.items():
            hits = sum(1 for w in words if w in wmap or _MORPH_MAP.get(w, "") in wmap)
            if hits > best_hits:
                best_lang, best_hits = lang, hits
        return best_lang

    def encode(self, text: str, *, lang: str | None = None, scale: int = 2) -> PrismExpression:
        """Encode any natural-language utterance into its 12-concept Prism baseline + phase modifiers."""
        raw_words = [w.lower() for w in _WORD_RX.findall(text)]
        chosen_lang = self._detect_lang(raw_words, hint=lang)
        g = self.graphs[chosen_lang]
        wmap = self._word_index[chosen_lang]

        vec = np.zeros(12, dtype=np.float64)
        matched: list[str] = []
        for w in raw_words:
            canon = w if w in wmap else _MORPH_MAP.get(w, "")
            if canon in wmap:
                vec += g.base_coords[wmap[canon]]
                if canon not in matched:
                    matched.append(canon)
        norm = float(np.linalg.norm(vec))
        if norm > 1e-12:
            vec /= norm

        # Detect explicit structural modifiers (axis & polarity mode)
        wset = set(raw_words)
        axis = "@event"
        best_ax_hits = 0
        for ax, hints in _AXIS_HINTS:
            h = len(wset & hints)
            if h > best_ax_hits:
                best_ax_hits, axis = h, ax

        gen_hits = len(wset & _GEN_HINTS)
        pro_hits = len(wset & _PROHIB_HINTS)
        mode = "+gen" if gen_hits > pro_hits else ("-bnd" if pro_hits > gen_hits else "=spec")

        return PrismExpression(
            vector=tuple(round(float(x), 4) for x in vec),
            axis=axis,
            scale=scale,
            mode=mode,
            matched_words=tuple(matched),
            source_lang=chosen_lang,
        )

    def decode(self, expr: PrismExpression, *, target_lang: str = "en", top_k: int = 5) -> list[tuple[str, float]]:
        """Project a language-invariant Prism-12 expression into the nearest words of ANY target language."""
        g = self.graphs[target_lang]
        v = np.array(expr.vector, dtype=np.float64)
        if np.linalg.norm(v) < 1e-12:
            return []
        sims = g.base_coords @ v
        top_idx = np.argsort(sims)[::-1][:top_k]
        return [(g.words[int(i)], round(float(sims[int(i)]), 3)) for i in top_idx]

    def measure_stretch(self, a: PrismExpression, b: PrismExpression) -> StretchDelta:
        """Measure how much meaning stretched & phase-shifted between two expressions."""
        va = np.array(a.vector, dtype=np.float64)
        vb = np.array(b.vector, dtype=np.float64)
        cos_v = float(np.dot(va, vb) / ((np.linalg.norm(va) * np.linalg.norm(vb)) + 1e-12))
        cos_v = max(-1.0, min(1.0, cos_v))
        angle = round(math.degrees(math.acos(cos_v)), 1)

        axis_mismatch = a.axis != b.axis
        mode_flip = (a.mode == "+gen" and b.mode == "-bnd") or (a.mode == "-bnd" and b.mode == "+gen")
        scale_shift = abs(a.scale - b.scale)

        # Combined stretch score in [0, 1]
        score = min(1.0, (angle / 90.0) * 0.65 + (0.20 if axis_mismatch else 0.0) + (0.15 if mode_flip else 0.0))

        diffs = sorted(
            ((BASE_KEYS[i], round(float(vb[i] - va[i]), 2)) for i in range(12)),
            key=lambda kv: -abs(kv[1]),
        )[:4]
        return StretchDelta(
            base_angle_deg=angle,
            axis_mismatch=axis_mismatch,
            mode_flip=mode_flip,
            scale_shift=scale_shift,
            total_stretch_score=round(score, 3),
            dominant_shifts=tuple(diffs),
        )
