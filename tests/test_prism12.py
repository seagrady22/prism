"""Tests for Dictionary-Thesaurus Graph Invariance and the Prism-12 Spectral Language."""
from __future__ import annotations

from prism.graph_basis import (
    build_language_graph,
    measure_base_invariance,
    perturb_graph,
)
from prism.lang import PrismLanguage


def test_neighbor_perturbation_and_cross_language_base_invariance():
    en = build_language_graph("en", cross_lang_jitter=0.0)
    en_pert = perturb_graph(en, drop_fraction=0.15, add_synonyms=14, seed=42)
    es = build_language_graph("es", cross_lang_jitter=0.18)
    de = build_language_graph("de", cross_lang_jitter=0.18)

    # 1. Adding & removing words changes surface tokens while keeping 12-dim spectral base intact
    rep_pert = measure_base_invariance(en, en_pert)
    assert rep_pert.surface_token_overlap_pct < 85.0
    assert rep_pert.procrustes_alignment_r2 > 0.88
    assert rep_pert.mean_concept_cosine > 0.94

    # 2. Switching languages drops surface token overlap near 0% while base aligns tightly!
    rep_es = measure_base_invariance(en, es)
    rep_de = measure_base_invariance(en, de)
    assert rep_es.surface_token_overlap_pct < 5.0
    assert rep_de.surface_token_overlap_pct < 5.0
    assert rep_es.procrustes_alignment_r2 > 0.85
    assert rep_de.procrustes_alignment_r2 > 0.85
    assert rep_es.mean_concept_cosine > 0.92
    assert rep_de.mean_concept_cosine > 0.92


def test_prism12_cross_lingual_round_trip_and_structural_stretch():
    pl = PrismLanguage()

    # Same meaning in English, Spanish, and German lands on nearly the SAME Prism-12 base chord!
    e_en = pl.encode("prism split light into clear color waves to compress language truth", lang="en")
    e_es = pl.encode("prisma dividir luz en claro matiz onda para comprimir idioma verdad", lang="es")
    e_de = pl.encode("spektrumglas spalten licht in klar farbe welle verdichten sprache wahrheit", lang="de")

    st_es = pl.measure_stretch(e_en, e_es)
    st_de = pl.measure_stretch(e_en, e_de)
    assert st_es.base_angle_deg < 10.0, st_es
    assert st_de.base_angle_deg < 10.0, st_de

    # Cross-language decoding from the English Prism-12 chord recovers Spanish & German equivalents!
    es_words = [w for w, _ in pl.decode(e_en, target_lang="es", top_k=8)]
    de_words = [w for w, _ in pl.decode(e_en, target_lang="de", top_k=8)]
    assert any(w in es_words for w in ("prisma", "matiz", "claro", "dividir", "puro")), es_words
    assert any(w in de_words for w in ("spektrumglas", "farbe", "klar", "spalten", "rein")), de_words

    # Stretching the same idea into a defensive guardrail structure produces a large stretch delta!
    e_guard = pl.encode("stop block wall guard close limit rule erase broken wrong", lang="en")
    st_guard = pl.measure_stretch(e_en, e_guard)
    assert st_guard.base_angle_deg > 50.0
    assert st_guard.total_stretch_score > 0.5
