from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.security import creer_jeton, hacher_mot_de_passe, utilisateur_courant, verifier_mot_de_passe
from app.database import get_db
from app.models import Utilisateur
from app.schemas import InscriptionIn, JetonOut, UtilisateurOut

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification"])


@router.post("/register", response_model=UtilisateurOut, status_code=status.HTTP_201_CREATED)
def inscrire(donnees: InscriptionIn, db: Session = Depends(get_db)):
    """Inscription publique : crée toujours un compte **étudiant**."""
    email = donnees.email.lower()
    if db.query(Utilisateur).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="Un compte existe déjà avec cet e-mail")
    utilisateur = Utilisateur(
        email=email, nom=donnees.nom, mot_de_passe_hash=hacher_mot_de_passe(donnees.password), role="etudiant"
    )
    db.add(utilisateur)
    db.commit()
    db.refresh(utilisateur)
    return utilisateur


@router.post("/login", response_model=JetonOut)
def connecter(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Connexion : `username` = e-mail. Retourne un jeton JWT."""
    utilisateur = db.query(Utilisateur).filter_by(email=form.username.lower()).first()
    if not utilisateur or not verifier_mot_de_passe(form.password, utilisateur.mot_de_passe_hash):
        raise HTTPException(status_code=401, detail="E-mail ou mot de passe incorrect")
    if not utilisateur.actif:
        raise HTTPException(status_code=403, detail="Compte désactivé")
    return JetonOut(access_token=creer_jeton(utilisateur), role=utilisateur.role)


@router.get("/me", response_model=UtilisateurOut)
def moi(utilisateur: Utilisateur = Depends(utilisateur_courant)):
    return utilisateur
