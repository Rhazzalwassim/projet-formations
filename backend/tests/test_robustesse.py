"""Format des réponses, erreurs 500/503, force brute, paramètres, suppression des données et performance."""
import statistics
import time
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from app.config import Settings, settings
from app.core.logging import purger_journaux
from app.database import SessionLocal
from app.models import Feedback, Journal, Profil, Recommandation, RecommandationItem, Selection
from app.routers import recommandations
from app.services.recommender import MoteurIndisponible
from tests.conftest import MDP, PROFIL_DATA, creer_compte, entetes
from tests.test_formations import FORMATION

PARAMS = "/api/v1/admin/parametres"


def _id(client, h):
    return client.get("/api/v1/auth/me", headers=h).json()["data"]["id"]


# ---------- Format des réponses ----------
def test_format_succes_et_erreur(client, etudiant):
    r = client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA).json()
    assert r["success"] is True and set(r) == {"success", "data", "message"}
    r = client.post("/api/v1/profils", headers=etudiant, json={"niveau": "expert"}).json()
    assert r["success"] is False and r["error"]["code"] == "VALIDATION_ERROR"
    assert r["error"]["details"][0]["champ"] == "niveau"


def test_connexion_conforme_oauth2(client):
    r = client.post("/api/v1/auth/login", data={"username": creer_compte(), "password": MDP}).json()
    assert r["access_token"] == r["data"]["access_token"] and r["token_type"] == "bearer"


def test_json_mal_forme(client, etudiant):
    r = client.post("/api/v1/profils", headers={**etudiant, "Content-Type": "application/json"}, content="{niveau:")
    assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_REQUEST"


def test_route_inconnue(client):
    r = client.get("/api/v1/inconnue")
    assert r.status_code == 404 and r.json()["success"] is False


# ---------- Erreurs du service ----------
def test_erreur_interne_en_json_et_journalisee(client, catalogue, etudiant, admin, monkeypatch):
    def panne(*_, **__):
        raise RuntimeError("détail confidentiel")

    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    monkeypatch.setattr(recommandations.moteur, "recommander", panne)
    r = client.post("/api/v1/recommandations", headers=etudiant, json={})
    assert r.status_code == 500 and r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "confidentiel" not in r.text
    journaux = client.get("/api/v1/admin/journaux", headers=admin).json()["data"]
    assert any(j["code_http"] == 500 for j in journaux)


def test_service_ia_indisponible(client, catalogue, etudiant, monkeypatch):
    def panne(*_, **__):
        raise MoteurIndisponible("Service de recommandation indisponible")

    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    monkeypatch.setattr(recommandations.moteur, "similarites", panne)
    r = client.post("/api/v1/recommandations", headers=etudiant, json={})
    assert r.status_code == 503 and r.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_mot_de_passe_trop_long_en_octets(client):
    corps = {"email": "long@test.ma", "password": "é" * 37}  # 37 caractères, 74 octets
    assert client.post("/api/v1/auth/register", json=corps).status_code == 422
    assert client.post("/api/v1/auth/register", json={**corps, "password": "é" * 36}).status_code == 201


@pytest.mark.parametrize("duree", ["inf", "nan", "-5", "1e999"])
def test_import_csv_duree_aberrante(client, gestionnaire, duree):
    csv = ("titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite\n"
           f"Cours A,Une description valide,,python,debutant,{duree},data,en_ligne\n")
    r = client.post("/api/v1/formations/import", headers=gestionnaire, files={"fichier": ("c.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["data"]["rejetees"] == 1


# ---------- Sécurité ----------
def test_jeton_expire(client):
    email = creer_compte()
    uid = _id(client, entetes(client, email))
    passe = datetime.now(timezone.utc) - timedelta(minutes=1)
    jeton = jwt.encode({"sub": str(uid), "iat": passe, "exp": passe}, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {jeton}"}).status_code == 401


def test_cle_secrete_obligatoire():
    for cle in ("", "changez_moi", "trop_courte"):
        with pytest.raises(ValueError) as e:
            Settings(SECRET_KEY=cle)
        assert "trop_courte" not in str(e.value)


def test_force_brute_bloquee(client):
    cible, autre = creer_compte(), creer_compte()
    essais = [client.post("/api/v1/auth/login", data={"username": cible, "password": "faux"}).status_code for _ in range(6)]
    assert essais == [401] * 5 + [429]
    assert client.post("/api/v1/auth/login", data={"username": cible, "password": MDP}).status_code == 429
    assert entetes(client, autre)  # un autre compte n'est pas pénalisé


def test_connexions_reussies_non_limitees(client):
    email = creer_compte()
    for _ in range(7):
        entetes(client, email)


# ---------- Paramètres ----------
def test_parametres_reserves_a_l_admin(client, etudiant, gestionnaire):
    for h in (etudiant, gestionnaire):
        assert client.get(PARAMS, headers=h).status_code == 403
        assert client.put(PARAMS, headers=h, json={}).status_code == 403


def test_parametres_appliques_immediatement(client, catalogue, etudiant, admin):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    p = client.get(PARAMS, headers=admin).json()["data"]
    assert p["quota_recommandations_par_minute"] == 5 and p["poids_similarite"] == 0.55
    nouveau = {**p, "quota_recommandations_par_minute": 2, "poids_similarite": 0.25, "poids_niveau": 0.45}
    assert client.put(PARAMS, headers=admin, json=nouveau).status_code == 200
    assert client.get(PARAMS, headers=admin).json()["data"] == nouveau
    r = [client.post("/api/v1/recommandations", headers=etudiant, json={}) for _ in range(3)]
    assert [x.status_code for x in r] == [201, 201, 429]
    item = r[0].json()["data"]["items"][0]
    d = item["explication"]["details_score"]
    attendu = 0.25 * d["similarite"] + 0.45 * d["niveau"] + 0.15 * d["prerequis"] + 0.15 * d["domaine"] - 0.10 * d["penalite_duree"]
    assert item["score"] == pytest.approx(attendu, abs=0.001)


def test_parametres_invalides(client, admin):
    assert client.put(PARAMS, headers=admin, json={"poids_similarite": 0.9}).status_code == 422
    assert client.put(PARAMS, headers=admin, json={"quota_recommandations_par_minute": 0}).status_code == 422


# ---------- Conservation et suppression des données ----------
def test_suppression_compte_et_donnees(client, catalogue, admin):
    h = entetes(client, creer_compte())
    uid = _id(client, h)
    client.post("/api/v1/profils", headers=h, json=PROFIL_DATA)
    reco = client.post("/api/v1/recommandations", headers=h, json={}).json()["data"]
    fid = reco["items"][0]["formation"]["id"]
    client.post("/api/v1/feedback", headers=h, json={"recommandation_id": reco["id"], "formation_id": fid, "type": "utile"})
    client.post("/api/v1/selections", headers=h, json={"formation_id": fid})
    assert client.delete(f"/api/v1/admin/utilisateurs/{uid}", headers=h).status_code == 403
    assert client.delete(f"/api/v1/admin/utilisateurs/{uid}", headers=admin).status_code == 204
    with SessionLocal() as db:
        for modele in (Profil, Recommandation, RecommandationItem, Feedback, Selection):
            assert db.query(modele).count() == 0, modele
        assert db.query(Journal).filter_by(utilisateur_id=uid).count() == 0
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.delete(f"/api/v1/admin/utilisateurs/{uid}", headers=admin).status_code == 404


def test_admin_ne_se_supprime_pas(client, admin):
    assert client.delete(f"/api/v1/admin/utilisateurs/{_id(client, admin)}", headers=admin).status_code == 400


def test_ancien_jeton_refuse_si_identifiant_reattribue(client):
    uid = _id(client, entetes(client, creer_compte()))
    avant = datetime.now(timezone.utc) - timedelta(minutes=5)  # émis avant la création du compte actuel
    jeton = jwt.encode({"sub": str(uid), "iat": avant, "exp": avant + timedelta(hours=1)},
                       settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {jeton}"}).status_code == 401


def test_purge_des_journaux():
    with SessionLocal() as db:
        for jours in (1, 91):
            db.add(Journal(methode="GET", endpoint=f"/{jours}", code_http=200, duree_ms=1,
                           date=datetime.now(timezone.utc) - timedelta(days=jours)))
        db.commit()
        assert purger_journaux(90) == 1
        assert [j.endpoint for j in db.query(Journal)] == ["/1"]


def test_formation_supprimee_peut_etre_recreee(client, gestionnaire):
    url = "/api/v1/formations"
    fid = client.post(url, headers=gestionnaire, json=FORMATION).json()["data"]["id"]
    client.delete(f"{url}/{fid}", headers=gestionnaire)
    r = client.post(url, headers=gestionnaire, json={**FORMATION, "duree_heures": 33})
    assert r.status_code == 201 and r.json()["data"]["duree_heures"] == 33
    assert client.get(url, headers=gestionnaire).json()["data"]["total"] == 1


# ---------- Performance ----------
def test_temps_moyen_et_percentile_95(client, catalogue, etudiant, admin):
    """40 recommandations de bout en bout (HTTP, base et moteur). Afficher les mesures : pytest -s -k percentile"""
    p = client.get(PARAMS, headers=admin).json()["data"]
    client.put(PARAMS, headers=admin, json={**p, "quota_recommandations_par_minute": 1000})
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    client.post("/api/v1/recommandations", headers=etudiant, json={})  # échauffement
    durees = []
    for _ in range(40):
        debut = time.perf_counter()
        assert client.post("/api/v1/recommandations", headers=etudiant, json={}).status_code == 201
        durees.append((time.perf_counter() - debut) * 1000)
    moyenne, p95 = statistics.mean(durees), statistics.quantiles(durees, n=20)[-1]
    print(f"\nRecommandation : moyenne {moyenne:.0f} ms, p95 {p95:.0f} ms (40 appels)")
    assert moyenne < 500 and p95 < 1000
