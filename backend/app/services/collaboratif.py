"""Filtrage collaboratif : complète la similarité de contenu par les choix d'étudiants aux goûts proches.

Chaque étudiant est un vecteur d'interactions (avis et sélections). La proximité entre deux étudiants est le
cosinus de leurs vecteurs. Seuls des scores agrégés sortent d'ici : aucune identité n'est exposée.
"""
import math

VALEURS = {"utile": 1.0, "deja_suivi": 0.5, "non_pertinent": -1.0}
VALEUR_SELECTION = 1.0

Interactions = dict[int, dict[int, float]]  # étudiant → formation → intérêt


def _cosinus(a: dict[int, float], b: dict[int, float]) -> float:
    produit = sum(v * b[f] for f, v in a.items() if f in b)
    normes = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return produit / normes if normes else 0.0


def affinites(utilisateur_id: int, interactions: Interactions) -> dict[int, float]:
    """Intérêt estimé (0 à 1) des formations que l'étudiant n'a pas encore évaluées ni choisies.
    Vide pour un étudiant sans historique : le classement repose alors sur le contenu seul."""
    siennes = interactions.get(utilisateur_id, {})
    voisins = [(s, inter) for uid, inter in interactions.items()
               if uid != utilisateur_id and (s := _cosinus(siennes, inter)) > 0]
    # Le « + 1 » réduit l'estimation quand peu d'étudiants proches sont disponibles
    total = sum(s for s, _ in voisins) + 1
    sommes: dict[int, float] = {}
    for s, inter in voisins:
        for formation_id, valeur in inter.items():
            if formation_id not in siennes:
                sommes[formation_id] = sommes.get(formation_id, 0) + s * valeur
    return {f: round(v / total, 3) for f, v in sommes.items() if v > 0}
