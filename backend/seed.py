"""Initialise la base : tables, comptes de démonstration et catalogue.

Utilisation (depuis le dossier backend) :
    python seed.py            # crée ce qui manque
    python seed.py --reset    # supprime la base et repart de zéro
Les données sont fictives (aucune donnée personnelle réelle).
"""
import secrets
import sys
from pathlib import Path

from pydantic_settings import BaseSettings

from app.config import Settings
from app.database import Base, SessionLocal, engine, init_db
from app.core.security import hacher_mot_de_passe
from app.models import Formation, Profil, Selection, Utilisateur
from app.services.catalogue import importer_formations

CATALOGUE = Path(__file__).resolve().parents[1] / "data" / "catalogue_demo.csv"


class MotsDePasseDemo(BaseSettings):
    """Lus dans .env : aucun mot de passe n'est écrit dans le code."""
    MDP_DEMO_ADMIN: str = ""
    MDP_DEMO_GESTIONNAIRE: str = ""
    MDP_DEMO_ETUDIANT: str = ""

    model_config = Settings.model_config


mdp_demo = MotsDePasseDemo()

COMPTES = [
    ("admin@demo.ma", "Administrateur", mdp_demo.MDP_DEMO_ADMIN, "admin"),
    ("gestionnaire@demo.ma", "Gestionnaire catalogue", mdp_demo.MDP_DEMO_GESTIONNAIRE, "gestionnaire"),
    ("etudiant1@demo.ma", "Étudiant Démo 1", mdp_demo.MDP_DEMO_ETUDIANT, "etudiant"),
    ("etudiant2@demo.ma", "Étudiant Démo 2", mdp_demo.MDP_DEMO_ETUDIANT, "etudiant"),
]

PROFILS = {
    "etudiant1@demo.ma": dict(
        niveau="intermediaire", competences=["python", "sql", "statistiques", "pandas"],
        interets=["intelligence artificielle", "data science"],
        objectifs="Devenir data scientist et travailler sur des modèles de machine learning", disponibilite=6,
    ),
    "etudiant2@demo.ma": dict(
        niveau="debutant", competences=["html", "css"], interets=["developpement web"],
        objectifs="Devenir développeur web full stack", disponibilite=8,
    ),
}

# Étudiants entièrement fictifs : leurs choix alimentent le filtrage collaboratif de la démonstration
CHOIX_FICTIFS = [
    ["Machine Learning : les fondamentaux", "Deep Learning avec TensorFlow et Keras", "Traitement automatique du langage (NLP)", "Analyse de données avec pandas"],
    ["Machine Learning : les fondamentaux", "Statistiques pour la data science", "Systèmes de recommandation", "Deep Learning avec TensorFlow et Keras"],
    ["Analyse de données avec pandas", "Machine Learning : les fondamentaux", "Visualisation de données et tableaux de bord"],
    ["HTML et CSS : créer son premier site", "JavaScript moderne", "React : interfaces web dynamiques", "Node.js et Express"],
    ["JavaScript moderne", "React : interfaces web dynamiques", "Créer des API REST avec FastAPI", "Git et GitHub pour travailler en équipe"],
    ["Linux : administration système", "Docker et conteneurisation", "Kubernetes en pratique", "Intégration et déploiement continus (CI/CD)"],
]


def creer_etudiants_fictifs(db) -> int:
    """Comptes sans connexion possible : leur mot de passe aléatoire n'est ni affiché ni conservé."""
    ids = dict(db.query(Formation.titre, Formation.id).all())
    crees = 0
    for n, titres in enumerate(CHOIX_FICTIFS, start=1):
        email = f"fictif{n}@demo.ma"
        if db.query(Utilisateur).filter_by(email=email).first():
            continue
        u = Utilisateur(email=email, nom=f"Étudiant fictif {n}", role="etudiant",
                        mot_de_passe_hash=hacher_mot_de_passe(secrets.token_urlsafe(24)))
        db.add(u)
        db.flush()
        db.add_all(Selection(utilisateur_id=u.id, formation_id=ids[t]) for t in titres if t in ids)
        crees += 1
    db.commit()
    return crees


def main():
    if "--reset" in sys.argv:
        Base.metadata.drop_all(bind=engine)
        print("Base réinitialisée.")
    init_db()
    db = SessionLocal()
    try:
        for email, nom, mdp, role in COMPTES:
            if not db.query(Utilisateur).filter_by(email=email).first():
                genere = not mdp
                mdp = mdp or secrets.token_urlsafe(12)
                db.add(Utilisateur(email=email, nom=nom, role=role, mot_de_passe_hash=hacher_mot_de_passe(mdp)))
                print(f"Compte créé : {email} ({role})" + (f" — mot de passe généré, à noter : {mdp}" if genere else ""))
        db.commit()

        for email, donnees in PROFILS.items():
            u = db.query(Utilisateur).filter_by(email=email).first()
            if u and not db.query(Profil).filter_by(utilisateur_id=u.id).first():
                db.add(Profil(utilisateur_id=u.id, **donnees))
                print(f"Profil créé pour {email}")
        db.commit()

        if db.query(Formation).count() == 0:
            rapport = importer_formations(db, CATALOGUE.read_bytes())
            print(f"Catalogue importé : {rapport['importees']} formations, {rapport['rejetees']} rejetées")
            for e in rapport["erreurs"]:
                print("  -", e)
        else:
            print(f"Catalogue déjà présent : {db.query(Formation).count()} formations")
        print(f"Étudiants fictifs ajoutés (filtrage collaboratif) : {creer_etudiants_fictifs(db)}")
    finally:
        db.close()

    print("\nComptes de démonstration :")
    for email, _, _, role in COMPTES:
        print(f"  {role:<13} {email}")
    print("Mots de passe : variables MDP_DEMO_* du fichier .env")


if __name__ == "__main__":
    main()
