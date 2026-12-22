"""Tests unitaires : prétraitement, critères du score et métriques, sans passer par l'API."""
import pytest

from app.schemas import FormationIn, Parametres, ProfilIn
from app.services.catalogue import ErreurCSV, _liste, lire_csv
from app.services.evaluation import charger_catalogue, ndcg
from app.services.recommender import FormationDonnee, MoteurIndisponible, MoteurRecommandation, ProfilDonnee, normaliser


def formation(id=1, **champs) -> FormationDonnee:
    base = dict(titre=f"Cours {id}", description="Apprendre python", prerequis=[], competences=["python"],
                niveau="debutant", duree_heures=20, domaine="programmation", modalite="en_ligne")
    return FormationDonnee(id=id, **{**base, **champs})


# ---------- Prétraitement ----------
@pytest.mark.parametrize("brut, attendu", [
    ("Développement  WEB", "developpement web"), ("l'IA", "l ia"), ("  ", ""), ("ÉÀÇ", "eac"),
])
def test_normaliser(brut, attendu):
    assert normaliser(brut) == attendu


def test_listes_nettoyees_et_dedoublonnees():
    assert ProfilIn(competences=[" Python ", "python", "", "SQL"]).competences == ["python", "sql"]
    with pytest.raises(ValueError):
        ProfilIn(competences=["x" * 61])
    assert ProfilIn(competences=["x" * 60]).competences  # valeur limite acceptée


def test_liste_csv():
    assert _liste("python| sql ||") == ["python", "sql"]
    assert _liste(None) == []


def test_lire_csv_bom_et_colonnes_manquantes():
    entete = "titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite"
    assert lire_csv(("\ufeff" + entete + "\nA,B,,c,debutant,1,d,en_ligne\n").encode())[0]["titre"] == "A"
    with pytest.raises(ErreurCSV, match="modalite"):
        lire_csv(entete.replace(",modalite", "").encode())
    with pytest.raises(ErreurCSV, match="UTF-8"):
        lire_csv("é".encode("latin-1"))


@pytest.mark.parametrize("duree, valide", [(0, False), (1, True), (1000, True), (1001, False)])
def test_duree_valeurs_limites(duree, valide):
    donnees = dict(titre="Cours", description="Description valide", competences=["x"], niveau="debutant",
                   duree_heures=duree, domaine="data", modalite="en_ligne")
    if valide:
        assert FormationIn(**donnees).duree_heures == duree
    else:
        with pytest.raises(ValueError):
            FormationIn(**donnees)


# ---------- Critères du score ----------
@pytest.mark.parametrize("profil, cours, attendu", [
    ("debutant", "debutant", 1.0), ("debutant", "intermediaire", 0.6), ("avance", "intermediaire", 0.3),
    ("debutant", "avance", 0.0), ("avance", "debutant", 0.0),
])
def test_score_niveau(profil, cours, attendu):
    assert MoteurRecommandation.score_niveau(ProfilDonnee(niveau=profil), formation(niveau=cours)) == attendu


@pytest.mark.parametrize("dispo, duree, attendu", [(0, 500, 0.0), (5, 60, 0.0), (5, 90, 0.5), (5, 120, 1.0), (1, 900, 1.0)])
def test_penalite_duree(dispo, duree, attendu):
    p = ProfilDonnee(disponibilite=dispo)
    assert MoteurRecommandation.penalite_duree(p, formation(duree_heures=duree)) == pytest.approx(attendu)


def test_profil_incomplet():
    assert ProfilDonnee(objectifs="   ").est_incomplet()
    assert not ProfilDonnee(interets=["data"]).est_incomplet()


def test_score_egal_a_la_formule_documentee():
    p = ProfilDonnee(niveau="debutant", competences=["python"], interets=["programmation"], disponibilite=5)
    d = (item := MoteurRecommandation().recommander(p, [formation(prerequis=["python", "sql"])]).items[0]).explication["details_score"]
    attendu = 0.55 * d["similarite"] + 0.15 * d["niveau"] + 0.15 * d["prerequis"] + 0.15 * d["domaine"]
    assert item.score == pytest.approx(attendu, abs=0.001)
    assert item.explication["competences_communes"] == ["python"]
    assert item.explication["prerequis_manquants"] == ["sql"]


def test_poids_et_seuil_personnalises():
    p = ProfilDonnee(competences=["python"])
    seulement_niveau = {"similarite": 0, "niveau": 1, "prerequis": 0, "domaine": 0, "duree": 0}
    assert MoteurRecommandation().recommander(p, [formation()], poids=seulement_niveau).items[0].score == 1
    assert MoteurRecommandation().recommander(p, [formation()], seuil=1.0).items == []


def test_repli_place_en_dernier_une_formation_jugee_non_pertinente():
    res = MoteurRecommandation().recommander(ProfilDonnee(), [formation(1), formation(2)], feedbacks={1: "non_pertinent"})
    assert res.mode == "repli" and [i.formation.id for i in res.items] == [2, 1]


# ---------- Service IA sur le catalogue de démonstration ----------
def test_objectif_ambigu_propose_plusieurs_domaines():
    """« réseaux » peut désigner l'informatique ou les réseaux de neurones : aucun sens n'est imposé."""
    res = MoteurRecommandation().recommander(ProfilDonnee(objectifs="travailler sur les réseaux"), charger_catalogue(), k=5)
    assert len({i.formation.domaine for i in res.items}) >= 2
    assert all(i.score < 0.6 for i in res.items)  # un profil vague n'obtient pas de score élevé


@pytest.mark.parametrize("texte", ["!!! ???", "12", "的 学习", "le la les de"])
def test_entree_non_exploitable(texte):
    assert MoteurRecommandation().recommander(ProfilDonnee(objectifs=texte), charger_catalogue()).items == []


def test_modele_absent(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # simule un paquet non installé
    with pytest.raises(MoteurIndisponible):
        MoteurRecommandation("embeddings").recommander(ProfilDonnee(competences=["python"]), [formation()])


# ---------- Métriques et paramètres ----------
def test_ndcg():
    assert ndcg(["a", "b"], {"a", "b"}, 2) == 1
    assert ndcg(["x", "a"], {"a"}, 2) == pytest.approx(0.6309, abs=1e-3)
    assert ndcg(["x"], {"a"}, 1) == 0


def test_parametres_somme_des_poids():
    assert Parametres().poids_similarite == 0.55
    with pytest.raises(ValueError, match="totaliser 1"):
        Parametres(poids_similarite=0.9)
