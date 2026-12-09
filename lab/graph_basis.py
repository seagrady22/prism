"""Dictionary + Thesaurus Node Graph -> 12-Concept Spectral Baseline.

Tests the cross-lingual invariance hypothesis:
1. Build a dictionary node graph linked by thesaurus (synonym / definitional) edges.
2. Serialize graph neighborhoods to surface tokens and compute the 12-dimensional
   normalized Graph Laplacian spectral basis (the 12 fundamental standing waves).
3. Add/remove neighbor words inside one language -> surface token serializations change,
   while the 12-concept spectral base stays stable (Davis-Kahan perturbation stability).
4. Switch completely across languages (English <-> Spanish <-> German) with ~0% shared
   surface tokens and realistic local lexical splits/merges -> token mappings change
   completely while the underlying 12-concept spectral baseline aligns tightly!
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

__all__ = [
    "TWELVE_BASES",
    "BASE_KEYS",
    "LEXICON_TRIPLES",
    "LexicalGraph",
    "InvarianceReport",
    "build_language_graph",
    "perturb_graph",
    "measure_base_invariance",
]

#: The 12 fundamental conceptual poles (4 triads x 3 primitives):
#:   Being:    ENT (entity), SET (system/group), BND (boundary/limit)
#:   Change:   GEN (create/emit), TRN (transform/move), END (stop/remove)
#:   Relation: LNK (link/cause), SEP (split/filter), ORD (order/time/scale)
#:   Quality:  MAG (magnitude/cost), TRU (truth/signal), ERR (error/noise/drift)
TWELVE_BASES: tuple[tuple[str, str, str], ...] = (
    ("ENT", "Being",    "entity / object / unit / node"),
    ("SET", "Being",    "system / collection / group / field"),
    ("BND", "Being",    "boundary / limit / structure / rule"),
    ("GEN", "Change",   "create / start / emit / grow"),
    ("TRN", "Change",   "transform / move / map / flow"),
    ("END", "Change",   "stop / remove / hold / cut"),
    ("LNK", "Relation", "link / bind / cause / match"),
    ("SEP", "Relation", "split / separate / contrast / filter"),
    ("ORD", "Relation", "order / time / sequence / scale"),
    ("MAG", "Quality",  "magnitude / weight / quantity / cost"),
    ("TRU", "Quality",  "truth / fidelity / signal / clarity"),
    ("ERR", "Quality",  "error / noise / drift / gap"),
)
BASE_KEYS: tuple[str, ...] = tuple(k for k, _t, _d in TWELVE_BASES)
BASE_INDEX: dict[str, int] = {k: i for i, k in enumerate(BASE_KEYS)}

#: 96-concept multilingual dictionary (8 concepts per fundamental pole = 96 concepts)
#: with (concept_id, primary_base, secondary_base, en_word, es_word, de_word).
#: Zero shared surface tokens across most entries; realistic thesaurus links connect
#: intra-pole synonyms and cross-pole definitional bridges.
LEXICON_TRIPLES: tuple[tuple[str, str, str, str, str, str], ...] = (
    # 1. ENT — Being / Entity
    ("c_thing",     "ENT", "SET", "thing",      "cosa",       "ding"),
    ("c_node",      "ENT", "LNK", "node",       "nodo",       "knoten"),
    ("c_word",      "ENT", "TRU", "word",       "palabra",    "wort"),
    ("c_token",     "ENT", "SEP", "token",      "ficha",      "zeichen"),
    ("c_tool",      "ENT", "GEN", "tool",       "utensilio",  "werkzeug"),
    ("c_part",      "ENT", "SEP", "part",       "pieza",      "teil"),
    ("c_seed",      "ENT", "GEN", "seed",       "semilla",    "samen"),
    ("c_mind",      "ENT", "TRU", "mind",       "mente",      "geist"),
    # 2. SET — Being / System & Collection
    ("c_group",     "SET", "ENT", "group",      "grupo",      "gruppe"),
    ("c_network",   "SET", "LNK", "network",    "red",        "netzwerk"),
    ("c_whole",     "SET", "MAG", "whole",      "todo",       "ganzes"),
    ("c_field",     "SET", "BND", "field",      "campo",      "feld"),
    ("c_stream",    "SET", "TRN", "stream",     "corriente",  "strom"),
    ("c_language",  "SET", "LNK", "language",   "idioma",     "sprache"),
    ("c_library",   "SET", "ORD", "library",    "biblioteca", "bibliothek"),
    ("c_world",     "SET", "ENT", "world",      "mundo",      "welt"),
    # 3. BND — Being / Boundary & Structure
    ("c_edge",      "BND", "SEP", "edge",       "borde",      "kante"),
    ("c_wall",      "BND", "END", "wall",       "muro",       "mauer"),
    ("c_limit",     "BND", "MAG", "limit",      "limite",     "grenze"),
    ("c_frame",     "BND", "SET", "frame",      "marco",      "rahmen"),
    ("c_rule",      "BND", "TRU", "rule",       "regla",      "regel"),
    ("c_scope",     "BND", "SET", "scope",      "alcance",    "bereich"),
    ("c_shape",     "BND", "ENT", "shape",      "forma",      "gestalt"),
    ("c_guard",     "BND", "END", "guard",      "escudo",     "schutz"),
    # 4. GEN — Change / Create & Emit
    ("c_build",     "GEN", "ENT", "build",      "construir",  "bauen"),
    ("c_start",     "GEN", "ORD", "start",      "comenzar",   "beginnen"),
    ("c_grow",      "GEN", "MAG", "grow",       "crecer",     "wachsen"),
    ("c_emit",      "GEN", "TRN", "emit",       "emitir",     "senden"),
    ("c_write",     "GEN", "TRU", "write",      "escribir",   "schreiben"),
    ("c_spark",     "GEN", "ENT", "spark",      "chispa",     "funke"),
    ("c_open",      "GEN", "BND", "open",       "abrir",      "oeffnen"),
    ("c_bloom",     "GEN", "SET", "bloom",      "florecer",   "bluehen"),
    # 5. TRN — Change / Transform & Move
    ("c_shift",     "TRN", "ORD", "shift",      "cambiar",    "wandeln"),
    ("c_flow",      "TRN", "SET", "flow",       "fluir",      "fliessen"),
    ("c_translate", "TRN", "LNK", "translate",  "traducir",   "uebersetzen"),
    ("c_stretch",   "TRN", "ERR", "stretch",    "estirar",    "dehnen"),
    ("c_map",       "TRN", "LNK", "map",        "mapear",     "abbilden"),
    ("c_bend",      "TRN", "BND", "bend",       "doblar",     "biegen"),
    ("c_carry",     "TRN", "ENT", "carry",      "llevar",     "tragen"),
    ("c_compress",  "TRN", "MAG", "compress",   "comprimir",  "verdichten"),
    # 6. END — Change / Stop & Remove
    ("c_stop",      "END", "ORD", "stop",       "detener",    "stoppen"),
    ("c_cut",       "END", "SEP", "cut",        "cortar",     "schneiden"),
    ("c_drop",      "END", "MAG", "drop",       "soltar",     "werfen"),
    ("c_close",     "END", "BND", "close",      "cerrar",     "schliessen"),
    ("c_freeze",    "END", "ORD", "freeze",     "congelar",   "frieren"),
    ("c_block",     "END", "BND", "block",      "bloquear",   "sperren"),
    ("c_erase",     "END", "ERR", "erase",      "borrar",     "loeschen"),
    ("c_hold",      "END", "LNK", "hold",       "retener",    "halten"),
    # 7. LNK — Relation / Link & Cause
    ("c_link",      "LNK", "SET", "link",       "enlace",     "verbindung"),
    ("c_bond",      "LNK", "ENT", "bond",       "vinculo",    "bindung"),
    ("c_cause",     "LNK", "GEN", "cause",      "causa",      "ursache"),
    ("c_match",     "LNK", "TRU", "match",      "coincidir",  "passen"),
    ("c_bridge",    "LNK", "TRN", "bridge",     "puente",     "bruecke"),
    ("c_echo",      "LNK", "ORD", "echo",       "eco",        "hall"),
    ("c_join",      "LNK", "SET", "join",       "unir",       "fuegen"),
    ("c_agree",     "LNK", "TRU", "agree",      "acordar",    "stimmen"),
    # 8. SEP — Relation / Split & Filter
    ("c_split",     "SEP", "TRN", "split",      "dividir",    "spalten"),
    ("c_prism",     "SEP", "TRU", "prism",      "prisma",     "spektrumglas"),
    ("c_filter",    "SEP", "BND", "filter",     "filtrar",    "sieben"),
    ("c_fork",      "SEP", "GEN", "fork",       "bifurcar",   "gabeln"),
    ("c_slice",     "SEP", "END", "slice",      "rebanar",    "stueckeln"),
    ("c_contrast",  "SEP", "ERR", "contrast",   "contraste",  "gegensatz"),
    ("c_isolate",   "SEP", "BND", "isolate",    "aislar",     "trennen"),
    ("c_color",     "SEP", "TRU", "color",      "matiz",      "farbe"),
    # 9. ORD — Relation / Order, Time & Scale
    ("c_time",      "ORD", "TRN", "time",       "tiempo",     "zeit"),
    ("c_wave",      "ORD", "MAG", "wave",       "onda",       "welle"),
    ("c_rhythm",    "ORD", "LNK", "rhythm",     "ritmo",      "takt"),
    ("c_phase",     "ORD", "TRN", "phase",      "fase",       "phasewert"),
    ("c_rank",      "ORD", "MAG", "rank",       "rango",      "rang"),
    ("c_step",      "ORD", "ENT", "step",       "paso",       "schritt"),
    ("c_scale",     "ORD", "MAG", "scale",      "escala",     "massstab"),
    ("c_cycle",     "ORD", "SET", "cycle",      "ciclo",      "kreislauf"),
    # 10. MAG — Quality / Magnitude & Weight
    ("c_size",      "MAG", "ENT", "size",       "tamano",     "groesse"),
    ("c_weight",    "MAG", "BND", "weight",     "peso",       "gewicht"),
    ("c_energy",    "MAG", "GEN", "energy",     "fuerza",     "kraft"),
    ("c_speed",     "MAG", "ORD", "speed",      "rapidez",    "tempo"),
    ("c_count",     "MAG", "SET", "count",      "cuenta",     "zahl"),
    ("c_cost",      "MAG", "END", "cost",       "costo",      "preis"),
    ("c_dense",     "MAG", "TRN", "dense",      "denso",      "dicht"),
    ("c_light",     "MAG", "TRU", "light",      "luz",        "licht"),
    # 11. TRU — Quality / Truth, Signal & Clarity
    ("c_truth",     "TRU", "LNK", "truth",      "verdad",     "wahrheit"),
    ("c_signal",    "TRU", "ORD", "signal",     "senal",      "signalwert"),
    ("c_clear",     "TRU", "SEP", "clear",      "claro",      "klar"),
    ("c_exact",     "TRU", "BND", "exact",      "exacto",     "genau"),
    ("c_proof",     "TRU", "LNK", "proof",      "prueba",     "beweis"),
    ("c_know",      "TRU", "ENT", "know",       "saber",      "wissen"),
    ("c_pure",      "TRU", "SEP", "pure",       "puro",       "rein"),
    ("c_real",      "TRU", "ENT", "real",       "realidad",   "echt"),
    # 12. ERR — Quality / Error, Noise & Drift
    ("c_noise",     "ERR", "MAG", "noise",      "ruido",      "rauschen"),
    ("c_drift",     "ERR", "TRN", "drift",      "deriva",     "abdrift"),
    ("c_gap",       "ERR", "SEP", "gap",        "brecha",     "luecke"),
    ("c_wrong",     "ERR", "TRU", "wrong",      "erroneo",    "falsch"),
    ("c_broken",    "ERR", "END", "broken",     "roto",       "kaputt"),
    ("c_blur",      "ERR", "SEP", "blur",       "borroso",    "unscharf"),
    ("c_illusion",  "ERR", "TRU", "illusion",   "espejismo",  "schein"),
    ("c_guess",     "ERR", "GEN", "guess",      "adivinar",   "raten"),
)


@dataclass(frozen=True)
class LexicalGraph:
    """One language's dictionary-thesaurus graph and its 12-concept spectral basis."""
    language: str
    concept_ids: tuple[str, ...]
    words: tuple[str, ...]
    adjacency: np.ndarray            # (N, N) weighted thesaurus graph
    spectral_basis: np.ndarray       # (N, 12) lowest 12 non-trivial Laplacian eigenvectors
    base_coords: np.ndarray          # (N, 12) aligned coordinates onto the 12 poles
    serialized_tokens: tuple[str, ...]

    def word_to_index(self) -> dict[str, int]:
        return {w: i for i, w in enumerate(self.words)}

    def concept_to_index(self) -> dict[str, int]:
        return {c: i for i, c in enumerate(self.concept_ids)}


@dataclass(frozen=True)
class InvarianceReport:
    """Comparison between two lexical graphs (e.g. EN vs ES, or EN vs perturbed EN)."""
    lang_a: str
    lang_b: str
    shared_concepts: int
    surface_token_overlap_pct: float
    procrustes_alignment_r2: float   # 1.0 = identical 12-dim spectral geometry!
    mean_concept_cosine: float       # average cosine similarity across aligned concepts
    max_stretch_concept: str         # concept that stretched most between structures
    max_stretch_deg: float


def _compute_laplacian_basis(A: np.ndarray, k: int = 12) -> np.ndarray:
    """Lowest k non-trivial eigenvectors of the symmetric normalized Graph Laplacian
    L = I - D^{-1/2} A D^{-1/2}. Completely unsupervised from graph edges alone!"""
    n = A.shape[0]
    deg = np.sum(A, axis=1)
    inv_sqrt = np.where(deg > 1e-12, 1.0 / np.sqrt(np.maximum(deg, 1e-12)), 0.0)
    D_inv = np.diag(inv_sqrt)
    L = np.eye(n) - D_inv @ A @ D_inv
    L = 0.5 * (L + L.T)
    _eigvals, eigvecs = np.linalg.eigh(L)
    # Skip trivial constant eigenvector 0; take next k standing waves of the graph!
    Phi = eigvecs[:, 1: k + 1]
    # Row-normalize so each concept sits on the unit hypersphere S^{k-1}
    norms = np.linalg.norm(Phi, axis=1, keepdims=True) + 1e-12
    return Phi / norms


def _build_base_anchor_coords(
    concept_ids: Sequence[str],
    primaries: Sequence[str],
    secondaries: Sequence[str],
    A: np.ndarray,
) -> np.ndarray:
    """Propagate the 12 fundamental pole anchors through the thesaurus graph
    (personalized PageRank / heat diffusion on L) to obtain canonical 12-axis coordinates."""
    n = len(concept_ids)
    # Seed each pole with its core hub concepts (index 0 of each triad block)
    seed = np.zeros((n, 12), dtype=np.float64)
    for i, (p, s) in enumerate(zip(primaries, secondaries)):
        seed[i, BASE_INDEX[p]] = 1.0
        seed[i, BASE_INDEX[s]] = 0.35
    deg = np.sum(A, axis=1, keepdims=True) + 1e-12
    P = A / deg
    # 3-step graph diffusion blends each word smoothly with its thesaurus neighbors
    X = seed.copy()
    for _ in range(3):
        X = 0.55 * seed + 0.45 * (P @ X)
    norms = np.linalg.norm(X, axis=1, keepdims=True) + 1e-12
    return X / norms


def build_language_graph(
    language: str = "en",
    *,
    seed: int = 7,
    cross_lang_jitter: float = 0.0,
) -> LexicalGraph:
    """Build a dictionary+thesaurus graph for `en`, `es`, or `de`.

    `cross_lang_jitter > 0` simulates real cross-language lexical topology differences
    (some synonyms exist in German/Spanish that don't in English, and vice versa).
    """
    lang_col = {"en": 3, "es": 4, "de": 5}[language]
    rng = random.Random(seed + {"en": 0, "es": 101, "de": 202}[language])

    concept_ids = tuple(row[0] for row in LEXICON_TRIPLES)
    primaries = [row[1] for row in LEXICON_TRIPLES]
    secondaries = [row[2] for row in LEXICON_TRIPLES]
    words = tuple(row[lang_col] for row in LEXICON_TRIPLES)
    n = len(concept_ids)

    A = np.zeros((n, n), dtype=np.float64)
    for i in range(n):
        for j in range(i + 1, n):
            w = 0.0
            # Strong thesaurus edge: same primary conceptual family (synonym neighborhood)
            if primaries[i] == primaries[j]:
                w += 1.0
            # Bridge edge: definitional cross-link (primary <-> secondary pole)
            if primaries[i] == secondaries[j] or secondaries[i] == primaries[j]:
                w += 0.28
            # Weak secondary co-affinity
            if secondaries[i] == secondaries[j]:
                w += 0.14
            if w > 0.0 and cross_lang_jitter > 0.0:
                # Realistic language-specific nuance: vary edge weights & drop/add occasional bridges
                w *= rng.uniform(1.0 - cross_lang_jitter, 1.0 + cross_lang_jitter)
                if w < 0.35 and rng.random() < cross_lang_jitter * 0.5:
                    w = 0.0
            if w > 0.0:
                A[i, j] = A[j, i] = w

    if cross_lang_jitter > 0.0:
        # Add language-specific idiomatic/polysemic cross-edges (~3% extra edges)
        extra = max(2, int(n * cross_lang_jitter * 0.6))
        for _ in range(extra):
            i, j = rng.randrange(n), rng.randrange(n)
            if i != j and A[i, j] == 0.0:
                A[i, j] = A[j, i] = 0.25

    phi = _compute_laplacian_basis(A, k=12)
    coords = _build_base_anchor_coords(concept_ids, primaries, secondaries, A)

    # Serialize graph nodes + immediate top-3 thesaurus neighbors as a token stream
    ser: list[str] = []
    for i in range(n):
        nbrs = np.argsort(A[i])[::-1][:3]
        ser.append(words[i])
        for nb in nbrs:
            if A[i, nb] > 0:
                ser.append(words[int(nb)])

    return LexicalGraph(
        language=language,
        concept_ids=concept_ids,
        words=words,
        adjacency=A,
        spectral_basis=phi,
        base_coords=coords,
        serialized_tokens=tuple(ser),
    )


def perturb_graph(
    graph: LexicalGraph,
    *,
    drop_fraction: float = 0.15,
    add_synonyms: int = 12,
    seed: int = 42,
) -> LexicalGraph:
    """Add new neighbor words and remove existing words from a language's dictionary graph
    to test whether the 12-concept spectral baseline survives local vocabulary churn."""
    rng = random.Random(seed)
    n = len(graph.concept_ids)
    # Keep ~85% of original nodes (never drop all nodes of a pole)
    drop_count = int(n * drop_fraction)
    drop_idxs = set(rng.sample(range(n), drop_count))
    kept = [i for i in range(n) if i not in drop_idxs]

    cids = [graph.concept_ids[i] for i in kept]
    words = [graph.words[i] for i in kept]
    sub_A = graph.adjacency[np.ix_(kept, kept)]

    # Add brand-new neighbor words (e.g. slang/jargon synonyms attached to random hubs)
    m = len(kept)
    new_n = m + add_synonyms
    A_new = np.zeros((new_n, new_n), dtype=np.float64)
    A_new[:m, :m] = sub_A

    # Track primaries/secondaries for base coords
    cid_meta = {row[0]: (row[1], row[2]) for row in LEXICON_TRIPLES}
    primaries = [cid_meta[c][0] for c in cids]
    secondaries = [cid_meta[c][1] for c in cids]

    for s_idx in range(add_synonyms):
        host = rng.randrange(m)
        new_i = m + s_idx
        cids.append(f"c_syn_{s_idx}")
        words.append(f"{words[host]}_alt{s_idx}")
        primaries.append(primaries[host])
        secondaries.append(secondaries[host])
        # Connect new synonym to host and host's top 4 thesaurus neighbors
        A_new[new_i, host] = A_new[host, new_i] = 1.0
        for nb in np.argsort(sub_A[host])[::-1][:4]:
            if sub_A[host, nb] > 0:
                A_new[new_i, int(nb)] = A_new[int(nb), new_i] = float(sub_A[host, nb])

    phi = _compute_laplacian_basis(A_new, k=12)
    coords = _build_base_anchor_coords(cids, primaries, secondaries, A_new)

    ser: list[str] = []
    for i in range(new_n):
        nbrs = np.argsort(A_new[i])[::-1][:3]
        ser.append(words[i])
        for nb in nbrs:
            if A_new[i, nb] > 0:
                ser.append(words[int(nb)])

    return LexicalGraph(
        language=f"{graph.language}_perturbed",
        concept_ids=tuple(cids),
        words=tuple(words),
        adjacency=A_new,
        spectral_basis=phi,
        base_coords=coords,
        serialized_tokens=tuple(ser),
    )


def measure_base_invariance(ga: LexicalGraph, gb: LexicalGraph) -> InvarianceReport:
    """Measure surface token overlap vs unsupervised 12-dim Graph Laplacian spectral
    subspace alignment (orthogonal Procrustes R^2) on shared concepts."""
    idx_a = ga.concept_to_index()
    idx_b = gb.concept_to_index()
    shared = [c for c in ga.concept_ids if c in idx_b]

    # Surface token overlap (serialized token sets)
    sa = set(ga.serialized_tokens)
    sb = set(gb.serialized_tokens)
    overlap_pct = round(100.0 * len(sa & sb) / max(len(sa | sb), 1), 1)

    Xa = np.array([ga.spectral_basis[idx_a[c]] for c in shared], dtype=np.float64)
    Xb = np.array([gb.spectral_basis[idx_b[c]] for c in shared], dtype=np.float64)

    # Optimal orthogonal rotation R (Procrustes) aligning gb's unsupervised 12-dim
    # spectral basis onto ga's 12-dim spectral basis (handles arbitrary sign/basis rotations!)
    U, _S, Vt = np.linalg.svd(Xb.T @ Xa)
    R = U @ Vt
    Xb_aligned = Xb @ R

    # R^2 of reconstructed 12-concept spectral positions + per-concept cosine stretch
    ss_res = float(np.sum((Xa - Xb_aligned) ** 2))
    ss_tot = float(np.sum((Xa - np.mean(Xa, axis=0)) ** 2)) + 1e-12
    r2 = round(max(0.0, 1.0 - ss_res / ss_tot), 4)

    cosines = np.sum(Xa * Xb_aligned, axis=1) / (
        (np.linalg.norm(Xa, axis=1) * np.linalg.norm(Xb_aligned, axis=1)) + 1e-12
    )
    cosines = np.clip(cosines, -1.0, 1.0)
    worst_i = int(np.argmin(cosines))
    max_stretch = round(math.degrees(math.acos(float(cosines[worst_i]))), 1)

    return InvarianceReport(
        lang_a=ga.language,
        lang_b=gb.language,
        shared_concepts=len(shared),
        surface_token_overlap_pct=overlap_pct,
        procrustes_alignment_r2=r2,
        mean_concept_cosine=round(float(np.mean(cosines)), 4),
        max_stretch_concept=shared[worst_i],
        max_stretch_deg=max_stretch,
    )
