"""Authentification, rôles et isolation des données entre étudiants."""
from tests.conftest import PROFIL_DATA, creer_compte, entetes


def test_inscription_et_connexion(client):
    r = client.post("/api/v1/auth/register", json={"email": "Nouveau@Test.ma", "password": "Secret123!"})
    assert r.status_code == 201
    assert r.json()["data"]["role"] == "etudiant"  # l'inscription publique ne crée que des étudiants
    assert "mot_de_passe_hash" not in r.json()["data"]
    r = client.post("/api/v1/auth/login", data={"username": "nouveau@test.ma", "password": "Secret123!"})
    assert r.status_code == 200 and r.json()["data"]["token_type"] == "bearer"


def test_inscription_doublon_et_invalide(client):
    corps = {"email": "a@test.ma", "password": "Secret123!"}
    assert client.post("/api/v1/auth/register", json=corps).status_code == 201
    assert client.post("/api/v1/auth/register", json=corps).status_code == 409
    assert client.post("/api/v1/auth/register", json={"email": "pas-un-email", "password": "Secret123!"}).status_code == 422
    assert client.post("/api/v1/auth/register", json={"email": "b@test.ma", "password": "court"}).status_code == 422


def test_mauvais_mot_de_passe(client):
    email = creer_compte()
    assert client.post("/api/v1/auth/login", data={"username": email, "password": "faux"}).status_code == 401


def test_acces_sans_jeton_refuse(client):
    for methode, url in [("get", "/api/v1/formations"), ("post", "/api/v1/recommandations"), ("get", "/api/v1/statistiques")]:
        r = getattr(client, methode)(url)
        assert r.status_code == 401, url


def test_jeton_falsifie_refuse(client):
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401


def test_etudiant_ne_gere_pas_le_catalogue(client, etudiant):
    r = client.post("/api/v1/formations", headers=etudiant, json={})
    assert r.status_code in (403, 422)
    corps = {"titre": "Test", "description": "Une description valide", "competences": ["x"], "niveau": "debutant",
             "duree_heures": 10, "domaine": "test", "modalite": "en_ligne"}
    assert client.post("/api/v1/formations", headers=etudiant, json=corps).status_code == 403
    assert client.get("/api/v1/statistiques", headers=etudiant).status_code == 403
    assert client.get("/api/v1/admin/utilisateurs", headers=etudiant).status_code == 403


def test_isolation_profils(client):
    a = entetes(client, creer_compte())
    b = entetes(client, creer_compte())
    profil_a = client.post("/api/v1/profils", headers=a, json=PROFIL_DATA).json()["data"]
    assert client.get(f"/api/v1/profils/{profil_a['id']}", headers=a).status_code == 200
    assert client.get(f"/api/v1/profils/{profil_a['id']}", headers=b).status_code == 403


def test_isolation_recommandations(client, catalogue):
    a = entetes(client, creer_compte())
    b = entetes(client, creer_compte())
    client.post("/api/v1/profils", headers=a, json=PROFIL_DATA)
    reco = client.post("/api/v1/recommandations", headers=a, json={"k": 3}).json()["data"]
    assert client.get(f"/api/v1/recommandations/{reco['id']}", headers=b).status_code == 403
    assert client.get("/api/v1/recommandations", headers=b).json()["data"] == []
    item = reco["items"][0]
    r = client.post("/api/v1/feedback", headers=b,
                    json={"recommandation_id": reco["id"], "formation_id": item["formation"]["id"], "type": "utile"})
    assert r.status_code == 403


def test_quota_recommandations(client, catalogue, etudiant):
    client.post("/api/v1/profils", headers=etudiant, json=PROFIL_DATA)
    codes = [client.post("/api/v1/recommandations", headers=etudiant, json={"k": 3}).status_code for _ in range(6)]
    assert codes[:5] == [201] * 5
    assert codes[5] == 429


def test_journalisation_sans_secret(client, admin):
    client.post("/api/v1/auth/login", data={"username": "x@test.ma", "password": "SecretTresPrive"})
    journaux = client.get("/api/v1/admin/journaux", headers=admin).json()["data"]
    assert any(j["endpoint"] == "/api/v1/auth/login" and j["code_http"] == 401 for j in journaux)
    assert "SecretTresPrive" not in str(journaux)


def test_admin_gere_les_roles(client, admin):
    r = client.post("/api/v1/admin/utilisateurs", headers=admin,
                    json={"email": "gest@test.ma", "password": "Secret123!", "role": "gestionnaire"})
    assert r.status_code == 201
    uid = r.json()["data"]["id"]
    r = client.patch(f"/api/v1/admin/utilisateurs/{uid}", headers=admin, json={"actif": False})
    assert r.json()["data"]["actif"] is False
    assert client.post("/api/v1/auth/login", data={"username": "gest@test.ma", "password": "Secret123!"}).status_code == 403
