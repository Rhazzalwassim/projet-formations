"""Extensions : parcours ordonné par prérequis, filtrage collaboratif et gestion des avis."""
import pytest

from app.models import Formation, Selection, Utilisateur
from app.database import SessionLocal
from app.services.collaboratif import affinites
from app.services.evaluation import charger_catalogue
from app.services.parcours import construire_parcours
from app.services.recommender import MoteurRecommandation, ProfilDonnee, normaliser
from tests.conftest import PROFIL_DATA, creer_compte, entetes
from tests.test_unitaires import formation


def _titres(p):
    return [e.formation.titre for e in p.etapes]


def _reco(client, h, **corps):
    return client.post("/api/v1/recommandations", headers=h, json=corps).json()["data"]


# ---------- Parcours : algorithme ----------
@pytest.mark.parametrize("acquises", [set(), {"python", "sql"}], ids=["debutant", "python-sql"])
def test_ordre_toujours_valide(acquises):
    """Pour chaque formation du catalogue : prérequis acquis avant chaque étape, sans doublon, objectif en dernier."""
    catalogue = charger_catalogue()
    for objectif in catalogue:
        p = construire_parcours(objectif, catalogue, acquises)
        connues = set(acquises)
        for e in p.etapes:
            assert {normaliser(x) for x in e.formation.prerequis} <= connues, (objectif.titre, e.formation.titre)
            connues |= {normaliser(c) for c in e.formation.competences}
        assert len(set(_titres(p))) == len(p.etapes) and p.etapes[-1].formation.id == objectif.id
        assert p.prerequis_non_couverts == []


def test_parcours_deep_learning_depuis_zero():
    cat = charger_catalogue()
    cible = next(f for f in cat if f.titre.startswith("Deep Learning"))
    assert _titres(construire_parcours(cible, cat, set())) == [
        "Initiation à Python", "Statistiques pour la data science", "Machine Learning : les fondamentaux",
        "Deep Learning avec TensorFlow et Keras"]


def test_parcours_cycle_et_prerequis_introuvable():
    a = formation(1, titre="A", prerequis=["b"], competences=["a"])
    b = formation(2, titre="B", prerequis=["a"], competences=["b"])
    p = construire_parcours(a, [a, b], set())  # A exige B, qui exige A
    assert _titres(p) == ["B", "A"] and p.prerequis_non_couverts == ["a"]
    c = formation(3, prerequis=["alchimie"])
    assert construire_parcours(c, [c], set()).prerequis_non_couverts == ["alchimie"]


# ---------- Parcours : API ----------
def test_parcours_api(client, catalogue, etudiant, gestionnaire):
    url = "/api/v1/parcours"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=gestionnaire).status_code == 403
    assert client.get(url, headers=etudiant).status_code == 404  # pas de profil
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    p = client.get(url, headers=etudiant).json()["data"]  # choix automatique
    assert len(p["etapes"]) >= 2 and p["etapes"][-1]["objectif"] is True
    assert p["duree_totale_heures"] == sum(e["formation"]["duree_heures"] for e in p["etapes"])
    assert p["semaines_estimees"] == -(-p["duree_totale_heures"] // PROFIL_DATA["disponibilite"])
    assert client.get(f"{url}?formation_id=9999", headers=etudiant).status_code == 404
    assert client.get(f"{url}?formation_id=abc", headers=etudiant).status_code == 422


def test_parcours_quota(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    assert [client.get("/api/v1/parcours", headers=etudiant).status_code for _ in range(6)] == [200] * 5 + [429]


def test_formation_suivie_compte_comme_prerequis(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    reco = _reco(client, etudiant)
    ml = next(i for i in reco["items"] if i["formation"]["titre"].startswith("Machine Learning"))["formation"]["id"]
    with SessionLocal() as db:
        cible = db.query(Formation).filter(Formation.titre.like("Deep Learning%")).one().id
    url = f"/api/v1/parcours?formation_id={cible}"
    assert len(client.get(url, headers=etudiant).json()["data"]["etapes"]) == 2
    client.post("/api/v1/feedback", headers=etudiant,
                json={"recommandation_id": reco["id"], "formation_id": ml, "type": "deja_suivi"})
    assert len(client.get(url, headers=etudiant).json()["data"]["etapes"]) == 1


# ---------- Filtrage collaboratif ----------
def test_affinites():
    inter = {1: {10: 1.0}, 2: {10: 1.0, 11: 1.0}, 3: {10: -1.0, 12: 1.0}, 4: {13: 1.0}}
    a = affinites(1, inter)
    assert set(a) == {11}  # ni l'étudiant aux goûts opposés (3), ni celui sans point commun (4)
    assert 0 < a[11] < 1
    assert affinites(99, inter) == {}  # démarrage à froid


def test_hybride_ajoute_un_bonus_explique():
    p = ProfilDonnee(competences=["python"])
    cours = [formation(1), formation(2)]
    m = MoteurRecommandation()
    avant = {i.formation.id: i.score for i in m.recommander(p, cours).items}
    apres = m.recommander(p, cours, affinites={2: 0.5}).items
    assert apres[0].formation.id == 2 and apres[0].score == pytest.approx(avant[2] + 0.05)
    assert any("étudiants aux choix proches" in r for r in apres[0].explication["raisons"])


def test_hybride_de_bout_en_bout(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    avant = _reco(client, etudiant, k=20)
    assert all(i["explication"]["details_score"]["collaboratif"] == 0 for i in avant["items"])
    commune, autre = (i["formation"]["id"] for i in avant["items"][:2])
    client.post("/api/v1/selections", headers=etudiant, json={"formation_id": commune})
    voisin = entetes(client, creer_compte())
    for fid in (commune, autre):
        client.post("/api/v1/selections", headers=voisin, json={"formation_id": fid})
    item = next(i for i in _reco(client, etudiant, k=20)["items"] if i["formation"]["id"] == autre)
    assert item["explication"]["details_score"]["collaboratif"] > 0


# ---------- Avis ----------
def test_consulter_et_annuler_ses_avis(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    reco = _reco(client, etudiant)
    fid = reco["items"][0]["formation"]["id"]
    client.post("/api/v1/feedback", headers=etudiant,
                json={"recommandation_id": reco["id"], "formation_id": fid, "type": "deja_suivi"})
    assert fid not in [i["formation"]["id"] for i in _reco(client, etudiant)["items"]]
    avis = client.get("/api/v1/feedback?type=deja_suivi", headers=etudiant).json()["data"]
    assert [a["formation"]["id"] for a in avis] == [fid]
    assert client.get("/api/v1/feedback?type=utile", headers=etudiant).json()["data"] == []

    autre = entetes(client, creer_compte())
    url = f"/api/v1/feedback/{avis[0]['id']}"
    assert client.get("/api/v1/feedback", headers=autre).json()["data"] == []
    assert client.delete(url, headers=autre).status_code == 403
    assert client.delete(url, headers=etudiant).status_code == 204
    assert client.delete(url, headers=etudiant).status_code == 404
    assert fid in [i["formation"]["id"] for i in _reco(client, etudiant)["items"]]


def test_etudiants_fictifs_du_seed(client, catalogue):
    from seed import CHOIX_FICTIFS, creer_etudiants_fictifs

    with SessionLocal() as db:
        assert creer_etudiants_fictifs(db) == len(CHOIX_FICTIFS)
        assert db.query(Selection).count() == sum(map(len, CHOIX_FICTIFS))  # tous les titres existent
        assert creer_etudiants_fictifs(db) == 0  # relançable sans doublon
        assert db.query(Utilisateur).filter(Utilisateur.role != "etudiant").count() == 0
