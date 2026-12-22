"""Profils, recommandations, cas limites, feedback et performance."""
import time

from tests.conftest import PROFIL_DATA


def _reco(client, h, **params):
    return client.post("/api/v1/recommandations", headers=h, json={"k": 5, **params})


# ---------- Profils ----------
def test_profil_creation_puis_mise_a_jour(client, etudiant):
    r = client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    assert r.status_code == 201
    r = client.post("/api/v1/profils", headers=etudiant, json={**PROFIL_DATA, "niveau": "avance"})
    assert r.status_code == 200 and r.json()["data"]["niveau"] == "avance"
    assert client.get("/api/v1/profils/me", headers=etudiant).json()["data"]["niveau"] == "avance"


def test_profil_valeurs_invalides(client, etudiant):
    assert client.post("/api/v1/profils", headers=etudiant, json={"niveau": "expert"}).status_code == 422
    assert client.post("/api/v1/profils", headers=etudiant, json={"disponibilite": -3}).status_code == 422
    assert client.post("/api/v1/profils", headers=etudiant, json={"objectifs": "x" * 600}).status_code == 422


def test_profil_normalise_les_competences(client, etudiant):
    r = client.post("/api/v1/profils", headers=etudiant, json={"competences": ["  Python ", "python", "SQL"]})
    assert r.json()["data"]["competences"] == ["python", "sql"]


def test_recommandation_sans_profil(client, catalogue, etudiant):
    r = _reco(client, etudiant)
    assert r.status_code == 404


# ---------- Classement ----------
def test_profil_complet_classement_coherent(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    r = _reco(client, etudiant)
    assert r.status_code == 201
    data = r.json()["data"]
    assert data["mode"] == "contenu" and len(data["items"]) == 5
    domaines = [i["formation"]["domaine"] for i in data["items"][:3]]
    assert all(d in ("data science", "intelligence artificielle") for d in domaines)
    scores = [i["score"] for i in data["items"]]
    assert scores == sorted(scores, reverse=True)
    assert all(0 <= s <= 1 for s in scores)
    assert "avertissement" in data  # le score n'est pas présenté comme une garantie


def test_profil_web_recoit_du_web(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json={
        "niveau": "debutant", "competences": ["html", "css"], "interets": ["developpement web"],
        "objectifs": "Devenir développeur web", "disponibilite": 8})
    items = _reco(client, etudiant).json()["data"]["items"]
    assert sum(i["formation"]["domaine"] == "developpement web" for i in items[:3]) >= 2


def test_explications_presentes(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    item = _reco(client, etudiant).json()["data"]["items"][0]
    exp = item["explication"]
    assert exp["competences_communes"] and exp["raisons"]
    assert "prerequis_manquants" in exp and "similarite" in exp["details_score"]


def test_profil_incomplet_strategie_de_repli(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json={})
    data = _reco(client, etudiant).json()["data"]
    assert data["mode"] == "repli"
    assert "incomplet" in data["message"]
    assert data["items"] and data["items"][0]["formation"]["niveau"] == "debutant"


def test_competences_inconnues_signalees(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json={**PROFIL_DATA, "competences": ["python", "cobol-quantique"]})
    data = _reco(client, etudiant).json()["data"]
    assert data["competences_inconnues"] == ["cobol-quantique"]
    assert data["items"]


def test_aucun_resultat(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json={
        "competences": ["poterie"], "interets": ["jardinage"], "objectifs": "cultiver des tomates"})
    data = _reco(client, etudiant).json()["data"]
    assert data["items"] == [] and "Aucune formation" in data["message"]


def test_catalogue_vide(client, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    r = _reco(client, etudiant)
    assert r.status_code == 404 and "vide" in r.json()["error"]["message"]


def test_filtre_domaine_dans_recommandation(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    items = _reco(client, etudiant, domaine="cloud").json()["data"]["items"]
    assert all(i["formation"]["domaine"] == "cloud" for i in items)


def test_parametre_k_invalide(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    assert _reco(client, etudiant, k=0).status_code == 422
    assert _reco(client, etudiant, k=500).status_code == 422


# ---------- Historique et consultation ----------
def test_historique_et_consultation(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    reco = _reco(client, etudiant).json()["data"]
    hist = client.get("/api/v1/recommandations", headers=etudiant).json()["data"]
    assert hist[0]["id"] == reco["id"] and hist[0]["consultee"] is False
    assert client.get(f"/api/v1/recommandations/{reco['id']}", headers=etudiant).status_code == 200
    assert client.get("/api/v1/recommandations", headers=etudiant).json()["data"][0]["consultee"] is True
    assert client.get("/api/v1/recommandations/99999", headers=etudiant).status_code == 404


# ---------- Feedback ----------
def test_feedback_ajuste_le_classement(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    reco = _reco(client, etudiant).json()["data"]
    premiere = reco["items"][0]["formation"]["id"]
    deuxieme = reco["items"][1]["formation"]["id"]
    r = client.post("/api/v1/feedback", headers=etudiant,
                    json={"recommandation_id": reco["id"], "formation_id": premiere, "type": "deja_suivi"})
    assert r.status_code == 201
    client.post("/api/v1/feedback", headers=etudiant,
                json={"recommandation_id": reco["id"], "formation_id": deuxieme, "type": "non_pertinent"})
    ids = [i["formation"]["id"] for i in _reco(client, etudiant).json()["data"]["items"]]
    assert premiere not in ids  # déjà suivie : exclue
    assert ids[0] != deuxieme  # non pertinente : rétrogradée


def test_feedback_invalide(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    reco = _reco(client, etudiant).json()["data"]
    fid = reco["items"][0]["formation"]["id"]
    base = {"recommandation_id": reco["id"], "formation_id": fid}
    assert client.post("/api/v1/feedback", headers=etudiant, json={**base, "type": "genial"}).status_code == 422
    assert client.post("/api/v1/feedback", headers=etudiant, json={**base, "recommandation_id": 9999, "type": "utile"}).status_code == 404
    hors_reco = next(i for i in range(1, 47) if i not in {x["formation"]["id"] for x in reco["items"]})
    assert client.post("/api/v1/feedback", headers=etudiant, json={**base, "formation_id": hors_reco, "type": "utile"}).status_code == 422
    # un second vote remplace le premier
    assert client.post("/api/v1/feedback", headers=etudiant, json={**base, "type": "utile"}).status_code == 201
    assert client.post("/api/v1/feedback", headers=etudiant, json={**base, "type": "non_pertinent"}).json()["data"]["type"] == "non_pertinent"


# ---------- Performance ----------
def test_temps_de_generation(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    _reco(client, etudiant)  # échauffement
    debut = time.perf_counter()
    r = _reco(client, etudiant)
    duree_ms = (time.perf_counter() - debut) * 1000
    assert r.status_code == 201
    assert duree_ms < 1000, f"Génération trop lente : {duree_ms:.0f} ms"
    assert r.json()["data"]["duree_ms"] < 1000
