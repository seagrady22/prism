"""Prism-12 Compositional Sentence Grammar & Curriculum-Layered Tree (Tier 1 Novice -> Tier 2 Systems).

Addresses the fundamental semantic boundary:
  - Unrelated tokens in a bag carry no directed meaning ("light splits prism" != "prism splits light").
  - Sentences carry directed relational meaning: Subject --[Predicate @axis ~scale mode]--> Object :: Context.
  - Following novice language acquisition (Duolingo-style Tier 1 core first, then expanding outward
    into Tier 2/3 trees), every sentence in English, Spanish, French, or Japanese encodes onto the
    exact same 12-concept directional tree and renders back across languages!

Wire grammar (EBNF):
  tree     := clause ( ("=>" | "->" | "|/" | "&") clause )*
  clause   := "(" slot ")" "--[" pred_head "]" "-->" "(" slot ")" ( "::" "(" slot ")" )?
  slot     := role ":" chord ("/" label)?
  pred_head:= chord "@" axis "~" scale mode
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Mapping, Sequence
import numpy as np

from prism.graph_basis import BASE_INDEX, BASE_KEYS

__all__ = [
    "CURRICULUM_LEXICON",
    "PhraseNode",
    "PrismClause",
    "PrismTree",
    "SentenceStretch",
    "PrismGrammar",
]

# Tiered multilingual curriculum lexicon:
# (concept_id, tier, pos_role, base_weights_dict, {en, es, fr, ja})
#   tier 1 = Novice / Duolingo universal core (everyday agents, objects, actions, modifiers)
#   tier 2 = Systems / Prism expansion anchored directly to the exact same 12 base poles!
#   pos_role: "N" (noun/entity), "V" (verb/predicate), "M" (modifier/quality)
CURRICULUM_LEXICON: tuple[tuple[str, int, str, dict[str, float], dict[str, tuple[str, ...]]], ...] = (
    # ---------------- TIER 1: NOVICE / DUOLINGO UNIVERSAL CORE ----------------
    # Agents & Objects (N)
    ("n_self",    1, "N", {"ENT": 1.0, "TRU": 0.2},               {"en": ("i", "me", "self"), "es": ("yo", "mi"), "fr": ("je", "moi"), "ja": ("watashi", "私")}),
    ("n_you",     1, "N", {"ENT": 0.9, "LNK": 0.4},               {"en": ("you", "friend", "human", "humans", "person"), "es": ("tu", "amigo", "persona"), "fr": ("tu", "ami", "personne"), "ja": ("anata", "tomodachi", "hito", "友達", "人")}),
    ("n_child",   1, "N", {"ENT": 0.9, "GEN": 0.4, "MAG": -0.3},  {"en": ("child", "kid"), "es": ("nino", "niño"), "fr": ("enfant",), "ja": ("kodomo", "子供")}),
    ("n_water",   1, "N", {"ENT": 0.6, "TRN": 0.7, "SET": 0.3},   {"en": ("water", "river"), "es": ("agua", "rio"), "fr": ("eau", "riviere"), "ja": ("mizu", "水")}),
    ("n_bread",   1, "N", {"ENT": 0.9, "MAG": 0.4, "GEN": 0.2},   {"en": ("bread", "apple", "food"), "es": ("pan", "manzana", "comida"), "fr": ("pain", "pomme"), "ja": ("pan", "ringo", "パン")}),
    ("n_house",   1, "N", {"ENT": 0.6, "BND": 0.8, "SET": 0.4},   {"en": ("house", "home", "room", "wall"), "es": ("casa", "muro"), "fr": ("maison", "mur"), "ja": ("ie", "家")}),
    ("n_book",    1, "N", {"ENT": 0.7, "SET": 0.6, "ORD": 0.5},   {"en": ("book", "story", "novel"), "es": ("libro", "cuento"), "fr": ("livre", "histoire"), "ja": ("hon", "本")}),
    ("n_light",   1, "N", {"MAG": 0.6, "TRU": 0.8, "GEN": 0.3},   {"en": ("light", "sun"), "es": ("luz", "sol"), "fr": ("lumiere", "soleil"), "ja": ("hikari", "taiyou", "光")}),
    ("n_word",    1, "N", {"ENT": 0.7, "TRU": 0.6, "LNK": 0.5},   {"en": ("word", "words", "name"), "es": ("palabra", "palabras"), "fr": ("mot", "mots"), "ja": ("kotoba", "言葉")}),
    ("n_road",    1, "N", {"LNK": 0.7, "TRN": 0.6, "ORD": 0.4},   {"en": ("road", "path", "bridge"), "es": ("camino", "puente"), "fr": ("chemin", "pont"), "ja": ("michi", "hashi", "道")}),
    ("n_time",    1, "N", {"ORD": 1.0, "TRN": 0.3},               {"en": ("time", "day", "timeline"), "es": ("tiempo", "dia"), "fr": ("temps", "jour"), "ja": ("jikan", "hi", "時間")}),
    ("n_world",   1, "N", {"SET": 1.0, "ENT": 0.4},               {"en": ("world", "system", "field"), "es": ("mundo", "campo"), "fr": ("monde", "champ"), "ja": ("sekai", "世界")}),

    # Core Novice Actions (V)
    ("v_eat",     1, "V", {"TRN": 0.7, "MAG": 0.5, "ENT": 0.3},   {"en": ("eat", "eats", "drink", "drinks"), "es": ("como", "come", "comer", "beber"), "fr": ("mange", "manger", "boire"), "ja": ("taberu", "nomu", "食べる", "飲む")}),
    ("v_see",     1, "V", {"TRU": 0.8, "LNK": 0.5, "ENT": 0.2},   {"en": ("see", "sees", "look", "looks", "find", "finds"), "es": ("ve", "veo", "ver", "mirar"), "fr": ("voit", "vois", "voir"), "ja": ("miru", "見る")}),
    ("v_know",    1, "V", {"TRU": 0.9, "SET": 0.4, "LNK": 0.4},   {"en": ("know", "knows", "understand", "derive", "derives"), "es": ("saber", "sabe", "se", "entender"), "fr": ("savoir", "sait", "comprendre"), "ja": ("shiru", "wakaru", "知る", "分かる")}),
    ("v_make",    1, "V", {"GEN": 0.95, "ENT": 0.4},              {"en": ("make", "makes", "build", "builds", "write", "writes", "create", "creates"), "es": ("hacer", "hace", "construir", "escribir"), "fr": ("faire", "fait", "construire", "ecrire"), "ja": ("tsukuru", "kaku", "作る", "書く")}),
    ("v_go",      1, "V", {"TRN": 0.9, "ORD": 0.4},               {"en": ("go", "goes", "move", "moves", "flow", "flows"), "es": ("ir", "va", "fluye", "fluir", "mover"), "fr": ("aller", "va", "coule", "couler"), "ja": ("iku", "nagareru", "行く", "流れる")}),
    ("v_give",    1, "V", {"TRN": 0.7, "LNK": 0.6, "GEN": 0.4},   {"en": ("give", "gives", "send", "sends", "carry", "carries"), "es": ("dar", "da", "enviar"), "fr": ("donner", "donne", "envoyer"), "ja": ("ageru", "okuru", "渡す")}),
    ("v_stop",    1, "V", {"END": 0.95, "BND": 0.5},              {"en": ("stop", "stops", "block", "blocks", "hold", "holds", "close", "closes"), "es": ("detener", "detiene", "parar", "bloquear"), "fr": ("arreter", "arrete", "bloquer"), "ja": ("tomeru", "tomaru", "止める")}),
    ("v_speak",   1, "V", {"GEN": 0.6, "LNK": 0.7, "TRU": 0.4},   {"en": ("speak", "speaks", "say", "says", "ask", "asks"), "es": ("hablar", "habla", "decir"), "fr": ("parler", "parle", "dire"), "ja": ("hanasu", "iu", "話す")}),
    ("v_have",    1, "V", {"LNK": 0.8, "SET": 0.5},               {"en": ("have", "has", "is", "are", "be"), "es": ("tener", "tiene", "es", "ser"), "fr": ("avoir", "est", "etre"), "ja": ("motsu", "aru", "持つ")}),

    # Core Novice Modifiers (M)
    ("m_big",     1, "M", {"MAG": 0.95},                          {"en": ("big", "large", "heavy", "dense", "many"), "es": ("grande", "pesado", "denso"), "fr": ("grand", "lourd", "dense"), "ja": ("ookii", "大きい")}),
    ("m_small",   1, "M", {"MAG": -0.85, "ENT": 0.3},             {"en": ("small", "short", "modest", "tiny", "compact"), "es": ("pequeno", "corto"), "fr": ("petit", "court"), "ja": ("chiisai", "小さい")}),
    ("m_fast",    1, "M", {"ORD": 0.7, "MAG": 0.6, "TRN": 0.4},   {"en": ("fast", "quick", "rapid"), "es": ("rapido", "pronto"), "fr": ("vite", "rapide"), "ja": ("hayai", "速い")}),
    ("m_clear",   1, "M", {"TRU": 0.9, "SEP": 0.4},               {"en": ("clear", "true", "exact", "pure", "real", "good"), "es": ("claro", "verdadero", "puro", "bueno"), "fr": ("clair", "vrai", "pur", "bon"), "ja": ("meikaku", "ii", "明確")}),
    ("m_wrong",   1, "M", {"ERR": 0.95, "TRU": -0.4},             {"en": ("wrong", "bad", "broken", "noisy", "unrelated", "missing"), "es": ("malo", "erroneo", "roto"), "fr": ("faux", "mauvais", "casse"), "ja": ("warui", "machigai", "悪い")}),
    ("m_new",     1, "M", {"GEN": 0.7, "ORD": 0.5},               {"en": ("new", "fresh", "raw", "white"), "es": ("nuevo", "crudo", "blanco"), "fr": ("nouveau", "brut", "blanc"), "ja": ("atarashii", "shiroi", "新しい")}),

    # ---------------- TIER 2: PRISM / LINGUISTIC / SYSTEMS EXPANSION ----------------
    ("n_prism",   2, "N", {"SEP": 0.85, "TRN": 0.65, "TRU": 0.5}, {"en": ("prism", "spectrogram", "spectrum"), "es": ("prisma", "espectro"), "fr": ("prisme", "spectre"), "ja": ("purizumu", "プリズム")}),
    ("n_token",   2, "N", {"ENT": 0.85, "SEP": 0.45, "ORD": 0.3}, {"en": ("token", "tokens", "stream", "streams", "signal"), "es": ("ficha", "fichas", "corriente", "senal"), "fr": ("jeton", "jetons", "flux"), "ja": ("tookun", "トークン")}),
    ("n_color",   2, "N", {"SEP": 0.75, "TRU": 0.6, "ENT": 0.4},  {"en": ("color", "colors", "band", "bands", "pattern", "patterns", "theme", "themes"), "es": ("color", "colores", "matiz", "patron"), "fr": ("couleur", "couleurs", "motif"), "ja": ("iro", "色")}),
    ("n_lang",    2, "N", {"SET": 0.8, "LNK": 0.7, "TRU": 0.4},   {"en": ("language", "languages", "sentence", "sentences", "dictionary", "thesaurus"), "es": ("idioma", "idiomas", "oracion", "diccionario"), "fr": ("langue", "langues", "phrase"), "ja": ("gengo", "bun", "言語", "文")}),
    ("n_struct",  2, "N", {"BND": 0.9, "SET": 0.6, "ORD": 0.3},   {"en": ("structure", "structures", "graph", "tree", "trees", "frame", "map", "model", "models"), "es": ("estructura", "grafo", "arbol", "mapa"), "fr": ("structure", "graphe", "arbre", "carte"), "ja": ("kouzou", "構造")}),
    ("n_meaning", 2, "N", {"TRU": 0.9, "LNK": 0.6, "ENT": 0.3},   {"en": ("meaning", "meanings", "concept", "concepts", "truth", "fidelity", "base", "baseline"), "es": ("significado", "concepto", "verdad", "base"), "fr": ("sens", "concept", "verite", "base"), "ja": ("imi", "gainen", "意味", "概念")}),
    ("n_error",   2, "N", {"ERR": 0.95, "SEP": 0.4},              {"en": ("error", "errors", "gap", "noise", "drift", "phase", "phasing", "stretch"), "es": ("error", "brecha", "ruido", "fase"), "fr": ("erreur", "ecart", "bruit", "phase"), "ja": ("gosa", "誤差")}),
    ("n_node",    2, "N", {"ENT": 0.8, "LNK": 0.7},               {"en": ("node", "nodes", "neighbor", "neighbors", "computer", "computers", "llm", "llms"), "es": ("nodo", "nodos", "vecino"), "fr": ("noeud", "noeuds", "voisin"), "ja": ("noodo", "ノード")}),
    ("n_record",  2, "N", {"ENT": 0.6, "BND": 0.7, "ORD": 0.5},   {"en": ("record", "records", "data", "file", "files", "rule", "rules", "gate"), "es": ("registro", "datos", "regla"), "fr": ("donnee", "donnees", "regle"), "ja": ("kiroku", "記録")}),

    ("v_split",   2, "V", {"SEP": 0.95, "TRN": 0.6},              {"en": ("split", "splits", "separate", "separates", "filter", "filters", "parse", "parses"), "es": ("dividir", "divide", "separar", "filtrar"), "fr": ("diviser", "divise", "separer", "filtrer"), "ja": ("wakeru", "bunri", "分ける")}),
    ("v_stretch", 2, "V", {"TRN": 0.75, "ERR": 0.65, "BND": 0.4}, {"en": ("stretch", "stretches", "modify", "modifies", "mistranslate", "mistranslates", "distort", "distorts", "bend"), "es": ("estirar", "estira", "modificar"), "fr": ("etirer", "etire", "modifier"), "ja": ("nobasu", "伸ばす")}),
    ("v_map",     2, "V", {"TRN": 0.75, "LNK": 0.8},              {"en": ("map", "maps", "link", "links", "bridge", "bridges", "connect", "connects", "translate", "translates", "fit", "fits"), "es": ("mapear", "conectar", "traducir", "enlazar"), "fr": ("relier", "traduire", "lier"), "ja": ("tsunagu", "yakusu", "繋ぐ")}),
    ("v_compress",2, "V", {"TRN": 0.8, "MAG": -0.75, "TRU": 0.5}, {"en": ("compress", "compresses", "downsample", "shrink", "shrinks"), "es": ("comprimir", "comprime"), "fr": ("compresser", "compresse"), "ja": ("asshuku", "圧縮")}),
    ("v_change",  2, "V", {"TRN": 0.85, "GEN": 0.3, "END": 0.3},  {"en": ("change", "changes", "add", "remove", "switch", "switches", "shift", "shifts"), "es": ("cambiar", "cambia", "anadir", "quitar"), "fr": ("changer", "change", "ajouter", "retirer"), "ja": ("kaeru", "kawaru", "変える")}),
)

_NEG_WORDS = frozenset({"not", "never", "no", "dont", "don't", "cannot", "ne", "pas", "nai", "ない", "nunca", "jamais"})
_CLAUSE_SPLIT_RX = re.compile(r"\s*(?:;|,\s*(?:but|and|so|then|while|whereas)\b|\.\s+|=>|->|\|/)\s*", re.I)
_TOKEN_RX = re.compile(r"[\w'\u3040-\u30ff\u4e00-\u9fff]+")


@dataclass(frozen=True)
class PhraseNode:
    """One semantic slot (Subject, Predicate, Object, or Context) in a Prism-12 sentence."""
    role: str                          # SUBJ | PRED | OBJ | CTX
    vector: tuple[float, ...]          # 12-dim unit spectral coordinate
    concepts: tuple[str, ...]          # matched concept_ids
    surface: str                       # compact readable gloss

    def format(self, top_k: int = 5) -> str:
        pairs = sorted(
            ((BASE_KEYS[i], self.vector[i]) for i in range(12) if abs(self.vector[i]) >= 0.08),
            key=lambda kv: -abs(kv[1]),
        )[:top_k]
        chord = " ".join(f"{k}:{v:+.2f}" if v < 0 else f"{k}:{v:.2f}" for k, v in pairs) or "ZERO"
        lbl = f"/{self.surface}" if self.surface else ""
        return f"{self.role}:{chord}{lbl}"


@dataclass(frozen=True)
class PrismClause:
    """One directed relational clause: (Subject) --[Predicate @axis ~scale mode]--> (Object) :: (Context)."""
    subject: PhraseNode
    predicate: PhraseNode
    obj: PhraseNode
    context: PhraseNode | None
    axis: str                          # @tok | @graph | @time | @event
    scale: int                         # 1 | 2 | 3
    mode: str                          # +gen | =spec | -bnd
    negated: bool
    source_lang: str

    def format(self) -> str:
        p_pairs = sorted(
            ((BASE_KEYS[i], self.predicate.vector[i]) for i in range(12) if abs(self.predicate.vector[i]) >= 0.08),
            key=lambda kv: -abs(kv[1]),
        )[:5]
        p_chord = " ".join(f"{k}:{v:+.2f}" if v < 0 else f"{k}:{v:.2f}" for k, v in p_pairs) or "LNK:1.00"
        neg = "!" if self.negated else ""
        p_lbl = f"/{self.predicate.surface}" if self.predicate.surface else ""
        core = f"({self.subject.format()}) --[{neg}{p_chord}{p_lbl} {self.axis} ~{self.scale} {self.mode}]--> ({self.obj.format()})"
        if self.context is not None and any(abs(x) > 0 for x in self.context.vector):
            core += f" :: ({self.context.format()})"
        return core

    def role_bound_vector(self) -> np.ndarray:
        """36-dimensional directional sentence vector: [Subject(12) | Predicate(12) | Object(12)].
        Crucially non-commutative: 'prism splits light' != 'light splits prism'!"""
        s = np.array(self.subject.vector, dtype=np.float64)
        p = np.array(self.predicate.vector, dtype=np.float64) * (-1.0 if self.negated else 1.0)
        o = np.array(self.obj.vector, dtype=np.float64)
        v = np.concatenate([s, p, o])
        return v / (np.linalg.norm(v) + 1e-12)


@dataclass(frozen=True)
class PrismTree:
    """Multi-clause Prism-12 sentence tree linked by explicit relational operators."""
    clauses: tuple[PrismClause, ...]
    links: tuple[str, ...]             # len == len(clauses) - 1, each in {"=>", "->", "|/", "&"}

    def format(self) -> str:
        if not self.clauses:
            return "P12()"
        parts = [self.clauses[0].format()]
        for lnk, cl in zip(self.links, self.clauses[1:]):
            parts.append(f" {lnk} ")
            parts.append(cl.format())
        return "".join(parts)


@dataclass(frozen=True)
class SentenceStretch:
    """Directional stretch decomposition between two Prism-12 clauses."""
    directional_angle_deg: float       # angle in 36-dim [Subj|Pred|Obj] space
    bag_angle_deg: float               # angle if you ignored word order (shows why order matters!)
    role_swap_detected: bool
    subject_angle_deg: float
    predicate_angle_deg: float
    object_angle_deg: float
    polarity_flip: bool
    axis_mismatch: bool


def _vec_from_weights(weights: Mapping[str, float]) -> np.ndarray:
    v = np.zeros(12, dtype=np.float64)
    for k, w in weights.items():
        v[BASE_INDEX[k]] = w
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _angle_deg(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> float:
    va = np.asarray(a, dtype=np.float64)
    vb = np.asarray(b, dtype=np.float64)
    na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
    if na < 1e-12 and nb < 1e-12:
        return 0.0
    if na < 1e-12 or nb < 1e-12:
        return 90.0
    cos_v = max(-1.0, min(1.0, float(np.dot(va, vb) / (na * nb))))
    return round(math.degrees(math.acos(cos_v)), 1)


class PrismGrammar:
    """Tier-1 Novice -> Tier-2 Systems multilingual Prism-12 sentence encoder, realizer, and parser."""

    def __init__(self, max_tier: int = 2) -> None:
        self.max_tier = max_tier
        self.entries = [row for row in CURRICULUM_LEXICON if row[1] <= max_tier]
        self.by_id = {row[0]: row for row in self.entries}
        self.vecs = {row[0]: _vec_from_weights(row[3]) for row in self.entries}
        # word -> (concept_id, lang, pos_role)
        self.lookup: dict[str, dict[str, tuple[str, str]]] = {l: {} for l in ("en", "es", "fr", "ja")}
        for cid, _tier, pos, _w, langs in self.entries:
            for lang, forms in langs.items():
                for f in forms:
                    self.lookup[lang][f.lower()] = (cid, pos)

    def _detect_lang(self, tokens: Sequence[str], hint: str | None = None) -> str:
        if hint in self.lookup:
            return hint
        best_l, best_n = "en", -1
        for lang, lmap in self.lookup.items():
            hits = sum(1 for t in tokens if t in lmap)
            if hits > best_n:
                best_l, best_n = lang, hits
        return best_l

    def _make_node(self, role: str, cids: Sequence[str], lang: str) -> PhraseNode:
        v = np.zeros(12, dtype=np.float64)
        for cid in cids:
            v += self.vecs[cid]
        n = np.linalg.norm(v)
        if n > 1e-12:
            v /= n
        surf = "+".join(self.by_id[c][4][lang][0] for c in cids[:2]) if cids else ""
        return PhraseNode(role=role, vector=tuple(round(float(x), 4) for x in v), concepts=tuple(cids), surface=surf)

    def encode_clause(self, text: str, *, lang: str | None = None, scale: int = 2) -> PrismClause:
        """Encode one sentence in EN, ES, FR, or JA into a directed SVO Prism-12 clause.

        Handles both SVO word order (EN/ES/FR: Subject Verb Object) and SOV word order
        (JA: Subject Object Verb — e.g. 'watashi pan taberu' -> Subject=self, Pred=eat, Obj=bread!).
        """
        raw = [t.lower() for t in _TOKEN_RX.findall(text)]
        chosen_lang = self._detect_lang(raw, hint=lang)
        lmap = self.lookup[chosen_lang]

        negated = any(t in _NEG_WORDS for t in raw)
        tagged: list[tuple[str, str, int]] = []  # (cid, pos, idx)
        for idx, tok in enumerate(raw):
            hit = lmap.get(tok)
            if hit:
                tagged.append((hit[0], hit[1], idx))

        # Partition around the main predicate verb (handles SVO and Japanese SOV!)
        verb_positions = [i for i, (_cid, pos, _ti) in enumerate(tagged) if pos == "V"]
        subj_cids: list[str] = []
        pred_cids: list[str] = []
        obj_cids: list[str] = []
        ctx_cids: list[str] = []

        if verb_positions:
            vpos = verb_positions[0]
            pred_cids = [tagged[vpos][0]]
            before = tagged[:vpos]
            after = tagged[vpos + 1:]
            if chosen_lang == "ja" and not after and len(before) >= 2:
                # Japanese SOV: first noun phrase = Subject, remaining before-verb = Object
                subj_cids = [before[0][0]]
                obj_cids = [c for c, _p, _i in before[1:]]
            else:
                subj_cids = [c for c, _p, _i in before]
                # Split object vs trailing context if there are >2 post-verb concepts
                if len(after) > 2:
                    obj_cids = [c for c, _p, _i in after[:2]]
                    ctx_cids = [c for c, _p, _i in after[2:]]
                else:
                    obj_cids = [c for c, _p, _i in after]
        else:
            # Nominal/verbless clause: first half Subject, second half Object, implicit `have/is`
            mid = max(1, len(tagged) // 2)
            subj_cids = [c for c, _p, _i in tagged[:mid]]
            obj_cids = [c for c, _p, _i in tagged[mid:]]
            pred_cids = ["v_have"]

        # Axis & mode
        all_cids = set(subj_cids + pred_cids + obj_cids + ctx_cids)
        if "n_struct" in all_cids or "n_node" in all_cids:
            axis = "@graph"
        elif "n_time" in all_cids:
            axis = "@time"
        elif "n_prism" in all_cids or "n_token" in all_cids:
            axis = "@tok"
        else:
            axis = "@event"

        mode = "-bnd" if (negated or "v_stop" in pred_cids) else ("+gen" if "v_make" in pred_cids or "v_split" in pred_cids else "=spec")

        return PrismClause(
            subject=self._make_node("SUBJ", subj_cids, chosen_lang),
            predicate=self._make_node("PRED", pred_cids, chosen_lang),
            obj=self._make_node("OBJ", obj_cids, chosen_lang),
            context=self._make_node("CTX", ctx_cids, chosen_lang) if ctx_cids else None,
            axis=axis,
            scale=scale,
            mode=mode,
            negated=negated,
            source_lang=chosen_lang,
        )

    def encode_tree(self, text: str, *, lang: str | None = None, scale: int = 2) -> PrismTree:
        """Encode a multi-clause sentence into a linked Prism-12 compositional tree."""
        pieces = [p.strip() for p in _CLAUSE_SPLIT_RX.split(text) if p.strip()]
        clauses = tuple(self.encode_clause(p, lang=lang, scale=scale) for p in pieces)
        links: list[str] = []
        low = text.lower()
        for _ in range(max(0, len(clauses) - 1)):
            if "but" in low or "whereas" in low or "|/" in low:
                links.append("|/")
            elif "so" in low or "=>" in low:
                links.append("=>")
            elif "then" in low or "->" in low:
                links.append("->")
            else:
                links.append("&")
        return PrismTree(clauses=clauses, links=tuple(links))

    def _nearest_word(self, vec: Sequence[float], pos_filter: str | None, target_lang: str) -> str:
        v = np.asarray(vec, dtype=np.float64)
        if np.linalg.norm(v) < 1e-12:
            return ""
        best_w, best_s = "", -2.0
        for cid, _tier, pos, _w, langs in self.entries:
            if pos_filter and pos != pos_filter:
                continue
            s = float(np.dot(self.vecs[cid], v))
            if s > best_s:
                best_s = s
                best_w = langs[target_lang][0]
        return best_w

    def realize_clause(self, clause: PrismClause, *, target_lang: str = "en") -> str:
        """Project a Prism-12 directional clause into readable Novice/Core EN, ES, FR, or JA!"""
        s_w = self._nearest_word(clause.subject.vector, "N", target_lang) or self._nearest_word(clause.subject.vector, None, target_lang)
        p_w = self._nearest_word(clause.predicate.vector, "V", target_lang)
        o_w = self._nearest_word(clause.obj.vector, "N", target_lang) or self._nearest_word(clause.obj.vector, None, target_lang)
        c_w = self._nearest_word(clause.context.vector, None, target_lang) if clause.context else ""

        if target_lang == "ja":
            # Japanese SOV realization!
            neg = " nai" if clause.negated else ""
            parts = [x for x in (s_w, o_w, c_w, p_w + neg) if x]
            return " ".join(parts)
        neg_map = {"en": "not ", "es": "no ", "fr": "ne "}
        neg = neg_map.get(target_lang, "not ") if clause.negated else ""
        tail = f" ({c_w})" if c_w else ""
        return " ".join(x for x in (s_w, f"{neg}{p_w}".strip(), o_w) if x) + tail

    def parse_wire(self, wire: str) -> PrismClause:
        """Parse a canonical `P12` single-clause wire string back into a `PrismClause`."""
        m = re.match(
            r"^\(([^)]+)\)\s*--\[(!?)([^\]]+)\]-->\s*\(([^)]+)\)(?:\s*::\s*\(([^)]+)\))?$",
            wire.strip(),
        )
        if not m:
            raise ValueError(f"Invalid Prism-12 clause wire syntax: {wire!r}")
        s_raw, neg_s, p_raw, o_raw, c_raw = m.groups()

        def parse_slot(raw: str, default_role: str) -> PhraseNode:
            body, _, lbl = raw.partition("/")
            role, _, rest = body.partition(":")
            if not rest:
                rest, role = body, default_role
            v = np.zeros(12, dtype=np.float64)
            for k, val in re.findall(r"([A-Z]{3}):([+-]?\d+(?:\.\d+)?)", rest):
                if k in BASE_INDEX:
                    v[BASE_INDEX[k]] = float(val)
            n = np.linalg.norm(v)
            if n > 1e-12:
                v /= n
            return PhraseNode(role=role.strip(), vector=tuple(round(float(x), 4) for x in v), concepts=(), surface=lbl.strip())

        ax_m = re.search(r"(@[a-z]+)", p_raw)
        sc_m = re.search(r"~(\d)", p_raw)
        md_m = re.search(r"([+=-][a-z]+)", p_raw)
        axis = ax_m.group(1) if ax_m else "@event"
        scale = int(sc_m.group(1)) if sc_m else 2
        mode = md_m.group(1) if md_m else "=spec"
        p_clean = re.sub(r"\s*@[a-z]+|\s*~\d|\s*[+=-][a-z]+", "", p_raw).strip()
        p_node = parse_slot("PRED:" + p_clean, "PRED")
        return PrismClause(
            subject=parse_slot(s_raw, "SUBJ"),
            predicate=p_node,
            obj=parse_slot(o_raw, "OBJ"),
            context=parse_slot(c_raw, "CTX") if c_raw else None,
            axis=axis,
            scale=scale,
            mode=mode,
            negated=bool(neg_s),
            source_lang="p12",
        )

    def compare_clauses(self, a: PrismClause, b: PrismClause) -> SentenceStretch:
        """Measure directional sentence stretch vs orderless bag-of-words angle."""
        dir_ang = _angle_deg(a.role_bound_vector(), b.role_bound_vector())
        bag_a = np.array(a.subject.vector) + np.array(a.predicate.vector) + np.array(a.obj.vector)
        bag_b = np.array(b.subject.vector) + np.array(b.predicate.vector) + np.array(b.obj.vector)
        bag_ang = _angle_deg(bag_a, bag_b)

        s_ang = _angle_deg(a.subject.vector, b.subject.vector)
        p_ang = _angle_deg(a.predicate.vector, b.predicate.vector)
        o_ang = _angle_deg(a.obj.vector, b.obj.vector)

        # Role swap: A's Subject matches B's Object AND A's Object matches B's Subject!
        cross_so = _angle_deg(a.subject.vector, b.obj.vector)
        cross_os = _angle_deg(a.obj.vector, b.subject.vector)
        role_swap = (s_ang > 25.0 and o_ang > 25.0 and cross_so < 15.0 and cross_os < 15.0)

        return SentenceStretch(
            directional_angle_deg=dir_ang,
            bag_angle_deg=bag_ang,
            role_swap_detected=role_swap,
            subject_angle_deg=s_ang,
            predicate_angle_deg=p_ang,
            object_angle_deg=o_ang,
            polarity_flip=(a.negated != b.negated or (a.mode == "+gen" and b.mode == "-bnd") or (a.mode == "-bnd" and b.mode == "+gen")),
            axis_mismatch=(a.axis != b.axis),
        )
