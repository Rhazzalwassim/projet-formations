"""Catalogue : filtres, pagination, CRUD gestionnaire et import CSV."""
FORMATION = {
    "titre": "Formation de test", "description": "Description suffisamment longue", "prerequis": ["python"],
    "competences": ["tests"], "niveau": "debutant", "duree_heures": 10, "domaine": "Genie Logiciel", "modalite": "en_ligne",
}
CSV_OK = (
    "titre,description,prerequis,competences,niveau,duree_heures,domaine,modalite\n"
    "Cours A,Une description du cours A,,python|sql,debutant,10,data,en_ligne\n"
    "Cours B,Une description du cours B,python,ml,expert,10,ia,en_ligne\n"
    "Cours A,Doublon dans le fichier,,python,debutant,10,data,en_ligne\n"
    "Cours C,Une description du cours C,,cloud,avance,abc,cloud,hybride\n"
).encode("utf-8")


def test_filtres_et_pagination(client, catalogue, etudiant):
    r = client.get("/api/v1/formations?taille=10&page=1", headers=etudiant).json()["data"]
    assert r["total"] == 46 and len(r["items"]) == 10
    r = client.get("/api/v1/formations?domaine=cloud", headers=etudiant).json()["data"]
    assert r["total"] > 0 and all(f["domaine"] == "cloud" for f in r["items"])
    r = client.get("/api/v1/formations?niveau=avance&duree_max=40", headers=etudiant).json()["data"]
    assert all(f["niveau"] == "avance" and f["duree_heures"] <= 40 for f in r["items"])
    r = client.get("/api/v1/formations?modalite=presentiel", headers=etudiant).json()["data"]
    assert all(f["modalite"] == "presentiel" for f in r["items"])
    r = client.get("/api/v1/formations?q=python", headers=etudiant).json()["data"]
    assert r["total"] >= 2


def test_filtres_invalides(client, catalogue, etudiant):
    assert client.get("/api/v1/formations?niveau=expert", headers=etudiant).status_code == 422
    assert client.get("/api/v1/formations?page=0", headers=etudiant).status_code == 422
    assert client.get("/api/v1/formations?taille=1000", headers=etudiant).status_code == 422


def test_formation_inexistante(client, etudiant):
    r = client.get("/api/v1/formations/12345", headers=etudiant)
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_crud_gestionnaire(client, gestionnaire, etudiant):
    r = client.post("/api/v1/formations", headers=gestionnaire, json=FORMATION)
    assert r.status_code == 201 and r.json()["data"]["domaine"] == "genie logiciel"
    fid = r.json()["data"]["id"]
    assert client.post("/api/v1/formations", headers=gestionnaire, json=FORMATION).status_code == 409
    r = client.put(f"/api/v1/formations/{fid}", headers=gestionnaire, json={**FORMATION, "duree_heures": 20})
    assert r.json()["data"]["duree_heures"] == 20
    assert client.delete(f"/api/v1/formations/{fid}", headers=gestionnaire).status_code == 204
    assert client.get(f"/api/v1/formations/{fid}", headers=etudiant).status_code == 404


def test_formation_invalide(client, gestionnaire):
    assert client.post("/api/v1/formations", headers=gestionnaire, json={**FORMATION, "duree_heures": 0}).status_code == 422
    assert client.post("/api/v1/formations", headers=gestionnaire, json={**FORMATION, "competences": []}).status_code == 422
    assert client.post("/api/v1/formations", headers=gestionnaire, json={**FORMATION, "modalite": "par_courrier"}).status_code == 422


def test_import_csv_rapport_qualite(client, gestionnaire):
    r = client.post("/api/v1/formations/import", headers=gestionnaire, files={"fichier": ("cat.csv", CSV_OK, "text/csv")})
    assert r.status_code == 200
    rapport = r.json()["data"]
    assert rapport["lignes_lues"] == 4 and rapport["importees"] == 1 and rapport["rejetees"] == 3
    assert {e["ligne"] for e in rapport["erreurs"]} == {3, 4, 5}


def test_import_csv_point_virgule(client, gestionnaire):
    contenu = "titre;description;prerequis;competences;niveau;duree_heures;domaine;modalite\nCours Z;Description du cours Z;;git;debutant;5;devops;en_ligne\n"
    r = client.post("/api/v1/formations/import", headers=gestionnaire, files={"fichier": ("c.csv", contenu.encode(), "text/csv")})
    assert r.json()["data"]["importees"] == 1


def test_import_csv_erreurs(client, gestionnaire, etudiant):
    url = "/api/v1/formations/import"
    assert client.post(url, headers=gestionnaire, files={"fichier": ("c.txt", b"abc", "text/plain")}).status_code == 400
    assert client.post(url, headers=gestionnaire, files={"fichier": ("c.csv", b"titre,description\nx,y\n", "text/csv")}).status_code == 400
    assert client.post(url, headers=gestionnaire, files={"fichier": ("c.csv", b"", "text/csv")}).status_code == 400
    gros = b"titre,description\n" + b"x" * (3 * 1024 * 1024)
    assert client.post(url, headers=gestionnaire, files={"fichier": ("c.csv", gros, "text/csv")}).status_code == 413
    assert client.post(url, headers=etudiant, files={"fichier": ("c.csv", CSV_OK, "text/csv")}).status_code == 403


def test_selections(client, catalogue, etudiant):
    assert client.post("/api/v1/selections", headers=etudiant, json={"formation_id": 1}).status_code == 201
    assert client.post("/api/v1/selections", headers=etudiant, json={"formation_id": 1}).status_code == 409
    assert client.post("/api/v1/selections", headers=etudiant, json={"formation_id": 9999}).status_code == 404
    assert len(client.get("/api/v1/selections", headers=etudiant).json()["data"]) == 1


def test_statistiques(client, catalogue, gestionnaire):
    r = client.get("/api/v1/statistiques", headers=gestionnaire)
    assert r.status_code == 200 and r.json()["data"]["formations_actives"] == 46
