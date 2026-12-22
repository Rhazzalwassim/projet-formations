from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import creer_jeton, hacher_mot_de_passe, utilisateur_courant, verifier_mot_de_passe
from app.database import get_db
from app.limiter import compter_echec_login, limiter, verifier_essais_login
from app.models import Utilisateur
from app.schemas import InscriptionIn, JetonOut, Reponse, ReponseJeton, UtilisateurOut, ok

router = APIRouter(prefix="/api/v1/auth", tags=["Authentification"])


@router.post("/register", response_model=Reponse[UtilisateurOut], status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_INSCRIPTION)
def inscrire(request: Request, donnees: InscriptionIn, db: Session = Depends(get_db)):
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
    return ok(utilisateur, "Compte créé")


@router.post("/login", response_model=ReponseJeton)
def connecter(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Connexion : `username` = e-mail. Retourne un jeton JWT (échecs répétés limités)."""
    email = form.username.strip().lower()
    verifier_essais_login(request, email)
    utilisateur = db.query(Utilisateur).filter_by(email=email).first()
    if not utilisateur or not verifier_mot_de_passe(form.password, utilisateur.mot_de_passe_hash):
        compter_echec_login(request, email)
        raise HTTPException(status_code=401, detail="E-mail ou mot de passe incorrect")
    if not utilisateur.actif:
        raise HTTPException(status_code=403, detail="Compte désactivé")
    jeton = JetonOut(access_token=creer_jeton(utilisateur), role=utilisateur.role)
    return {**ok(jeton, "Connexion réussie"), "access_token": jeton.access_token}


@router.get("/me", response_model=Reponse[UtilisateurOut])
def moi(utilisateur: Utilisateur = Depends(utilisateur_courant)):
    return ok(utilisateur)
