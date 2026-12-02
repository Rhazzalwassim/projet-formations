"""Initialise la base : tables, comptes de démonstration et catalogue.

Utilisation (depuis le dossier backend) :
    python seed.py            # crée ce qui manque
    python seed.py --reset    # supprime la base et repart de zéro
Les données sont fictives (aucune donnée personnelle réelle).
"""
import sys
from pathlib import Path

from app.database import Base, SessionLocal, engine, init_db
from app.core.security import hacher_mot_de_passe
from app.models import Formation, Profil, Utilisateur
from app.services.catalogue import importer_formations

CATALOGUE = Path(__file__).resolve().parents[1] / "data" / "catalogue_demo.csv"

COMPTES = [
    ("admin@demo.ma", "Administrateur", "Admin1234!", "admin"),
    ("gestionnaire@demo.ma", "Gestionnaire catalogue", "Gestion1234!", "gestionnaire"),
    ("etudiant1@demo.ma", "Étudiant Démo 1", "Etudiant1234!", "etudiant"),
    ("etudiant2@demo.ma", "Étudiant Démo 2", "Etudiant1234!", "etudiant"),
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


def main():
    if "--reset" in sys.argv:
        Base.metadata.drop_all(bind=engine)
        print("Base réinitialisée.")
    init_db()
    db = SessionLocal()
    try:
        for email, nom, mdp, role in COMPTES:
            if not db.query(Utilisateur).filter_by(email=email).first():
                db.add(Utilisateur(email=email, nom=nom, role=role, mot_de_passe_hash=hacher_mot_de_passe(mdp)))
                print(f"Compte créé : {email} ({role})")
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
    finally:
        db.close()

    print("\nComptes de démonstration :")
    for email, _, mdp, role in COMPTES:
        print(f"  {role:<13} {email:<24} mot de passe : {mdp}")


if __name__ == "__main__":
    main()
