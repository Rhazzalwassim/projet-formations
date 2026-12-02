"""Évaluation hors ligne du moteur de recommandation (précision@k, rappel@k, nDCG@k).

Utilisation (depuis le dossier backend) :
    python -m app.services.evaluation               # TF-IDF
    python -m app.services.evaluation --embeddings  # compare aussi avec sentence-transformers
Résultats écrits dans docs/evaluation.json
"""
import json
import math
import sys
import time
from pathlib import Path

from app.services.catalogue import lire_csv, _liste
from app.services.recommender import FormationDonnee, MoteurRecommandation, ProfilDonnee

RACINE = Path(__file__).resolve().parents[3]
K_VALEURS = (3, 5)


def charger_catalogue() -> list[FormationDonnee]:
    lignes = lire_csv((RACINE / "data" / "catalogue_demo.csv").read_bytes())
    return [
        FormationDonnee(id=i, titre=l["titre"], description=l["description"], prerequis=[p.lower() for p in _liste(l["prerequis"])],
                        competences=[c.lower() for c in _liste(l["competences"])], niveau=l["niveau"],
                        duree_heures=int(l["duree_heures"]), domaine=l["domaine"].lower(), modalite=l["modalite"])
        for i, l in enumerate(lignes, start=1)
    ]


def ndcg(recommandes: list[str], pertinentes: set[str], k: int) -> float:
    dcg = sum(1 / math.log2(r + 2) for r, t in enumerate(recommandes[:k]) if t in pertinentes)
    idcg = sum(1 / math.log2(r + 2) for r in range(min(k, len(pertinentes))))
    return dcg / idcg if idcg else 0.0


def evaluer(moteur: MoteurRecommandation, catalogue, verite) -> dict:
    lignes, temps = [], []
    for cas in verite:
        debut = time.perf_counter()
        res = moteur.recommander(ProfilDonnee(**cas["profil"]), catalogue, k=max(K_VALEURS))
        temps.append((time.perf_counter() - debut) * 1000)
        titres = [i.formation.titre for i in res.items]
        pert = set(cas["pertinentes"])
        ligne = {"profil": cas["nom"], "top5": titres}
        for k in K_VALEURS:
            touches = len(set(titres[:k]) & pert)
            ligne[f"precision@{k}"] = round(touches / k, 3)
            ligne[f"rappel@{k}"] = round(touches / len(pert), 3)
            ligne[f"ndcg@{k}"] = round(ndcg(titres, pert, k), 3)
        lignes.append(ligne)
    moyennes = {m: round(sum(l[m] for l in lignes) / len(lignes), 3)
                for m in lignes[0] if "@" in m}
    moyennes["temps_moyen_ms"] = round(sum(temps) / len(temps), 1)
    return {"moyennes": moyennes, "details": lignes}


def main():
    catalogue = charger_catalogue()
    verite = json.loads((RACINE / "data" / "verite_terrain.json").read_text(encoding="utf-8"))
    moteurs = {"tfidf": MoteurRecommandation("tfidf")}
    if "--embeddings" in sys.argv:
        moteurs["embeddings"] = MoteurRecommandation("embeddings")

    resultats = {}
    for nom, moteur in moteurs.items():
        resultats[nom] = evaluer(moteur, catalogue, verite)
        print(f"\n=== Moteur : {nom} ({len(verite)} profils, {len(catalogue)} formations) ===")
        print(f"{'Profil':<28}" + "".join(f"{m:>13}" for m in ("precision@3", "precision@5", "rappel@5", "ndcg@5")))
        for l in resultats[nom]["details"]:
            print(f"{l['profil']:<28}" + "".join(f"{l[m]:>13}" for m in ("precision@3", "precision@5", "rappel@5", "ndcg@5")))
        print("MOYENNE".ljust(28) + "".join(f"{resultats[nom]['moyennes'][m]:>13}" for m in ("precision@3", "precision@5", "rappel@5", "ndcg@5")))
        print(f"Temps moyen par recommandation : {resultats[nom]['moyennes']['temps_moyen_ms']} ms")

    sortie = RACINE / "docs" / "evaluation.json"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRésultats enregistrés dans {sortie}")


if __name__ == "__main__":
    main()
