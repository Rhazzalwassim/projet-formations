"""Moteur de recommandation de formations (contenu + règles + feedback + filtrage collaboratif).

Principe :
1. Chaque formation est représentée par un texte (titre, description, compétences, domaine).
2. Le profil est représenté par un texte (compétences, intérêts, objectifs).
3. Les textes sont vectorisés (TF-IDF par défaut, embeddings en option) et comparés par
   similarité cosinus.
4. Le score final combine la similarité et des critères interprétables :
       score = 0.55·similarité + 0.15·niveau + 0.15·prérequis + 0.15·domaine
               − 0.10·pénalité_durée + 0.10·affinité_collaborative + ajustement_feedback
5. Le feedback de l'étudiant ajuste le classement :
   « déjà suivi » → formation exclue ; « non pertinent » → forte pénalité ;
   « utile » → léger bonus pour les formations du même domaine.
6. Approche hybride : les choix des étudiants proches ajoutent un bonus (voir collaboratif.py).
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

NIVEAUX = {"debutant": 0, "intermediaire": 1, "avance": 2}
POIDS = {"similarite": 0.55, "niveau": 0.15, "prerequis": 0.15, "domaine": 0.15, "duree": 0.10, "collaboratif": 0.10}

MOTS_VIDES = [
    "le", "la", "les", "un", "une", "des", "de", "du", "et", "en", "au", "aux", "a", "pour", "par",
    "sur", "dans", "avec", "son", "sa", "ses", "ce", "cette", "ces", "qui", "que", "est", "sont",
    "je", "veux", "devenir", "souhaite", "mon", "ma", "mes", "plus", "etre", "faire", "comment",
    "votre", "vos", "nous", "vous", "il", "elle", "ou", "ne", "pas", "se", "d", "l",
]


def normaliser(texte: str) -> str:
    """Minuscules, suppression des accents et des espaces multiples."""
    texte = unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode("ascii")
    return " ".join(texte.lower().replace("'", " ").split())


class MoteurIndisponible(RuntimeError):
    """Le service intelligent ne peut pas répondre (traduit en 503 par l'API)."""


@dataclass
class FormationDonnee:
    id: int
    titre: str
    description: str
    prerequis: list[str]
    competences: list[str]
    niveau: str
    duree_heures: int
    domaine: str
    modalite: str


@dataclass
class ProfilDonnee:
    niveau: str = "debutant"
    competences: list[str] = field(default_factory=list)
    interets: list[str] = field(default_factory=list)
    objectifs: str = ""
    disponibilite: int = 0

    def est_incomplet(self) -> bool:
        return not self.competences and not self.interets and not self.objectifs.strip()


@dataclass
class ResultatItem:
    formation: FormationDonnee
    score: float
    explication: dict


@dataclass
class Resultat:
    mode: str  # "contenu" ou "repli"
    message: str
    items: list[ResultatItem]
    competences_inconnues: list[str]


class MoteurRecommandation:
    def __init__(self, moteur: str = "tfidf", seuil: float = 0.05):
        self.moteur = moteur
        self.seuil = seuil
        self._modele_embeddings = None

    # ---------- représentation texte ----------
    @staticmethod
    def texte_formation(f: FormationDonnee) -> str:
        comp = " ".join(f.competences)
        return normaliser(f"{f.titre} {f.titre} {f.description} {comp} {comp} {f.domaine}")

    @staticmethod
    def texte_profil(p: ProfilDonnee) -> str:
        comp = " ".join(p.competences)
        return normaliser(f"{comp} {comp} {' '.join(p.interets)} {p.objectifs}")

    # ---------- similarité ----------
    def similarites(self, profil: ProfilDonnee, formations: list[FormationDonnee]) -> np.ndarray:
        docs = [self.texte_formation(f) for f in formations]
        requete = self.texte_profil(profil)
        if self.moteur == "embeddings":
            if self._modele_embeddings is None:
                try:
                    from sentence_transformers import SentenceTransformer  # import optionnel

                    self._modele_embeddings = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
                except (ImportError, OSError) as e:
                    raise MoteurIndisponible(
                        "Service de recommandation indisponible : le modèle d'embeddings n'a pas pu être chargé"
                    ) from e
            vecs = self._modele_embeddings.encode(docs + [requete], normalize_embeddings=True)
            return np.clip(vecs[:-1] @ vecs[-1], 0, 1)
        vectoriseur = TfidfVectorizer(stop_words=MOTS_VIDES, ngram_range=(1, 2), sublinear_tf=True)
        matrice = vectoriseur.fit_transform(docs + [requete])
        return cosine_similarity(matrice[-1], matrice[:-1]).ravel()

    # ---------- critères ----------
    @staticmethod
    def score_niveau(profil: ProfilDonnee, f: FormationDonnee) -> float:
        ecart = NIVEAUX.get(f.niveau, 0) - NIVEAUX.get(profil.niveau, 0)
        return {0: 1.0, 1: 0.6, -1: 0.3}.get(ecart, 0.0)

    @staticmethod
    def penalite_duree(profil: ProfilDonnee, f: FormationDonnee) -> float:
        if profil.disponibilite <= 0:
            return 0.0
        semaines = f.duree_heures / profil.disponibilite
        return float(min(1.0, max(0.0, (semaines - 12) / 12)))

    # ---------- recommandation ----------
    def recommander(
        self,
        profil: ProfilDonnee,
        formations: list[FormationDonnee],
        k: int = 5,
        feedbacks: dict[int, str] | None = None,
        popularite: dict[int, int] | None = None,
        poids: dict[str, float] | None = None,
        seuil: float | None = None,
        acquises: set[str] | None = None,
        affinites: dict[int, float] | None = None,
    ) -> Resultat:
        """`acquises` : compétences (normalisées) des formations déjà suivies, comptées pour les prérequis.
        `affinites` : intérêt estimé par le filtrage collaboratif, de 0 à 1 par formation."""
        affinites = affinites or {}
        poids = poids or POIDS
        seuil = self.seuil if seuil is None else seuil
        feedbacks = feedbacks or {}
        popularite = popularite or {}
        vocabulaire = {normaliser(c) for f in formations for c in f.competences + f.prerequis}
        comp_profil = {normaliser(c) for c in profil.competences}
        maitrisees = comp_profil | (acquises or set())
        inconnues = sorted(c for c in profil.competences if normaliser(c) not in vocabulaire)

        candidates = [f for f in formations if feedbacks.get(f.id) != "deja_suivi"]
        if not candidates:
            return Resultat("contenu", "Aucune formation disponible pour ce profil.", [], inconnues)

        # Stratégie de repli : profil vide → formations débutant les plus appréciées
        if profil.est_incomplet():
            tri = sorted(
                candidates,
                key=lambda f: (feedbacks.get(f.id) == "non_pertinent", f.niveau != "debutant",
                               -popularite.get(f.id, 0), f.duree_heures),
            )[:k]
            items = [
                ResultatItem(f, 0.0, {
                    "competences_communes": [],
                    "prerequis_manquants": list(f.prerequis),
                    "raisons": ["Profil incomplet : formation d'initiation proposée par défaut"],
                    "details_score": {},
                })
                for f in tri
            ]
            return Resultat(
                "repli",
                "Votre profil est incomplet : complétez vos compétences, intérêts et objectifs "
                "pour obtenir des recommandations personnalisées.",
                items, inconnues,
            )

        sims = self.similarites(profil, candidates)
        domaines_utiles = {
            f.domaine for f in formations if feedbacks.get(f.id) == "utile"
        }
        interets = {normaliser(i) for i in profil.interets}
        objectifs = normaliser(profil.objectifs)

        resultats: list[ResultatItem] = []
        for f, sim in zip(candidates, sims):
            domaine_n = normaliser(f.domaine)
            s_dom = 1.0 if (domaine_n in interets or (domaine_n and domaine_n in objectifs)) else 0.0
            if sim < seuil and s_dom == 0.0:
                continue  # aucune correspondance réelle : on ne force pas la recommandation

            comp_f = [c for c in f.competences if normaliser(c) in comp_profil]
            prereq_manquants = [p for p in f.prerequis if normaliser(p) not in maitrisees]
            s_prereq = 1.0 if not f.prerequis else 1 - len(prereq_manquants) / len(f.prerequis)
            s_niv = self.score_niveau(profil, f)
            pen = self.penalite_duree(profil, f)
            s_collab = affinites.get(f.id, 0.0)

            ajustement = 0.0
            if feedbacks.get(f.id) == "non_pertinent":
                ajustement -= 0.30
            elif f.domaine in domaines_utiles:
                ajustement += 0.05

            score = (
                poids["similarite"] * float(sim) + poids["niveau"] * s_niv
                + poids["prerequis"] * s_prereq + poids["domaine"] * s_dom
                - poids["duree"] * pen + poids.get("collaboratif", 0) * s_collab + ajustement
            )
            score = float(np.clip(score, 0, 1))

            raisons = []
            if comp_f:
                raisons.append(f"Mobilise vos compétences : {', '.join(comp_f[:4])}")
            if s_dom:
                raisons.append(f"Correspond à votre intérêt pour le domaine « {f.domaine} »")
            if s_niv == 1.0:
                raisons.append("Niveau adapté à votre profil")
            elif s_niv == 0.6:
                raisons.append("Niveau légèrement supérieur : bonne progression")
            elif s_niv == 0.0:
                raisons.append("Attention : écart de niveau important")
            if prereq_manquants:
                raisons.append(f"Prérequis à renforcer : {', '.join(prereq_manquants)}")
            elif f.prerequis:
                raisons.append("Vous possédez tous les prérequis")
            if pen > 0:
                raisons.append("Durée longue par rapport à votre disponibilité")
            if s_collab > 0 and poids.get("collaboratif", 0) > 0:
                raisons.append("Appréciée par des étudiants aux choix proches des vôtres")
            if ajustement < 0:
                raisons.append("Rétrogradée : vous l'avez jugée non pertinente")
            elif ajustement > 0:
                raisons.append("Domaine que vous avez jugé utile")

            resultats.append(ResultatItem(f, score, {
                "competences_communes": comp_f,
                "prerequis_manquants": prereq_manquants,
                "raisons": raisons,
                "details_score": {
                    "similarite": round(float(sim), 3), "niveau": s_niv, "prerequis": round(s_prereq, 3),
                    "domaine": s_dom, "penalite_duree": round(pen, 3), "collaboratif": s_collab,
                    "ajustement_feedback": ajustement,
                },
            }))

        resultats.sort(key=lambda r: r.score, reverse=True)
        resultats = resultats[:k]
        message = (
            f"{len(resultats)} formation(s) recommandée(s)." if resultats
            else "Aucune formation ne correspond à votre profil. Essayez d'élargir vos intérêts ou vos compétences."
        )
        return Resultat("contenu", message, resultats, inconnues)
