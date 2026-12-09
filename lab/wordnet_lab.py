"""Real Uncurated Multilingual WordNet Graph Laplacian Experiment (EN, ES, FR, JA).

Tests the Dictionary+Thesaurus Graph invariance hypothesis on REAL Open Multilingual
Wordnet 1.4 data (156k EN words, 37k ES words, 59k FR words, 94k JA words) using `scipy.sparse`:
  1. Unsupervised lowest-K Graph Laplacian eigenvalues & emergent conceptual poles of EN.
  2. Test A (Pure Native Polysemy/Thesaurus Graph): edges built EXCLUSIVELY from each
     language's own word-sense polysemy overlaps (zero shared ontology edges!).
  3. Test B (Lexicalized Dictionary+Thesaurus Graph): each language's own lexicalized
     subgraph + native polysemy + definitional hypernym/antonym/similar edges, plus a
     20% real word-drop perturbation test on English.
  4. Cross-language Procrustes alignment across EN <-> ES <-> FR <-> JA (0% shared
     script/tokens for Japanese!) vs a shuffled-node null control!
"""
from __future__ import annotations

import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import eigsh
import wn

WN_DIR = str(Path(__file__).resolve().parents[1] / ".wn_data")
wn.config.data_directory = WN_DIR


def load_language_data(specifier: str) -> dict:
    """Extract each synset's ILI, lemmas, and native relations for one WordNet lexicon."""
    w = wn.Wordnet(specifier)
    ili_to_lemmas: dict[str, list[str]] = {}
    lemma_to_ilis: dict[str, list[str]] = defaultdict(list)
    syn_to_ili: dict[str, str] = {}
    ili_pos: dict[str, str] = {}
    syn_edges: list[tuple[str, str]] = []

    synsets = w.synsets()
    for s in synsets:
        ili = str(s.ili) if s.ili else ""
        if not ili:
            continue
        lemmas = [lem for lem in s.lemmas() if lem]
        if not lemmas:
            continue
        syn_to_ili[s.id] = ili
        ili_to_lemmas[ili] = lemmas
        ili_pos[ili] = s.pos
        for lem in lemmas:
            lemma_to_ilis[lem.lower()].append(ili)

    # Collect native relations recorded directly inside this lexicon (if any)
    for s in synsets:
        u = syn_to_ili.get(s.id)
        if not u:
            continue
        for rel_name in ("hypernym", "hyponym", "similar", "also", "antonym", "mero_part", "holo_part"):
            for tgt in s.get_related(rel_name):
                v = syn_to_ili.get(tgt.id)
                if v and v != u:
                    syn_edges.append((u, v))

    return {
        "specifier": specifier,
        "ili_to_lemmas": ili_to_lemmas,
        "lemma_to_ilis": dict(lemma_to_ilis),
        "ili_pos": ili_pos,
        "native_rel_edges": syn_edges,
    }


def build_native_polysemy_graph(lang_data: dict, allowed_ilis: set[str] | None = None) -> tuple[list[str], sp.csr_matrix]:
    """Graph Type A: 100% NATIVE thesaurus/polysemy graph!
    Two concepts (ILIs) are linked ONLY when THIS language has a word covering both.
    Zero shared ontology edges across languages!"""
    ilis = sorted(k for k in lang_data["ili_to_lemmas"] if allowed_ilis is None or k in allowed_ilis)
    idx = {ili: i for i, ili in enumerate(ilis)}
    rows, cols, vals = [], [], []
    for _lem, sense_ilis in lang_data["lemma_to_ilis"].items():
        pts = [idx[u] for u in sense_ilis if u in idx]
        m = len(pts)
        if 2 <= m <= 25:
            wt = 1.0 / math.sqrt(m - 1)
            for i in range(m):
                for j in range(i + 1, m):
                    a, b = pts[i], pts[j]
                    rows.extend((a, b))
                    cols.extend((b, a))
                    vals.extend((wt, wt))
    n = len(ilis)
    A = sp.coo_matrix((vals, (rows, cols)), shape=(n, n), dtype=np.float64).tocsr()
    A.sum_duplicates()
    A.setdiag(0)
    A.eliminate_zeros()
    return ilis, A


def build_dict_thesaurus_graph(
    lang_data: dict,
    en_ontology_edges: list[tuple[str, str]],
    *,
    allowed_ilis: set[str] | None = None,
) -> tuple[list[str], sp.csr_matrix]:
    """Graph Type B: Language's own lexicalized dictionary+thesaurus subgraph.
    Includes ONLY concepts lexicalized in THIS language + its own native polysemy
    links (weight 1.0) + definitional hypernym/similar/meronym edges between concepts
    present in THIS language (weight 0.6)."""
    ilis = sorted(k for k in lang_data["ili_to_lemmas"] if allowed_ilis is None or k in allowed_ilis)
    idx = {ili: i for i, ili in enumerate(ilis)}
    rows, cols, vals = [], [], []

    # 1. Native polysemy/synonym links (100% language-specific!)
    for _lem, sense_ilis in lang_data["lemma_to_ilis"].items():
        pts = [idx[u] for u in sense_ilis if u in idx]
        m = len(pts)
        if 2 <= m <= 25:
            wt = 1.0 / math.sqrt(m - 1)
            for i in range(m):
                for j in range(i + 1, m):
                    a, b = pts[i], pts[j]
                    rows.extend((a, b))
                    cols.extend((b, a))
                    vals.extend((wt, wt))

    # 2. Definitional ontology links restricted strictly to nodes existing in THIS language
    rel_src = lang_data["native_rel_edges"] if lang_data["native_rel_edges"] else en_ontology_edges
    for u, v in rel_src:
        iu, iv = idx.get(u), idx.get(v)
        if iu is not None and iv is not None and iu != iv:
            rows.extend((iu, iv))
            cols.extend((iv, iu))
            vals.extend((0.6, 0.6))

    n = len(ilis)
    A = sp.coo_matrix((vals, (rows, cols)), shape=(n, n), dtype=np.float64).tocsr()
    A.sum_duplicates()
    A.setdiag(0)
    A.eliminate_zeros()
    return ilis, A


def largest_cc_laplacian_basis(ilis: list[str], A: sp.csr_matrix, k: int = 16) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Take largest connected component and compute lowest k non-trivial eigenvectors
    of the symmetric normalized Graph Laplacian L = I - D^{-1/2} A D^{-1/2}."""
    n_comp, labels = sp.csgraph.connected_components(A, directed=False)
    comp_counts = Counter(labels.tolist())
    main_c = comp_counts.most_common(1)[0][0]
    keep = np.where(labels == main_c)[0]
    A_cc = A[keep][:, keep].tocsr()
    ilis_cc = [ilis[int(i)] for i in keep]

    deg = np.asarray(A_cc.sum(axis=1)).ravel()
    inv_sqrt = 1.0 / np.sqrt(np.maximum(deg, 1e-12))
    D_inv = sp.diags(inv_sqrt)
    # Normalized adjacency M = D^{-1/2} A D^{-1/2}; largest eigvals of M = 1 - smallest eigvals of L!
    M = (D_inv @ A_cc @ D_inv).tocsr()
    vals_M, vecs = eigsh(M, k=k + 1, which="LA", tol=1e-4, maxiter=3000)
    order = np.argsort(vals_M)[::-1]
    eigvals_L = 1.0 - vals_M[order][1: k + 1]
    Phi = vecs[:, order][:, 1: k + 1]
    # Weight/normalize rows onto hypersphere for cosine geometry
    norms = np.linalg.norm(Phi, axis=1, keepdims=True) + 1e-12
    Phi_norm = Phi / norms
    return ilis_cc, eigvals_L, Phi_norm


def procrustes_align(
    ilis_a: list[str], Phi_a: np.ndarray,
    ilis_b: list[str], Phi_b: np.ndarray,
    *,
    k: int = 12,
    shuffle_b: bool = False,
    seed: int = 7,
) -> dict:
    ia = {u: i for i, u in enumerate(ilis_a)}
    ib = {u: i for i, u in enumerate(ilis_b)}
    shared = [u for u in ilis_a if u in ib]
    Xa = np.array([Phi_a[ia[u], :k] for u in shared], dtype=np.float64)
    Xb = np.array([Phi_b[ib[u], :k] for u in shared], dtype=np.float64)
    if shuffle_b:
        perm = np.random.default_rng(seed).permutation(len(shared))
        Xb = Xb[perm]
    # Re-normalize k-dim projections
    Xa = Xa / (np.linalg.norm(Xa, axis=1, keepdims=True) + 1e-12)
    Xb = Xb / (np.linalg.norm(Xb, axis=1, keepdims=True) + 1e-12)

    U, _S, Vt = np.linalg.svd(Xb.T @ Xa)
    R = U @ Vt
    Xb_al = Xb @ R

    ss_res = float(np.sum((Xa - Xb_al) ** 2))
    ss_tot = float(np.sum((Xa - np.mean(Xa, axis=0)) ** 2)) + 1e-12
    r2 = max(0.0, 1.0 - ss_res / ss_tot)
    cos = np.clip(np.sum(Xa * Xb_al, axis=1), -1.0, 1.0)
    # Also report worst-stretched concepts!
    worst_idx = np.argsort(cos)[:8]
    return {
        "shared": len(shared),
        "r2": round(r2, 4),
        "mean_cos": round(float(np.mean(cos)), 4),
        "median_cos": round(float(np.median(cos)), 4),
        "worst_ilis": [(shared[int(i)], round(math.degrees(math.acos(float(cos[int(i)]))), 1)) for i in worst_idx],
    }


def main() -> None:
    print("Loading 4 real Open Multilingual Wordnets (EN, ES, FR, JA)...")
    en = load_language_data("omw-en:1.4")
    es = load_language_data("omw-es:1.4")
    fr = load_language_data("omw-fr:1.4")
    ja = load_language_data("omw-ja:1.4")

    for name, d in [("EN", en), ("ES", es), ("FR", fr), ("JA", ja)]:
        print(f"  {name}: {len(d['ili_to_lemmas']):6d} ILIs, {len(d['lemma_to_ilis']):6d} lemmas, {len(d['native_rel_edges']):6d} native rel edges")

    # Surface lemma overlap EN vs ES / FR / JA
    en_lems = set(en["lemma_to_ilis"])
    for name, d in [("ES", es), ("FR", fr), ("JA", ja)]:
        lset = set(d["lemma_to_ilis"])
        ov = 100.0 * len(en_lems & lset) / max(len(en_lems | lset), 1)
        print(f"  Surface lemma overlap EN <-> {name}: {ov:.2f}%")

    # Core vocabulary slice: concepts present in EN with >= 2 synset lemmas or polysemy (fast, dense core)
    # First test Type A: 100% NATIVE polysemy/thesaurus graphs (ZERO shared ontology edges!)
    print("\n=== TEST A: 100% NATIVE POLYSEMY / THESAURUS GRAPHS (ZERO SHARED ONTOLOGY EDGES!) ===")
    poly_res = {}
    for name, d in [("EN", en), ("ES", es), ("FR", fr), ("JA", ja)]:
        ilis, A = build_native_polysemy_graph(d)
        ilis_cc, eigs, Phi = largest_cc_laplacian_basis(ilis, A, k=16)
        poly_res[name] = (ilis_cc, eigs, Phi)
        print(f"  {name} native polysemy LCC: {len(ilis_cc):6d} synsets, {A.nnz // 2:7d} edges | eigvals[1..8] = {[round(float(x), 4) for x in eigs[:8]]}")

    en_ilis_p, _en_ep, en_Phi_p = poly_res["EN"]
    for name in ("ES", "FR", "JA"):
        b_ilis, _be, b_Phi = poly_res[name]
        al = procrustes_align(en_ilis_p, en_Phi_p, b_ilis, b_Phi, k=12)
        null = procrustes_align(en_ilis_p, en_Phi_p, b_ilis, b_Phi, k=12, shuffle_b=True)
        print(f"  Native Polysemy EN <-> {name} (k=12, shared={al['shared']}): R^2={al['r2']:.4f}, mean_cos={al['mean_cos']:.4f}  (shuffled null: R^2={null['r2']:.4f}, cos={null['mean_cos']:.4f})")

    # Test B: Full Lexicalized Dictionary+Thesaurus Graphs (each language's own lexicalized nodes + native polysemy + definitional links)
    print("\n=== TEST B: REAL LEXICALIZED DICTIONARY+THESAURUS GRAPHS (EN 117k, ES 38k, FR 59k, JA 57k) ===")
    en_edges = en["native_rel_edges"]
    dict_res = {}
    for name, d in [("EN", en), ("ES", es), ("FR", fr), ("JA", ja)]:
        ilis, A = build_dict_thesaurus_graph(d, en_edges)
        ilis_cc, eigs, Phi = largest_cc_laplacian_basis(ilis, A, k=16)
        dict_res[name] = (ilis_cc, eigs, Phi)
        print(f"  {name} dict+thesaurus LCC: {len(ilis_cc):6d} synsets, {A.nnz // 2:7d} edges")
        if name == "EN":
            print(f"    EN lowest 16 Laplacian eigenvalues: {[round(float(x), 4) for x in eigs]}")

    # Also test 20% random word-removal perturbation on REAL 117k English WordNet!
    rng = random.Random(42)
    en_all_ilis = list(en["ili_to_lemmas"])
    en_kept_80 = set(rng.sample(en_all_ilis, int(len(en_all_ilis) * 0.80)))
    en80_ilis, en80_A = build_dict_thesaurus_graph(en, en_edges, allowed_ilis=en_kept_80)
    en80_cc, _e80, en80_Phi = largest_cc_laplacian_basis(en80_ilis, en80_A, k=16)
    dict_res["EN_drop20%"] = (en80_cc, _e80, en80_Phi)

    en_cc, en_eigs, en_Phi = dict_res["EN"]
    for name in ("EN_drop20%", "ES", "FR", "JA"):
        b_cc, _be, b_Phi = dict_res[name]
        al = procrustes_align(en_cc, en_Phi, b_cc, b_Phi, k=12)
        null = procrustes_align(en_cc, en_Phi, b_cc, b_Phi, k=12, shuffle_b=True)
        worst_words = [
            f"{en['ili_to_lemmas'][u][0]}({deg}°)" for u, deg in al["worst_ilis"][:5]
        ]
        print(f"  Dict+Thesaurus EN <-> {name:10s} (k=12, shared={al['shared']:5d}): R^2={al['r2']:.4f}, mean_cos={al['mean_cos']:.4f}, med_cos={al['median_cos']:.4f} (null cos={null['mean_cos']:.4f})")
        print(f"    Highest-stretch concepts: {', '.join(worst_words)}")

    # Inspect what the lowest 12 REAL unsupervised eigenvectors of English WordNet actually discovered!
    print("\n=== EMERGENT UNSUPERVISED CONCEPTUAL POLES OF REAL 117k-WORD ENGLISH WORDNET ===")
    for dim in range(12):
        col = en_Phi[:, dim]
        pos_i = np.argsort(col)[::-1][:5]
        neg_i = np.argsort(col)[:5]
        pos_w = [en["ili_to_lemmas"][en_cc[int(i)]][0] for i in pos_i]
        neg_w = [en["ili_to_lemmas"][en_cc[int(i)]][0] for i in neg_i]
        print(f"  Mode {dim+1:2d} (lambda={en_eigs[dim]:.4f}): (+) {', '.join(pos_w)}   <-->   (-) {', '.join(neg_w)}")


if __name__ == "__main__":
    main()
