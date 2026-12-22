"""Configuration des tests : base SQLite dédiée, recréée pour chaque test."""
import os
import tempfile
import uuid
from pathlib import Path

# Doit être défini AVANT d'importer l'application
# (base temporaire propre à chaque exécution : plusieurs fichiers de tests peuvent tourner en parallèle)
BASE_TEST = Path(tempfile.mkdtemp(prefix="tests-formations-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{BASE_TEST.as_posix()}"
os.environ["RATE_LIMIT_RECO"] = "5/minute"
os.environ["SECRET_KEY"] = "cle_de_test_uniquement_0123456789abcdef"
os.environ["MOTEUR"] = "tfidf"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import hacher_mot_de_passe  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.limiter import limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Utilisateur  # noqa: E402
from app.services.catalogue import importer_formations  # noqa: E402

CATALOGUE = Path(__file__).resolve().parents[2] / "data" / "catalogue_demo.csv"
MDP = "MotDePasse123!"


@pytest.fixture(autouse=True)
def base_propre():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    limiter.reset()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def catalogue():
    db = SessionLocal()
    importer_formations(db, CATALOGUE.read_bytes())
    db.close()


def creer_compte(role: str = "etudiant") -> str:
    email = f"{role}-{uuid.uuid4().hex[:8]}@test.ma"
    db = SessionLocal()
    db.add(Utilisateur(email=email, nom=role, role=role, mot_de_passe_hash=hacher_mot_de_passe(MDP)))
    db.commit()
    db.close()
    return email


def entetes(client: TestClient, email: str) -> dict:
    r = client.post("/api/v1/auth/login", data={"username": email, "password": MDP})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


@pytest.fixture
def etudiant(client):
    return entetes(client, creer_compte("etudiant"))


@pytest.fixture
def gestionnaire(client):
    return entetes(client, creer_compte("gestionnaire"))


@pytest.fixture
def admin(client):
    return entetes(client, creer_compte("admin"))


PROFIL_DATA = {
    "niveau": "intermediaire",
    "competences": ["python", "sql", "statistiques", "pandas"],
    "interets": ["intelligence artificielle", "data science"],
    "objectifs": "Devenir data scientist et faire du machine learning",
    "disponibilite": 6,
}
