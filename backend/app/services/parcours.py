"""Parcours de formation : plusieurs cours ordonnés selon leurs prérequis, jusqu'à une formation visée.

Principe : pour chaque prérequis que l'étudiant ne maîtrise pas, on choisit une formation du catalogue qui
l'enseigne, puis on traite de la même façon les prérequis de cette formation (parcours en profondeur du graphe
des prérequis). Une formation n'est ajoutée qu'après celles qui la préparent : l'ordre obtenu est topologique.
"""
from dataclasses import dataclass, field

from app.services.recommender import FormationDonnee, normaliser


@dataclass
class Etape:
    formation: FormationDonnee
    prepare: list[str]  # prérequis manquants que cette étape apporte ; vide pour la formation visée


@dataclass
class Parcours:
    etapes: list[Etape] = field(default_factory=list)
    prerequis_non_couverts: list[str] = field(default_factory=list)  # enseignés par aucune formation disponible


def prerequis_manquants(f: FormationDonnee, acquises: set[str]) -> list[str]:
    return [p for p in f.prerequis if normaliser(p) not in acquises]


def construire_parcours(
    objectif: FormationDonnee, catalogue: list[FormationDonnee], acquises: set[str],
    scores: dict[int, float] | None = None,
) -> Parcours:
    """`acquises` : compétences normalisées déjà maîtrisées ; `scores` : proximité de chaque formation au profil."""
    scores = scores or {}
    acquises = set(acquises)
    parcours = Parcours()

    def choisir(competence: str, en_cours: set[int]) -> FormationDonnee | None:
        candidates = []
        for f in catalogue:
            enseignees = [normaliser(c) for c in f.competences]
            exigees = {normaliser(p) for p in f.prerequis}
            # Une formation qui exige elle-même la compétence ne permet pas de l'acquérir
            if f.id not in en_cours and competence in enseignees and competence not in exigees:
                # Compétence principale d'abord, puis le moins de prérequis à rattraper, le profil et la durée
                candidates.append((enseignees.index(competence), len(prerequis_manquants(f, acquises)),
                                   -scores.get(f.id, 0), f.duree_heures, f.id, f))
        return min(candidates)[-1] if candidates else None

    def ajouter(f: FormationDonnee, prepare: list[str], en_cours: set[int]) -> None:
        en_cours = en_cours | {f.id}  # évite de tourner en rond si deux formations s'exigent mutuellement
        for prerequis in f.prerequis:
            cle = normaliser(prerequis)
            if cle in acquises or prerequis in parcours.prerequis_non_couverts:
                continue
            source = choisir(cle, en_cours)
            if source is None:
                parcours.prerequis_non_couverts.append(prerequis)
                continue
            apport = {normaliser(c) for c in source.competences}
            ajouter(source, [p for p in prerequis_manquants(f, acquises) if normaliser(p) in apport], en_cours)
        parcours.etapes.append(Etape(f, prepare))
        acquises.update(normaliser(c) for c in f.competences)

    ajouter(objectif, [], set())
    return parcours
