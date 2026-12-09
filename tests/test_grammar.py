"""Unit tests for Prism-12 compositional sentence grammar & Duolingo-style curriculum tiers."""
from __future__ import annotations

from prism.grammar import PrismGrammar


def test_novice_tier1_cross_language_sentences_including_sov_japanese():
    g = PrismGrammar(max_tier=1)

    # Same Tier-1 novice sentence across SVO (EN, ES, FR) and SOV (JA):
    c_en = g.encode_clause("I eat bread", lang="en")
    c_es = g.encode_clause("yo como pan", lang="es")
    c_fr = g.encode_clause("je mange pain", lang="fr")
    c_ja = g.encode_clause("watashi pan taberu", lang="ja")

    # All four land on the exact same directional Prism-12 sentence (0.0 deg stretch)!
    assert g.compare_clauses(c_en, c_es).directional_angle_deg == 0.0
    assert g.compare_clauses(c_en, c_fr).directional_angle_deg == 0.0
    assert g.compare_clauses(c_en, c_ja).directional_angle_deg == 0.0

    # Realize English Prism-12 clause directly into Spanish, French, and SOV Japanese!
    assert g.realize_clause(c_en, target_lang="es") == "yo como pan"
    assert g.realize_clause(c_en, target_lang="fr") == "je mange pain"
    assert g.realize_clause(c_en, target_lang="ja") == "watashi pan taberu"


def test_directional_role_swap_detected_where_bag_of_words_is_blind():
    g = PrismGrammar(max_tier=2)

    a = g.encode_clause("prism splits light", lang="en")
    b = g.encode_clause("light splits prism", lang="en")

    diff = g.compare_clauses(a, b)
    # Orderless bag-of-words says 0.0 deg (completely blind to meaning flip!)
    assert diff.bag_angle_deg == 0.0
    # Directional Prism-12 sentence catches the role swap cleanly!
    assert diff.role_swap_detected is True
    assert diff.directional_angle_deg > 25.0


def test_wire_round_trip_and_multi_clause_tree():
    g = PrismGrammar(max_tier=2)

    clause = g.encode_clause("prism splits raw tokens into clear colors", lang="en")
    wire = clause.format()
    parsed = g.parse_wire(wire)
    assert g.compare_clauses(clause, parsed).directional_angle_deg < 1.0
    assert parsed.axis == "@tok"
    assert parsed.mode == "+gen"

    # Negation flips polarity and directional angle!
    pos = g.encode_clause("friend stops water", lang="en")
    neg = g.encode_clause("do not stop the water friend", lang="en")
    assert g.compare_clauses(pos, neg).polarity_flip is True

    # Multi-clause compound tree
    tree = g.encode_tree("two structures stretch meaning, but prism splits tokens into clear colors")
    assert len(tree.clauses) == 2
    assert tree.links == ("|/",)
    assert "|/" in tree.format()
